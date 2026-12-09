"""Answer status: the one vocabulary shared by the producers (RAG pipeline, closed-book and Dify baselines)
and the consumers (judge, metrics). Consumers ask what a status means here instead of listing strings."""
from __future__ import annotations

VERIFIED = "verified"
PARTIALLY_VERIFIED = "partially_verified"  # some citations rejected
UNVERIFIED = "unverified"                  # no valid citation: the canned "could not verify" text is shown
REFUSED = "refused"                        # the model reported insufficient sources
OFF_TOPIC = "off_topic"                    # declined by the guard
CLARIFY = "clarify"                        # declined by the guard
ABOUT = "about"                            # the guard's fixed answer to "what can you do?"
UNAVAILABLE = "unavailable"                # provider down: extractive fallback, no model answer
ERROR = "error"
ANSWERED = "answered"                      # baselines: free-text answer, no citation check

RAG = (VERIFIED, PARTIALLY_VERIFIED, UNVERIFIED, REFUSED, OFF_TOPIC, CLARIFY, ABOUT, UNAVAILABLE, ERROR)

_FAILED = frozenset({ERROR, UNAVAILABLE})
_DECLINED = frozenset({REFUSED, UNVERIFIED, OFF_TOPIC, CLARIFY, ABOUT})
_ANSWERED = frozenset({VERIFIED, PARTIALLY_VERIFIED, ANSWERED})


def is_failure(status: str) -> bool:
    """No model answer exists: the pipeline or the provider failed."""
    return status in _FAILED


def is_declined(status: str) -> bool:
    """The pipeline withheld an answer (refusal, unverifiable, or guard decline)."""
    return status in _DECLINED


def is_answered(status: str) -> bool:
    """The user got a model answer to grade (verified or not checked). Unknown statuses are not answers."""
    return status in _ANSWERED
