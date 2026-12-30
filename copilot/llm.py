"""OpenAI-compatible chat client for Azure OpenAI, OpenAI, Groq, Gemini and Ollama, with an on-disk cache.

The cache (SQLite in .cache/, git-ignored) makes evaluation reruns free and reproducible and
survives rate-limit interruptions. Keys come from the environment; they are never logged.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

import httpx

from copilot.config import CACHE, load_dotenv

PROVIDERS = {
    "openai": ("https://api.openai.com/v1", "OPENAI_API_KEY"),
    # Azure OpenAI: the base URL is the resource's own endpoint (AZURE_OPENAI_ENDPOINT), and LLM_MODEL is the
    # deployment name. Name the deployment after its model ("gpt-5-mini") so reasoning-model handling applies.
    "azure": ("", "AZURE_OPENAI_API_KEY"),
    "groq": ("https://api.groq.com/openai/v1", "GROQ_API_KEY"),
    "gemini": ("https://generativelanguage.googleapis.com/v1beta/openai", "GEMINI_API_KEY"),
    "ollama": ("http://localhost:11434/v1", None),
}
# Client-side pacing so free tiers don't throttle us (seconds between calls per provider).
MIN_INTERVAL_S = {"openai": 0.0, "groq": 2.5, "gemini": 4.5, "ollama": 0.0}
# Groq: "tokens per day (TPD)" / "requests per day (RPD)"; Gemini: "...PerDay...".
DAILY_QUOTA = re.compile(r"per day|PerDay|\(TPD\)|\(RPD\)|insufficient_quota", re.I)  # OpenAI: credit used up
# OpenAI reasoning models (gpt-5 family, o-series): fixed temperature, max_completion_tokens, and hidden
# reasoning tokens billed as output, kept to a minimum.
REASONING_MODEL = re.compile(r"^(gpt-5|o\d)")
_last_call: dict[str, float] = {}


@dataclass
class Completion:
    text: str
    provider: str
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    latency_s: float = 0.0
    cached: bool = False


class LLM(Protocol):
    provider: str
    model: str

    def complete(self, messages: list[dict], *, json_mode: bool = True, max_tokens: int = 900) -> Completion: ...


class LLMError(RuntimeError):
    pass


class UnusableCompletion(LLMError):
    """The provider reported token usage but returned no usable answer."""

    def __init__(self, message: str, usage: dict):
        super().__init__(message)
        self.tokens = (usage.get("prompt_tokens") or 0) + (usage.get("completion_tokens") or 0)


class MeteredHelper:
    """Record helper usage for one request, without retaining its prompt or response."""

    def __init__(self, inner: LLM):
        self.inner = inner
        self.provider, self.model = inner.provider, inner.model
        self.calls: list[dict] = []

    def complete(self, messages: list[dict], **kw) -> Completion:
        comp = self.inner.complete(messages, **kw)
        self.calls.append(dict(model=comp.model, input_tokens=comp.input_tokens, output_tokens=comp.output_tokens,
                               latency_s=comp.latency_s, cached=comp.cached))
        return comp


def azure_base_url() -> str:
    endpoint = os.environ.get("AZURE_OPENAI_ENDPOINT", "").rstrip("/")
    if not endpoint:
        raise LLMError("AZURE_OPENAI_ENDPOINT is not set (add it to .env)")
    return f"{endpoint}/openai/v1"


class OpenAICompatLLM:
    def __init__(self, provider: str, model: str, *, timeout: float = 90, max_retries: int = 6, use_cache: bool = True,
                 max_backoff_s: float = 60, effort: str | None = None):
        self.effort = effort  # reasoning effort of the gpt-5 models; None: "minimal"
        # Batch evaluations can wait out rate limits; an interactive request should fail fast instead
        # (the API lowers max_retries and max_backoff_s and falls back to an extractive answer).
        self.max_backoff_s = max_backoff_s
        if provider not in PROVIDERS:
            raise LLMError(f"unknown provider {provider!r}; choose from {sorted(PROVIDERS)}")
        self.provider, self.model = provider, model
        self.base_url, key_var = PROVIDERS[provider]
        if provider == "azure":
            self.base_url = azure_base_url()
        self._key = os.environ.get(key_var, "") if key_var else ""
        if key_var and not self._key:
            raise LLMError(f"{key_var} is not set (add it to .env)")
        self.timeout, self.max_retries = timeout, max_retries
        self._db = None
        self._db_lock = threading.Lock()  # requests run in parallel threads and share this connection
        if use_cache:
            CACHE.mkdir(exist_ok=True)
            self._db = sqlite3.connect(CACHE / "llm.sqlite", check_same_thread=False)
            self._db.execute("CREATE TABLE IF NOT EXISTS cache (key TEXT PRIMARY KEY, value TEXT, created_at REAL)")

    def _cache_key(self, payload: dict) -> str:
        return hashlib.sha256(json.dumps([self.provider, payload], sort_keys=True).encode()).hexdigest()

    def _payload(self, messages: list[dict], *, json_mode: bool = True, max_tokens: int = 1500) -> dict:
        payload = {"model": self.model, "messages": messages, "temperature": 0.0, "max_tokens": max_tokens}
        if self.provider in PAID and REASONING_MODEL.match(self.model):
            payload = {"model": self.model, "messages": messages, "max_completion_tokens": max_tokens,
                       "reasoning_effort": os.environ.get("OPENAI_REASONING_EFFORT") or self.effort or ("minimal" if self.model.startswith("gpt-5") else "low")}
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        if "gpt-oss" in self.model:
            payload["reasoning_effort"] = "low"  # reasoning tokens count against output and free-tier quotas
        return payload

    def _cached(self, key: str) -> Completion | None:
        if self._db is not None:
            with self._db_lock:
                row = self._db.execute("SELECT value FROM cache WHERE key = ?", (key,)).fetchone()
            if row:
                return Completion(**json.loads(row[0]) | {"cached": True})
        return None

    def cached_only(self, messages: list[dict], **kw) -> Completion | None:
        return self._cached(self._cache_key(self._payload(messages, **kw)))

    def complete(self, messages: list[dict], *, json_mode: bool = True, max_tokens: int = 1500) -> Completion:
        payload = self._payload(messages, json_mode=json_mode, max_tokens=max_tokens)
        key = self._cache_key(payload)
        if cached := self._cached(key):
            return cached

        headers = {"Authorization": f"Bearer {self._key}"} if self._key else {}
        if self.provider == "azure":
            headers = {"api-key": self._key}
        delay, t0 = 2.0, time.monotonic()
        for attempt in range(self.max_retries + 1):
            wait = _last_call.get(self.provider, 0.0) + MIN_INTERVAL_S.get(self.provider, 0.0) - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            _last_call[self.provider] = time.monotonic()
            try:
                r = httpx.post(f"{self.base_url}/chat/completions", json=payload, headers=headers, timeout=self.timeout)
            except httpx.TransportError as exc:
                if attempt == self.max_retries:
                    raise LLMError(f"{self.provider} unreachable: {exc}") from exc
                time.sleep(delay)
                delay *= 2
                continue
            if r.status_code == 400 and "response_format" in payload and ("response_format" in r.text or "json_validate_failed" in r.text):
                payload.pop("response_format")  # JSON mode unsupported or its validator tripped: rely on the prompt
                continue
            if r.status_code == 429 and DAILY_QUOTA.search(r.text):
                # A daily cap will not clear in seconds; retrying only burns minutes per call.
                raise LLMError(f"{self.provider} daily quota exhausted: {r.text[:200]}")
            if r.status_code in (429, 500, 502, 503, 504) and attempt < self.max_retries:
                wait = min(float(r.headers.get("retry-after") or delay), self.max_backoff_s)
                print(f"  [{self.provider}] HTTP {r.status_code}, backing off {wait:.0f}s (attempt {attempt + 1})", file=sys.stderr, flush=True)
                time.sleep(wait)
                delay *= 2
                continue
            if r.status_code >= 400:
                raise LLMError(f"{self.provider} HTTP {r.status_code}: {r.text[:300]}")
            body = r.json()
            usage = body.get("usage") or {}
            choice = body["choices"][0]
            if not (choice["message"].get("content") or "").strip():
                # e.g. a reasoning model that spent its whole token budget: a provider failure, so the fallback
                # model (or the extractive answer) takes over instead of a JSON error reaching the user.
                raise UnusableCompletion(f"{self.provider} returned an empty completion (finish_reason={choice.get('finish_reason')}, "
                                         f"output tokens={usage.get('completion_tokens')})", usage)
            if json_mode and choice.get("finish_reason") == "length":
                # Same failure, later: the budget ran out mid-answer. Half a JSON object cannot be parsed and
                # must not be cached, so the fallback takes over here too.
                raise UnusableCompletion(f"{self.provider} returned a truncated completion (output tokens={usage.get('completion_tokens')})", usage)
            comp = Completion(
                text=body["choices"][0]["message"]["content"] or "",
                provider=self.provider,
                model=body.get("model", self.model),
                input_tokens=usage.get("prompt_tokens", 0),
                output_tokens=usage.get("completion_tokens", 0),
                latency_s=round(time.monotonic() - t0, 3),
            )
            if self._db is not None:
                stored = {k: v for k, v in comp.__dict__.items() if k != "cached"}
                with self._db_lock, self._db:  # commits, or rolls back on error
                    self._db.execute("INSERT OR REPLACE INTO cache VALUES (?, ?, ?)", (key, json.dumps(stored), time.time()))
            return comp
        raise LLMError(f"{self.provider}: retries exhausted")


@dataclass
class FakeLLM:
    """Deterministic stand-in for tests and offline demos: ``respond(messages) -> text``."""

    respond: Callable[[list[dict]], str]
    provider: str = "fake"
    model: str = "fake-1"
    calls: list = field(default_factory=list)

    def complete(self, messages: list[dict], *, json_mode: bool = True, max_tokens: int = 900) -> Completion:
        self.calls.append(messages)
        return Completion(text=self.respond(messages), provider=self.provider, model=self.model)


_BUDGETS: dict[str, dict] = {}
PAID = {"openai", "azure"}


class BudgetExhausted(LLMError):
    """The application's daily budget resets at midnight UTC."""


class BudgetedLLM:
    """Stop new paid requests once recorded usage reaches the daily limit. Already running calls may
    take the counter over the limit. Exact local cache hits remain available until the next UTC day.

    The counter is a small JSON file on persistent storage (COPILOT_BUDGET_DB, its extension replaced by .json;
    default: in the cache directory), so a scale-to-zero restart does not reset it. Not SQLite: the Azure
    Files share (SMB) does not support SQLite locking. The app runs a single replica, so an in-process lock and
    an atomic file replace are enough. If the file cannot be read or written, counting continues in memory:
    the cap still holds for the running process and the app keeps answering."""

    def __init__(self, inner: LLM, daily_tokens: int):
        self.inner, self.daily_tokens = inner, daily_tokens
        self.provider, self.model = inner.provider, inner.model
        env = os.environ.get("COPILOT_BUDGET_DB")
        self.path = Path(env).with_suffix(".json") if env else CACHE / "budget.json"
        # One counter per file, shared by every capped client (answer and helper calls spend the same credit).
        self._state = _BUDGETS.setdefault(str(self.path), {"lock": threading.Lock(), "spend": None})
        with self._state["lock"]:
            if self._state["spend"] is None:
                self._state["spend"] = self._load()

    def _day(self) -> str:
        return time.strftime("%Y-%m-%d", time.gmtime())

    def _load(self) -> dict:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as exc:
            print(f"  [budget] cannot read {self.path} ({exc}); counting in memory", file=sys.stderr, flush=True)
            return {}

    def _save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self._state["spend"]), encoding="utf-8")
            os.replace(tmp, self.path)
        except OSError as exc:
            print(f"  [budget] cannot write {self.path} ({exc}); counting in memory", file=sys.stderr, flush=True)

    def spent_today(self) -> int:
        return int(self._state["spend"].get(f"{self._day()}:{self.provider}", 0))

    def complete(self, messages: list[dict], **kw) -> Completion:
        if self.spent_today() >= self.daily_tokens:
            # Only a local lookup is allowed. A miss must never start a provider request.
            if isinstance(self.inner, OpenAICompatLLM):
                if cached := self.inner.cached_only(messages, **kw):
                    return cached
            raise BudgetExhausted(f"{self.provider} daily budget of {self.daily_tokens} tokens reached")
        try:
            comp = self.inner.complete(messages, **kw)
        except UnusableCompletion as exc:
            self._charge(exc.tokens)
            raise
        if not comp.cached:
            self._charge(comp.input_tokens + comp.output_tokens)
        return comp

    def _charge(self, tokens: int) -> None:
        with self._state["lock"]:
            today = self._day()
            key = f"{today}:{self.provider}"
            spend = {k: v for k, v in self._state["spend"].items() if k.startswith(today)}
            spend[key] = int(spend.get(key, 0)) + tokens
            self._state["spend"] = spend
            self._save()


class FallbackLLM:
    """Try the primary model; on any provider failure (quota, budget, outage) answer with the secondary."""

    def __init__(self, primary, secondary):
        self.primary, self.secondary = primary, secondary
        self.provider, self.model = primary.provider, primary.model

    def complete(self, messages: list[dict], **kw) -> Completion:
        try:
            return self.primary.complete(messages, **kw)
        except LLMError as exc:
            print(f"  [{self.primary.provider}] unavailable ({str(exc)[:120]}); falling back to {self.secondary.model}", file=sys.stderr, flush=True)
            return self.secondary.complete(messages, **kw)


def from_env(role: str = "answer") -> LLM:
    """role: "answer" (LLM_*), "judge" (JUDGE_*) or "helper" (HELPER_*: the short guard and follow-up rewriting
    calls, defaulting to the answer model). Paid models (answer or helper) share one daily token cap
    (LLM_DAILY_TOKENS) and, if LLM_FALLBACK_PROVIDER / LLM_FALLBACK_MODEL are set, backed by that model."""
    load_dotenv()
    prefix = {"judge": "JUDGE", "helper": "HELPER"}.get(role, "LLM")
    if role == "helper" and not os.environ.get("HELPER_PROVIDER"):
        prefix = "LLM"
    provider = os.environ.get(f"{prefix}_PROVIDER", "azure")
    model = os.environ.get(f"{prefix}_MODEL", "gpt-5-mini")
    # Answers think a little (complete lists, exceptions); the short helper calls do not need to.
    llm: LLM = OpenAICompatLLM(provider, model, effort="low" if role == "answer" else None)
    if role == "judge":
        return llm
    if provider in PAID and os.environ.get("LLM_DAILY_TOKENS"):
        llm = BudgetedLLM(llm, int(os.environ["LLM_DAILY_TOKENS"]))
    if os.environ.get("LLM_FALLBACK_PROVIDER") and os.environ["LLM_FALLBACK_PROVIDER"] != provider:
        fallback = OpenAICompatLLM(os.environ["LLM_FALLBACK_PROVIDER"], os.environ["LLM_FALLBACK_MODEL"])
        llm = FallbackLLM(llm, fallback)
    return llm
