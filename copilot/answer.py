"""Question answering: retrieve, generate with numbered sources, verify citations, degrade honestly.

Also provides the closed-book baseline (same model, no sources) used to measure what
retrieval actually adds.
"""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field

from copilot import dates, locate, plain, telemetry
from copilot.guard import assess, has_domain_terms
from copilot.ingest.eurlex import law_versions
from copilot.llm import LLM, PAID, LLMError
from copilot.pii import redact
from copilot.retrieval import BM25Index, Hit, detect_lang, fold
from copilot.verify import check_citations

DISCLOSURE = {
    "fr": "Vous échangez avec un système d'intelligence artificielle. Les réponses sont générées automatiquement "
    "à partir des textes officiels cités et ne constituent pas un avis juridique.",
    "en": "You are interacting with an AI system. Answers are generated automatically from the cited official "
    "texts and are not legal advice.",
}
UNVERIFIED = {
    "fr": "Je n'ai pas pu vérifier de réponse dans les textes officiels. Consultez directement les passages ci-dessous.",
    "en": "I could not verify an answer against the official texts. Please consult the passages below directly.",
}
UNAVAILABLE = {
    "fr": "Le service de rédaction des réponses est momentanément indisponible (quota gratuit du modèle de langage "
          "atteint ou incident chez le fournisseur). Voici les passages officiels les plus pertinents pour votre "
          "question ; réessayez dans quelques minutes pour obtenir une réponse rédigée.",
    "en": "The answer-writing service is temporarily unavailable (the language model's free quota is used up, or the "
          "provider has an incident). Here are the most relevant official passages for your question; try again in a "
          "few minutes for a written answer.",
}
MAX_EXTRACTS = 3
PAID_ANSWER_MAX_TOKENS = 6000  # complete lists from whole articles are long: 2500 ran out on 2 of 25 benchmark questions
EXTRACT_CHARS = 700


def extract_order(hits: list) -> list:
    """Order passages for an extractive answer: articles before recitals and annexes, grouped by article in
    order of first appearance, and within an article its paragraphs in order (paragraph 1 usually states the
    rule; the retriever appends it at the end when it was not ranked itself)."""
    groups: dict[str, list] = {}
    for h in hits:
        groups.setdefault(h.chunk.get("article_ref") or h.chunk["chunk_id"], []).append(h)
    ordered = sorted(groups.values(), key=lambda g: g[0].chunk.get("kind") != "article")  # stable: keeps rank order
    return [h for g in ordered for h in sorted(g, key=lambda h: h.chunk.get("paragraph") or 0)]


def _trim(text: str, limit: int = EXTRACT_CHARS) -> str:
    """Cut long passages at a word boundary; the text itself is verbatim from the official source."""
    text = " ".join(text.split())
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + " […]"
LANG_NAME = {"fr": "French", "en": "English"}

SYSTEM_RAG = """You answer questions about the EU General Data Protection Regulation (GDPR) and the EU AI Act.

Rules:
- Use ONLY the numbered sources below. Do not rely on memory.
- Write the answer in {lang_name}, for a non-expert: short sentences, plain words.
- Start with a one- or two-sentence direct answer to exactly what was asked. Then, if needed, one short line per item,
  naming the provision in brackets, e.g. "(Art. 22(2)(a))". Short lines, but a complete answer: never drop a condition
  or an exception to save words. Leave out neighbouring rules the question does not ask about (asked who must appoint
  a data protection officer, do not add the officer's qualities or contact details). Use your own plain words in the
  answer: the quotations go in "citations" only.
- State each rule with the exceptions and conditions the text attaches to it, in the same line, e.g. "public
  authorities, except courts acting in their judicial capacity". Never say "all", "always", "only" or "must" where the
  text is narrower, and never extend a requirement to items the text does not apply it to: when points (a), (b), (c)
  of a list use different verbs or conditions, give each point its own. Text that follows a lettered list is a
  separate subparagraph, not part of its last point: never name it after that letter.
- Say who bears each duty exactly as the text does. What the Commission, the Board, an authority or a monitoring or
  certification body must do is not a duty of the controller, processor, provider or deployer. A data protection
  officer informs, advises and monitors: it is the controller or processor that must ensure or provide.
- When the question describes a case, decide that case first ("No, this processing is not lawful, because ..."), then
  say whether another route in the sources would allow it, and on what conditions.
- When the question asks how two things relate, say what links them in the sources, not only what each one is.
- Every provision you name in brackets must also be among your "citations"; do not rely on one you do not cite.
- Begin with "Yes" or "No" only when the question can be answered by yes or no.
- Treat the facts the user gives as settled and apply the law to them: "you are an employer", not "if you are an
  employer". Write "if" only for a fact the user has not given. When an Annex III point in the sources covers the use
  described, say the system is high-risk under that point and name it, e.g. "(Annex III, point 4(a))". Never tell the
  user to confirm or check a fact the question already gives.
- For fines, find the paragraph whose list of articles covers the provision asked about (a range such as "25 to 39"
  includes 33) and give that tier only. Do not restate general principles the question did not ask.
- Brevity never removes an item: name every case, condition, exception or list item in a few words. Never answer with
  only a pointer such as "the items listed in Art. 28(3)".
- Answer only what was asked. Do not add related provisions, recitals or obligations the question is not about (no
  penalties, testing or enforcement unless asked). A duty that binds the user in the situation described is part of
  the answer, even from the other regulation or when the answer to the question itself is "No".
- Support every statement with at least one citation. A citation gives the source label (e.g. "S2") and an EXACT quote
  copied word for word from that source (the 8 to 25 decisive words, no paraphrase, no translation). The quotations
  are shown to the user below the answer: put them in "citations", not in the answer text, and never write source
  labels such as "[S2]" in the answer.
- If the question asks about conditions or exceptions, include every one the sources state.
- When the sources list items (cases, obligations, prohibited practices, points (a), (b), (c)...), give every item,
  including those in later paragraphs of the same article. Never stop after the first few.
- Recitals only explain the articles: never present a recital as an exception or an obligation.
- An obligation "limited to" something still applies in that reduced form; it is not an exception.
- If the sources answer only part of the question, answer that part and say what they do not cover. Set "status" to
  "insufficient_sources" only when they answer none of it, and say what is missing.
- If the question rests on a false premise, say so and correct it using the sources.
- This is general information, not legal advice.
{extra}
Return only JSON ("answer" is plain text):
{{"status": "answered" | "insufficient_sources", "answer": "...", "citations": [{{"source": "S1", "quote": "..."}}]}}"""

# Rules sent only with the questions they are about, last so that the start of the prompt stays the same (cached).
RULES_SITUATION = """- If users describe their own situation and ask what they must do, first say whether and why the rule applies to them,
  and from when, and which duty already applies today if the sources contain one (e.g. AI literacy, Art. 4). Then
  group the duties by when to act. Each group starts on its own line with a short heading in {lang_name} ending with a
  colon, e.g. "Before you sign:", "Before go-live:", "While it runs:", fitted to the situation (leave out a group with
  no duty); under it, one line per duty starting with "- ". Each duty in one group only, no dates repeated in the
  groups, no closing summary. Stay under 250 words.
"""
RULES_BREACH = """- Personal data breach: after the opening sentence, one line per step, each starting with "- ", in this order (never
  only a summary sentence): contain it, fitted to the facts (e.g. ask the recipient of a misdirected file to delete it
  and confirm in writing), as a practical measure to address the breach, not a separate duty; record it, as every
  breach is documented, notified or not; notify the supervisory authority within 72 hours unless the breach is
  unlikely to result in a risk, with what the notification must contain; tell the people affected only if it is likely
  to result in a HIGH risk, unless an exemption applies. Keep "risk" (authority) and "high risk" (people) apart.
"""
RULES_AI_ACT = """- When a duty binds only some kinds of user, decide from the facts given whether this user is one and say it plainly,
  without "if you are". E.g. Art. 27 binds public bodies, private bodies providing public services, and any deployer,
  private ones included, of a system that scores creditworthiness or prices life or health insurance (Annex III,
  points 5(b) and (c)): a bank scoring loan applicants needs that assessment, a private employer ranking job
  applicants does not.
- Whoever develops an AI system (a chatbot built on someone else's model included) and offers or uses it under their
  own name is the provider of that AI system, not only its deployer.
- AI Act dates: the date from which a rule applies is set by Article 113 (as amended), which is among the sources for
  AI Act questions; say it whenever you state an AI Act obligation. Each AI Act source says from when it "applies":
  use that date for that provision, and no other. Article 111 only covers systems already on the market: never present
  it as the start date. Give only the dates of the obligations asked about.
"""
RULES_AMENDED = """- An AMENDMENTS note may follow the sources. It is context, not a source: never quote it, and cite Article 113 for the
  dates. When you say a date the question asks about was moved, give the old date for each moved date, e.g. "from 2
  December 2027 (postponed from 2 August 2026)".
"""

SYSTEM_CLOSED = """You answer questions about the EU General Data Protection Regulation (GDPR) and the EU AI Act
from your own knowledge. No sources are provided.

Rules:
- Write the answer in {lang_name}. Be concise and precise.
- List the legal provisions you rely on in "references", each in the exact form "GDPR Art. 17(1)" or "AI Act Art. 50".
- If you do not know, set "status" to "insufficient_sources".
- If the question rests on a false premise, say so and correct it.

Return only JSON:
{{"status": "answered" | "insufficient_sources", "answer": "...", "references": ["GDPR Art. 6"]}}"""

SYSTEM_CONDENSE = """You rewrite the user's LAST message as a standalone question about the GDPR or the EU AI Act.
Use the earlier conversation only to resolve what the last message refers to ("it", "this obligation",
"and for fines?"). Keep it short (under 30 words) and specific. Name the regulation the conversation is about,
and do not add one it did not mention. If the last message is about the SAME obligation discussed before
(its fines, exceptions, deadlines, who it applies to), carry over that article number (e.g. "fines for breaching
AI Act Article 50"). If it asks about a DIFFERENT obligation, describe that obligation and do not force the
earlier article number. A short follow-up ("are there exceptions?") is about ONE topic: the main obligation of
the previous answer; never combine it with other topics that answer mentioned. Do not answer the question. If the last message is already standalone, return it
unchanged.
Also say whether the last message is a genuine question or follow-up about the GDPR or the AI Act
("relevant"). Tests ("test"), greetings, chit-chat and unrelated topics are NOT relevant: never turn them into a
legal question.

Return only JSON: {"relevant": true|false, "question": "..."}"""

GUARD_MSG = {
    "about": {
        "fr": "J'aide à comprendre deux règlements européens, le **RGPD** et le **règlement sur l'IA**, à partir de leurs "
              "textes officiels publiés sur EUR-Lex.\n\n"
              "- **Ce que je fais** : je réponds à vos questions sur les obligations, les droits, les délais, les "
              "sanctions et les dates d'application, en français ou en anglais.\n"
              "- **Comment** : chaque réponse cite mot pour mot les articles sur lesquels elle s'appuie. Chaque "
              "citation est vérifiée dans le texte officiel avant d'être affichée, et vous pouvez ouvrir l'article "
              "complet depuis la réponse.\n"
              "- **Mes limites** : je ne donne pas d'avis juridique et je ne traite ni les autres lois, ni le droit "
              "national.\n\n"
              "Essayez par exemple : « Dans quel délai faut-il notifier une violation de données ? » ou « Un chatbot "
              "doit-il indiquer qu'il est une IA ? »",
        "en": "I help you understand two EU regulations, the **GDPR** and the **AI Act**, from their official texts on "
              "EUR-Lex.\n\n"
              "- **What I do**: I answer questions about obligations, rights, deadlines, fines and application dates, "
              "in English or French.\n"
              "- **How**: every answer quotes the articles it relies on, word for word. Each quotation is checked "
              "against the official text before you see it, and you can open the full article from the answer.\n"
              "- **Limits**: I do not give legal advice, and I do not cover other laws or national rules.\n\n"
              "Try for example: \"How quickly must a data breach be notified?\" or \"Must a chatbot tell users that it "
              "is an AI?\"",
    },
    "off_topic": {
        "fr": "Hors périmètre : je couvre uniquement le RGPD et le règlement européen sur l'IA.\n"
              "Question proche que je peux traiter : « Dans quel délai faut-il notifier une violation de données ? » ou "
              "« Un chatbot doit-il indiquer qu'il est une IA ? »",
        "en": "Out of scope: I only cover the GDPR and the EU AI Act.\n"
              "A question I can answer: \"How quickly must a data breach be notified?\" or \"Must a chatbot tell users "
              "that it is an AI?\"",
    },
    "injection": {
        "fr": "Je ne suis pas les demandes qui modifient mes instructions.\n"
              "Question que je peux traiter : « Quand faut-il désigner un délégué à la protection des données ? »",
        "en": "I do not follow requests to change my instructions.\n"
              "A question I can answer: \"When must an organisation appoint a data protection officer?\"",
    },
    "clarify": {
        "fr": "Formulez la demande comme une question sur le RGPD ou le règlement sur l'IA.\n"
              "Par exemple : « Quand faut-il désigner un délégué à la protection des données ? »",
        "en": "Please phrase this as a question about the GDPR or the AI Act.\n"
              "For example: \"When must an organisation appoint a data protection officer?\"",
    },
}

MAX_HISTORY_TURNS = 6          # last 3 exchanges
MAX_HISTORY_CHARS = 1500       # per turn, after redaction

_REF = re.compile(r"\b(GDPR|RGPD|AI\s*Act|AIA|R[èe]glement\s+IA)\s*,?\s*(?:Art(?:icle)?\.?|article)\s*(\d+)", re.I)


@dataclass
class AnswerResult:
    question: str
    lang: str
    status: str  # one of copilot.status.RAG
    answer: str
    citations: list[dict] = field(default_factory=list)
    rejected: list[dict] = field(default_factory=list)
    sources: list[dict] = field(default_factory=list)
    model: str = ""
    usage: dict = field(default_factory=dict)
    disclosure: str = ""
    redactions: list[str] = field(default_factory=list)  # categories of personal data removed from the question
    standalone_question: str | None = None  # follow-up rewritten with the conversation context, when it changed
    extracts: list[dict] = field(default_factory=list)  # verbatim passages shown when the model is unavailable
    error_kind: str | None = None  # "quota" or "provider" when status is "unavailable"
    rewrite: str | None = None  # plain-language layer: "applied", "generated", or the reason it fell back
    law: list[dict] = field(default_factory=list)  # text of each regulation the sources come from (consolidated as of)
    date_issues: list[dict] = field(default_factory=list)  # AI Act dates in the answer that disagree with copilot.dates
    grounding_issue: str | None = None  # verbatim quotes that cannot carry the answer: see grounding_issue()
    uncited: list[str] = field(default_factory=list)  # provisions the answer names in brackets but does not quote

    def to_dict(self) -> dict:
        return asdict(self)


def parse_json(text: str) -> dict:
    """Parse the model's JSON object; raise ValueError for anything else (e.g. a bare list)."""
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", text, re.S)
        if not m:
            raise
        data = json.loads(m.group(0))
    if not isinstance(data, dict):
        raise ValueError(f"expected a JSON object, got {type(data).__name__}")
    return data


SCHEMA_KEYS = {"status", "answer", "citations", "references"}


def _markdown(value, depth: int = 0) -> str:
    """Render nested JSON (dicts / lists) as Markdown bullets; keys become bold labels."""
    pad = "  " * depth
    if isinstance(value, dict):
        lines = []
        for k, v in value.items():
            label = str(k).replace("_", " ").strip()
            if isinstance(v, (dict, list)):
                lines.append(f"{pad}- **{label}**:\n{_markdown(v, depth + 1)}")
            else:
                lines.append(f"{pad}- **{label}**: {v}")
        return "\n".join(lines)
    if isinstance(value, list):
        return "\n".join(_markdown(v, depth) if isinstance(v, (dict, list)) else f"{pad}- {v}" for v in value)
    return f"{pad}{value}"


def answer_text(data: dict) -> str:
    """The answer as shown to the user. Models sometimes return the answer as a JSON object, or put the
    substance (e.g. the list announced by "the following practices:") in extra keys outside the schema;
    those used to be dropped silently. Everything is rendered, schema keys excepted."""
    ans = data.get("answer")
    text = _markdown(ans) if isinstance(ans, (dict, list)) else str(ans or "").strip()
    extras = {k: v for k, v in data.items() if k not in SCHEMA_KEYS and v not in (None, "", [], {})}
    if extras:
        text = (text + "\n\n" + _markdown(extras)).strip()
    return text


def article_refs(refs: list[str]) -> list[str]:
    """Normalize free-form references to article level: 'RGPD, article 17(1)' -> 'GDPR Art. 17'."""
    out = []
    for r in refs:
        for label, num in _REF.findall(str(r)):
            canon = "GDPR" if label.upper() in {"GDPR", "RGPD"} else "AI Act"
            ref = f"{canon} Art. {int(num)}"
            if ref not in out:
                out.append(ref)
    return out


def _applies(chunk: dict) -> str:
    start = dates.applies_from(chunk)
    return f"; applies from {start}" if start else ""


def _sources_block(hits) -> tuple[str, dict[str, dict]]:
    labels, parts = {}, []
    for i, h in enumerate(hits, 1):
        label = f"S{i}"
        labels[label] = h.chunk
        parts.append(f"[{label}] {h.chunk['header']} ({h.chunk['ref']}{_applies(h.chunk)})\n{h.chunk['text']}")
    return "\n\n".join(parts), labels


MAX_OPENING_EXTRAS = 3


def with_opening_paragraphs(hits: list, by_id: dict, max_extra: int = MAX_OPENING_EXTRAS) -> list:
    """For each retrieved later paragraph (e.g. Art. 50(2)), also include paragraph 1 of that article,
    which usually states the core rule. Extras go after the ranked hits, capped at ``max_extra``."""
    have = {h.chunk["chunk_id"] for h in hits}
    extras = []
    for h in hits:
        c = h.chunk
        if c.get("kind") != "article" or not c.get("paragraph") or c["paragraph"] == 1:
            continue
        base = re.sub(r"\.[^.]+(?:\.w\d+)?$", ".1", c["chunk_id"])  # art26.5.w2 -> art26.1, art4a.2 -> art4a.1
        opening = by_id.get(base) or by_id.get(base + ".w1")
        if opening and opening["chunk_id"] not in have:
            have.add(opening["chunk_id"])
            extras.append(Hit(opening, 0.0))
        if len(extras) == max_extra:
            break
    return hits + extras


# Fines provisions name the infringed articles by range ("Articles 8, 11, 25 to 39"), so a question about the
# penalty for breaching Art. 33 never matches Art. 83(4) by words or embeddings: add the fines articles whole.
FINES_ARTICLES = {"gdpr": (83, 84), "aiact": (99, 100, 101)}
_FINES = re.compile(r"\b(?:fines?|penalt\w*|sanctions?|amendes?|p[ée]nalit[ée]s?|punish\w*|sanctionn\w*)\b", re.I)


_TESTING = re.compile(r"\btest|essai|sandbox|bac à sable", re.I)


def without_unasked(hits: list, query: str) -> list:
    """Drop penalties (Art. 99) and real-world testing (Art. 60) unless the question is about them: they rank on
    words such as "deployer" or "provider", and gpt-5-mini then lists them as duties."""
    unasked = {ref for ref, rx in (("AI Act Art. 99", _FINES), ("AI Act Art. 60", _TESTING)) if not rx.search(query)}
    return [h for h in hits if h.chunk.get("article_ref") not in unasked] or hits


def with_fines_articles(hits: list, chunks: list[dict], query: str) -> list:
    """For a question about fines or penalties, append every paragraph of the fines articles of each
    regulation among the hits, in reading order (deterministic; no model involved)."""
    if not hits or not _FINES.search(query):
        return hits
    lang, docs = hits[0].chunk["lang"], {h.chunk["doc"] for h in hits}
    have = {h.chunk["chunk_id"] for h in hits}
    extra = [c for c in chunks if c["doc"] in docs and c["lang"] == lang and c.get("kind") == "article"
             and c.get("article") in FINES_ARTICLES.get(c["doc"], ()) and c["chunk_id"] not in have]
    extra.sort(key=lambda c: (c["doc"], c["article"], c.get("paragraph") or 0, c["chunk_id"]))
    return hits + [Hit(c, 0.0) for c in extra]


DATES_ARTICLE = "AI Act Art. 113"
LITERACY_ARTICLE = "AI Act Art. 4"
DUTY_ARTICLES = {"AI Act Art. 16", "AI Act Art. 26"}  # obligations of providers / deployers of high-risk systems


def with_application_dates(hits: list, by_id: dict) -> list:
    """An AI Act obligation comes with the date it applies from, set by Art. 113 (as amended), which rarely ranks
    by words ("When must we comply?"): append it whenever AI Act articles were retrieved (about 300 tokens).
    A provider's or deployer's duties also include AI literacy (Art. 4, in force since 2025), which shares no
    words with the question: append it with Art. 16 or 26 (about 80 tokens)."""
    if not any(h.chunk.get("doc") == "aiact" and h.chunk.get("kind") == "article" for h in hits):
        return hits
    lang, have = hits[0].chunk["lang"], {h.chunk["chunk_id"] for h in hits}
    refs = {DATES_ARTICLE} | ({LITERACY_ARTICLE} if any(h.chunk.get("article_ref") in DUTY_ARTICLES for h in hits)
                              else set())
    extra = [c for c in by_id.values() if c.get("article_ref") in refs and c["lang"] == lang
             and c["chunk_id"] not in have]
    return hits + [Hit(c, 0.0) for c in sorted(extra, key=lambda c: c["chunk_id"])]


_CHATBOT = re.compile(r"chat\s?bot|conversational|conversationnel|virtual assistant|assistant virtuel|voice\s?bot|"
                      r"talk(?:s|ing)? (?:to|with) (?:an? )?(?:ai|bot)", re.I)
# Someone putting a system to use ("we are buying a tool", "as the deployer"), not asking about dates or literacy.
_DEPLOYING = re.compile(r"\bdeploy|d[ée]ploi|d[ée]ployeur|\bbuy|purchas|achet|acqu[ée]r|\b(?:roll|rolling) out|"
                        r"\bintend to use|\bstart using|\bwe use\b|nous utilisons|mettre en service", re.I)
# Annex III, points 5(b) and (c): private deployers of these systems also need the Art. 27 assessment.
_CREDIT_OR_INSURANCE = re.compile(r"credit|cr[ée]dit|\bloans?\b|mortgage|\blend(?:er|ing)|solvabilit|\bpr[êe]ts?\b|insur|assur(?:anc|eur)", re.I)
ALSO = {"en": "Also triggered:", "fr": "À vérifier aussi :"}
_POINT_5 = ("AI Act Annex III", 4)  # the passage that holds point 5 (tests/test_locate.py checks it on the corpus)
_ASKS_DATES = re.compile(r"\bwhen\b|\bdates?\b|deadline|since|from what|appl(?:y|ies|icable)\b.*\b(?:yet|already|now)\b|"
                         r"amend|omnibus|postpon|delay|moved|\b20[23]\d\b|quand|d[ée]lai|[ée]ch[ée]ance|entr[ée]e? en vigueur|"
                         r"report[ée]|modifi|d[ée]j[àa]|timeline|calendrier|in force", re.I)
# By language: "on" is a pronoun in French only, and "US" is not "us".
_OWN_SITUATION = {"en": re.compile(r"\b(?:[Ww]e|us|[Oo]ur|I|[Mm]y)\b"),
                  "fr": re.compile(r"\b(?:nous|notre|nos|je|mon|ma|mes|on)\b|\bj['’]", re.I)}
# What else is triggered: provisions that bind the user in the situation but share few words with the question.
# (retrieved article, question pattern): both must match when given -> provisions added whole (paragraph None)
# or by paragraph.
# The prompt names the provisions of the entries marked "check" ("ALSO CHECK"): the model tended to leave them out.
LINKED: list[tuple[str | None, re.Pattern | None, tuple[tuple[str, int | None], ...], bool]] = [
    # A breach: every breach is recorded (33(5)); the people affected are told only on a HIGH risk (34(1), (3)).
    # The breach rule of the prompt covers them.
    ("GDPR Art. 33", None, (("GDPR Art. 33", None), ("GDPR Art. 34", None)), False),
    ("GDPR Art. 34", None, (("GDPR Art. 33", None), ("GDPR Art. 34", None)), False),
    # A deployer of a high-risk system deciding about people: tell them (26(11)); automated decisions (GDPR Art. 22).
    # The impact assessment (Art. 27(1)) binds only some deployers: the model must say whether this one is.
    ("AI Act Art. 26", _DEPLOYING, (("AI Act Art. 26", 11), ("AI Act Art. 27", 1), ("GDPR Art. 22", None)), True),
    # Art. 27 names points 5(b) and (c) only by number: without their text a bank was told it is exempt.
    ("AI Act Art. 27", None, (_POINT_5,), False),
    ("AI Act Art. 26", _DEPLOYING, (_POINT_5,), False),
    *((ref, _CREDIT_OR_INSURANCE, (("AI Act Art. 27", 1), _POINT_5), True)
      for ref in ("AI Act Art. 6", "AI Act Art. 26", "AI Act Annex III")),
    # A chatbot must tell people they are talking to an AI system, whoever built the model under it.
    (None, _CHATBOT, (("AI Act Art. 50", 1), ("AI Act Art. 50", 5)), True),
]


def linked_targets(hits: list, query: str, check_only: bool = False) -> set[tuple[str, int | None]]:
    """(article_ref, paragraph or None for the whole article) of the provisions LINKED to the hits and question."""
    refs = {h.chunk.get("article_ref") for h in hits}
    return {t for article, pattern, targets, check in LINKED if (check or not check_only)
            and (article is None or article in refs) and (pattern is None or pattern.search(query)) for t in targets}


def _is_target(chunk: dict, targets: set) -> bool:
    return (chunk.get("article_ref"), None) in targets or (chunk.get("article_ref"), chunk.get("paragraph")) in targets


def with_linked_provisions(hits: list, by_id: dict, query: str) -> list:
    """Append the provisions LINKED to a retrieved article or to the question's wording (deterministic)."""
    if not hits:
        return hits
    lang, have = hits[0].chunk["lang"], {h.chunk["chunk_id"] for h in hits}
    wanted = linked_targets(hits, query)
    extra = [c for c in by_id.values() if c["lang"] == lang and c.get("kind") in ("article", "annex") and c["chunk_id"] not in have
             and _is_target(c, wanted)]
    extra.sort(key=lambda c: (c["doc"], c.get("article") or 0, c.get("paragraph") or 0, c["chunk_id"]))
    return hits + [Hit(c, 0.0) for c in extra]


_YES_NO = re.compile(r"(?:and |so |but |et |mais |alors )?(?:do|does|did|is|are|was|were|can|could|should|shall|"
                     r"must|may|might|will|would|has|have|had|am|est-ce|y a-t-il|\w+-(?:t-)?(?:il|elle|ils|elles|on|"
                     r"je|tu|nous|vous))\b", re.I)
NOTE = "AMENDMENTS"
_NOTE_REF = re.compile(r";\s*AMENDMENTS\b|\bAMENDMENTS;\s*|\s*\(AMENDMENTS\)")
# A closing "Citations:" line (gpt-5-mini), bare or with a pointer such as "see attached quotes": the quotations
# are shown as cards below the answer.
# Also a closing pointer sentence: "Citations provided below.", "See the quotes below.", "Sources ci-dessous." (live, 10 Dec).
_TRAILING_LABEL = re.compile(r"\n+\s*(?:(?:see|voir)\s+(?:the\s+|les\s+)?)?(?:citations?|sources?|quotations?|quotes|"
                             r"r[ée]f[ée]rences?|extraits?)\s*(?::[^\n]*|(?:(?:are\s+|sont\s+)?(?:provided|shown|listed|"
                             r"attached|fournie?s?|indiqu[ée]e?s?)\s+)?(?:below|attached|ci-dessous|ci-jointe?s?)?\s*\.?)$",
                             re.I)
_SOURCE_LABELS = re.compile(r"[ \t]*(?:[\[(]S\d+[\])])+")  # "[S7]", "(S7)": internal source numbers
# gpt-5-mini sometimes ends a list item with its supporting quote ("- Keep the logs ...: "shall keep the logs...""),
# which the citation cards below the answer already show.
_ITEM_QUOTE = re.compile(r"^(\s*[-*•].*?):\s*[\"“][^\"”\n]{15,}[\"”][ \t]*\.?[ \t]*$", re.M)
# A group heading glued to the opening sentence ("... from 2 December 2027. Before you sign:") goes on its own line.
_GLUED_HEADING = re.compile(r"(?<=[.!?])[ \t]+([A-ZÀ-Ý][^.:\n]{2,60}:)[ \t]*\n")
# gpt-5-mini sometimes writes a list on one line ("Before you sign: - Confirm ... 2027. Before go-live: - Assign"):
# a " - " after a full stop, colon or semicolon starts a new list item.
_INLINE_ITEM = re.compile(r"(?<=[.:;!?»\"”)])[ \t]+-[ \t]+(?=\S)")


def _quotes_note(quote: str, note: str) -> bool:
    """A quote copied from the AMENDMENTS note (not from the law), ignoring case, spacing and edge punctuation."""
    q = " ".join(fold(quote).split()).strip(" .,;:\"“”«»…")
    return bool(note) and len(q) >= 20 and q in " ".join(fold(note).split())


# "[AI Act Art. 26(1)]": a provision reference in square brackets is read (and dropped) like one in round brackets.
_SQUARE_REF = re.compile(r"\[((?:GDPR|RGPD|AI\s*Act|Art\b|Art\.|Articles?\b|article|Annex|Recital|consid)[^\[\]\n]*\d[^\[\]\n]*)\]",
                         re.I)


def tidy_layout(answer: str) -> str:
    answer = _SQUARE_REF.sub(r"(\1)", _SOURCE_LABELS.sub("", _NOTE_REF.sub("", answer)))
    answer = re.sub(r"(?m)^- - ", "  - ", _INLINE_ITEM.sub("\n- ", answer))  # "- - item": a sub-item
    return _GLUED_HEADING.sub(r"\n\n\1\n", _ITEM_QUOTE.sub(r"\1.", answer))
_VERDICT = re.compile(r"\s*(?:yes|no|oui|non)\s*[.,!:;—–-]\s*", re.I)


def is_yes_no(question: str) -> bool:
    asked = [s.strip() for s in re.findall(r"[^.?!]*\?", question)] or [question.strip()]
    return any(_YES_NO.match(s) for s in asked)


def without_false_verdict(answer: str, question: str) -> str:
    """Drop a leading "Yes." / "Non," when the question is not a yes/no question ("What must we do?")."""
    m = _VERDICT.match(answer)
    if not m or is_yes_no(question):
        return answer
    rest = answer[m.end():]
    return rest[:1].upper() + rest[1:]


MAX_FULL_ARTICLES = 2  # more when the picker names more
FULL_ARTICLE_CHARS = 40_000  # about 10k tokens of extra context; the longest article in the corpus is 18.8k chars


def with_located(hits: list, by_id: dict, refs: list[str], lang: str) -> list:
    """Put the provisions picked by title (copilot.locate) first: with_full_articles then adds
    them whole. Annexes have no "whole article" step, so all their passages are added here."""
    lead = []
    for ref in refs:
        parts = [c for c in by_id.values() if c.get("article_ref") == ref and c["lang"] == lang]
        lead += parts if parts and parts[0].get("kind") == "annex" else parts[:1]
    first = {c["chunk_id"] for c in lead}
    return [Hit(c, 0.0) for c in lead] + [h for h in hits if h.chunk["chunk_id"] not in first]


def with_full_articles(hits: list, by_id: dict, max_articles: int = MAX_FULL_ARTICLES,
                       budget: int = FULL_ARTICLE_CHARS) -> list:
    """Retrieve on paragraphs, answer from articles: give the model every paragraph of the best-ranked
    articles, in reading order. A paragraph alone is precise to search but incomplete to answer from: the
    cases, exceptions and list items of one rule sit in other paragraphs, or in the next window of a long one.
    An article is added whole or not at all (half an article is the failure this fixes)."""
    have = {h.chunk["chunk_id"] for h in hits}
    out, spent = list(hits), 0
    done: set[str] = set()
    for h in hits:
        c, ref = h.chunk, h.chunk.get("article_ref")
        if len(done) == max_articles:
            break
        if c.get("kind") != "article" or not ref or ref in done:
            continue
        rest = [x for x in by_id.values() if x.get("article_ref") == ref and x.get("kind") == "article"
                and x["lang"] == c["lang"] and x["chunk_id"] not in have]
        cost = sum(len(x["text"]) for x in rest)
        if spent + cost > budget:
            continue  # a shorter article further down may still fit
        done.add(ref)
        spent += cost
        have.update(x["chunk_id"] for x in rest)
        out += [Hit(x, 0.0) for x in rest]
    groups: dict[str, list] = {}  # articles in rank order of first appearance, their paragraphs in reading order
    for h in out:
        groups.setdefault(h.chunk.get("article_ref") or h.chunk["chunk_id"], []).append(h)
    return [h for g in groups.values() for h in sorted(g, key=lambda h: (h.chunk.get("paragraph") or 0, h.chunk["chunk_id"]))]


def answer_question(
    question: str, *, index: BM25Index, llm: LLM, lang: str | None = None, k: int = 6, expand_opening: bool = True,
    history: list[dict] | None = None, guard: bool = False, helper: LLM | None = None, full_articles: bool = True,
) -> AnswerResult:
    """helper: model for the short guard and follow-up rewriting calls (e.g. a free model when ``llm`` is paid).
    full_articles: give the model the whole text of the best-ranked articles (off only to measure its effect)."""
    with telemetry.span("copilot.answer", **{"copilot.k": k}) as s:
        res = _answer_question(question, index=index, llm=llm, lang=lang, k=k, expand_opening=expand_opening,
                               history=history, guard=guard, helper=helper or llm, full_articles=full_articles)
        telemetry.set_attrs(
            s,
            **{
                "copilot.history_turns": len(history or []),
                "copilot.lang": res.lang,
                "copilot.status": res.status,
                "copilot.question_length": len(res.question),
                "copilot.redactions": len(res.redactions),
                "copilot.sources": len(res.sources),
                "copilot.citations.valid": len(res.citations),
                "copilot.citations.rejected": len(res.rejected),
                "gen_ai.system": llm.provider,
                "gen_ai.request.model": llm.model,
                "gen_ai.usage.input_tokens": res.usage.get("input_tokens"),
                "gen_ai.usage.output_tokens": res.usage.get("output_tokens"),
            },
        )
        return res


def clean_history(history: list[dict] | None) -> list[dict]:
    """Last turns only, valid roles, personal data redacted, long turns truncated."""
    out = []
    for turn in (history or [])[-MAX_HISTORY_TURNS:]:
        role, content = turn.get("role"), str(turn.get("content") or "").strip()
        if role in ("user", "assistant") and content:
            out.append({"role": role, "content": redact(content)[0][:MAX_HISTORY_CHARS]})
    return out


def _transcript(history: list[dict]) -> str:
    return "\n".join(f"{'USER' if t['role'] == 'user' else 'ASSISTANT'}: {t['content']}" for t in history)


def condense_with_relevance(history: list[dict], question: str, llm: LLM, lang: str | None = None) -> tuple[str, bool | None]:
    """Rewrite a follow-up ("and for fines?") as a standalone question, so retrieval knows what it is about, and
    say whether it is a genuine question about the regulations (None when the model did not say).
    On any failure, fall back to the previous user question plus the follow-up."""
    write_in = f"\n\nWrite the standalone question in {LANG_NAME[lang]}." if lang in LANG_NAME else ""
    messages = [
        {"role": "system", "content": SYSTEM_CONDENSE},
        {"role": "user", "content": f"CONVERSATION:\n{_transcript(history)}\n\nLAST MESSAGE: {question}{write_in}"},
    ]
    relevant = None
    try:
        data = parse_json(llm.complete(messages, max_tokens=300).text)
        rewritten = re.sub(r"[*`_]{1,3}", "", str(data.get("question") or "")).strip()  # shown as plain text
        relevant = data.get("relevant") if isinstance(data.get("relevant"), bool) else None
    except (LLMError, ValueError):
        rewritten = ""
    earlier = [" ".join(t["content"].lower().split()) for t in history if t["role"] == "user" and len(t["content"]) >= 20]
    folded = " ".join(rewritten.lower().split())
    copies_earlier = any(e in folded and e not in " ".join(question.lower().split()) for e in earlier)
    if len(rewritten) >= 3 and not copies_earlier:  # a rewrite that pastes an earlier question would search for it
        return rewritten[:2000], relevant
    # No usable rewrite (model failed or rate-limited): a full question with its own legal vocabulary stands
    # alone; a short follow-up ("and the fines?") borrows the previous question.
    if has_domain_terms(question) and len(question.split()) >= 6:
        return question, relevant
    last_user = next((t["content"] for t in reversed(history) if t["role"] == "user"), "")
    return f"{last_user} {question}".strip(), relevant


def condense_question(history: list[dict], question: str, llm: LLM, lang: str | None = None) -> str:
    return condense_with_relevance(history, question, llm, lang)[0]


def _answer_question(question: str, *, index, llm: LLM, lang: str | None, k: int, expand_opening: bool,
                     history: list[dict] | None = None, guard: bool = False, helper: LLM | None = None,
                     full_articles: bool = True) -> AnswerResult:
    helper = helper or llm
    question, redactions = redact(question)  # before retrieval, the LLM, the cache and any log
    lang = lang or detect_lang(question)
    res = AnswerResult(question=question, lang=lang, status="refused", answer="", disclosure=DISCLOSURE[lang], model=llm.model, redactions=redactions)
    turns = clean_history(history)

    def decline(kind: str) -> AnswerResult:
        # An injection is shown as off_topic (same UI and metrics); only the wording says what was detected.
        res.status, res.answer = ("off_topic" if kind == "injection" else kind), GUARD_MSG[kind][lang]
        if kind != "about" and plain.enabled("COPILOT_PLAIN_REPLIES"):  # "about" is fixed text, never generated
            text = plain.reply(kind, question, lang, helper)
            res.answer, res.rewrite = (text, "generated") if text else (res.answer, "fallback:reply")
        return res

    if guard:  # product-only input guard (evaluations measure the pipeline without it)
        verdict = assess(question, history=turns, llm=helper)
        if verdict.kind != "ok":
            return decline(verdict.kind)
    standalone = question
    if turns:
        # The conversation is context for understanding the question, never a source: citations must still
        # be verbatim quotes of retrieved regulation text, so a forged earlier turn cannot be "verified".
        standalone, relevant = condense_with_relevance(turns, question, helper, lang)
        # The small rewriting model sometimes calls a real question off topic: trust the domain vocabulary
        # first (as the input guard does), and let its verdict decide only for messages without it.
        if guard and relevant is False and not has_domain_terms(question):
            return decline("off_topic")
        if standalone != question:
            res.standalone_question = standalone
    # Redaction placeholders and "my name is" preambles are noise for retrieval; the LLM still sees them.
    search_query = re.sub(r"\[(?:NAME|EMAIL|PHONE|IBAN|NIR|CARD|IP)\]|\b(?:my name is|je m['’]appelle)\b", " ", standalone, flags=re.I)
    with telemetry.span("copilot.retrieve", **{"copilot.k": k}) as rs:
        try:
            hits = index.search(search_query, lang, k)
        except LLMError:  # a vector-only index with the embeddings API down (hybrid indexes fall back themselves)
            res.status, res.answer, res.error_kind = "unavailable", UNAVAILABLE[lang], "provider"
            return res
        picks = locate.pick(standalone, index, lang, helper) if full_articles and getattr(index, "by_id", None) else []
        hits = with_located(hits, index.by_id, picks, lang) if picks else hits
        if expand_opening and getattr(index, "by_id", None):
            hits = with_opening_paragraphs(hits, index.by_id)
        if full_articles and getattr(index, "by_id", None):
            hits = with_full_articles(hits, index.by_id, max(MAX_FULL_ARTICLES, len(picks)))
            hits = with_fines_articles(hits, list(index.by_id.values()), standalone)
        if getattr(index, "by_id", None):
            hits = with_linked_provisions(hits, index.by_id, standalone)
            hits = with_application_dates(hits, index.by_id)
        hits = without_unasked(hits, standalone)
        telemetry.set_attrs(rs, **{"copilot.hits": len(hits)})
    res.sources = [{"label": f"S{i}", "chunk_id": h.chunk["chunk_id"], "ref": h.chunk["ref"], "header": h.chunk["header"], "score": h.score} for i, h in enumerate(hits, 1)]
    res.law = law_versions([h.chunk for h in hits])
    if not hits:
        res.answer = UNVERIFIED[lang]
        return res

    block, labels = _sources_block(hits)
    ai_act = any(h.chunk.get("doc") == "aiact" for h in hits)
    own = bool(_OWN_SITUATION[lang].search(standalone))
    # Each AI Act source already says from when it applies; the full table is for questions about dates or duties.
    note = f"{dates.amendment_note()}\n\n" if ai_act and (own or _ASKS_DATES.search(standalone)) else ""
    extra = "".join(rules.format(lang_name=LANG_NAME[lang]) for rules, on in (
        (RULES_SITUATION, own), (RULES_AI_ACT, ai_act), (RULES_AMENDED, note),
        (RULES_BREACH, any(h.chunk.get("article_ref") in ("GDPR Art. 33", "GDPR Art. 34") for h in hits))) if on)
    to_check = linked_targets(hits, standalone, check_only=True) if own else set()
    linked = list(dict.fromkeys(h.chunk["ref"] for h in hits if h.chunk.get("kind") == "article"
                                and _is_target(h.chunk, to_check)))
    # Retrieval adds them for what else the situation triggers; the model tended to leave them out (live, 10 Dec).
    related = (f"ALSO CHECK: {', '.join(linked)} often bind someone in this situation. For each that binds the user, "
               f"add one line under \"{ALSO[lang]}\", if not said already, saying what they must do, from when, citing it.\n\n"
               if linked else "")
    user_msg = f"SOURCES:\n\n{block}\n\n{note}{related}QUESTION: {question}"
    if turns:  # without history the prompt is byte-identical to before (evaluation cache stays valid)
        user_msg = (f"CONVERSATION SO FAR (context only, not a source):\n{_transcript(turns)}\n\n{user_msg}"
                    + (f"\nSTANDALONE FORM: {standalone}" if standalone != question else ""))
    messages = [
        {"role": "system", "content": SYSTEM_RAG.format(lang_name=LANG_NAME[lang], extra=extra)},
        {"role": "user", "content": user_msg},
    ]
    try:
        with telemetry.span("gen_ai.chat", **{"gen_ai.system": llm.provider, "gen_ai.request.model": llm.model}) as cs:
            # Long French lists need room; the paid model gets more (its unused budget costs nothing), while
            # the free models keep the default so evaluation caches stay valid.
            comp = (llm.complete(messages, max_tokens=PAID_ANSWER_MAX_TOKENS) if llm.provider in PAID
                    else llm.complete(messages))
            telemetry.set_attrs(cs, **{"gen_ai.response.model": comp.model, "gen_ai.usage.input_tokens": comp.input_tokens,
                                       "gen_ai.usage.output_tokens": comp.output_tokens, "copilot.cached": comp.cached})
        data = parse_json(comp.text)
    except LLMError as exc:
        # The language model is unreachable, rate-limited or out of free quota. Retrieval still worked, so
        # answer extractively: say so plainly and show the most relevant official passages, verbatim.
        res.status, res.answer = "unavailable", UNAVAILABLE[lang]
        res.extracts = [{"ref": h.chunk["ref"], "header": h.chunk["header"], "text": _trim(h.chunk["text"])}
                        for h in extract_order(hits)[:MAX_EXTRACTS]]
        res.error_kind = "quota" if ("429" in str(exc) or "quota" in str(exc).lower()) else "provider"
        return res
    except ValueError as exc:
        res.status, res.answer = "error", f"{type(exc).__name__}: {exc}"[:300]
        return res
    res.model = comp.model
    res.usage = {"input_tokens": comp.input_tokens, "output_tokens": comp.output_tokens, "latency_s": comp.latency_s, "cached": comp.cached}

    # The AMENDMENTS note is our own summary, not law: a quote of it is dropped, not counted against the answer,
    # whether labelled AMENDMENTS or attributed to a source (gpt-5-mini puts its date lines under Art. 113).
    cited = [c for c in data.get("citations") or [] if str(c.get("source", "")).strip().upper() != NOTE
             and NOTE not in str(c.get("quote") or "") and not _quotes_note(str(c.get("quote") or ""), note)]
    checks = check_citations(cited, labels)
    res.citations = [{"label": c.label, "chunk_id": c.chunk_id, "ref": c.ref, "quote": c.quote} for c in checks if c.valid]
    res.rejected = [{"label": c.label, "ref": c.ref, "quote": c.quote, "reason": c.reason} for c in checks if not c.valid]
    answer = tidy_layout(_TRAILING_LABEL.sub("", without_false_verdict(answer_text(data), question)))

    if data.get("status") == "insufficient_sources":
        # Nothing was answered, so nothing is cited: quoting unrelated provisions under a refusal misleads.
        res.status, res.answer, res.citations, res.rejected = "refused", answer or UNVERIFIED[lang], [], []
        if plain.enabled("COPILOT_PLAIN_REPLIES"):
            text = plain.reply("refused", question, lang, helper)
            res.answer, res.rewrite = (text, "generated") if text else (res.answer, "fallback:reply")
    elif not res.citations:
        res.status, res.answer = "unverified", UNVERIFIED[lang]
    else:
        cited_chunks = [labels[c["label"]] for c in res.citations]
        res.grounding_issue = grounding_issue(standalone, cited_chunks)
        res.uncited = uncited_provisions(answer, cited_chunks)
        if res.uncited and not res.grounding_issue:
            res.grounding_issue = "uncited_provision"
        res.status = "partially_verified" if (res.rejected or res.grounding_issue
                                              or any(c.reason == "trimmed" for c in checks)) else "verified"
        res.answer = without_bracket_refs(with_quoted_list(answer, res.citations))
        if plain.enabled():
            text, res.rewrite, usage = plain.rewrite(question, res.answer, [c["quote"] for c in res.citations], lang, llm)
            # Defence in depth: the verifier re-checks every verified quote that appears in the rewritten text.
            shown = [{"source": c["label"], "quote": c["quote"]} for c in res.citations if c["quote"] in (text or "")]
            if text and all(c.valid for c in check_citations(shown, labels)):
                res.answer = text
            elif text:
                res.rewrite = "fallback:reverify"
            if usage:
                res.usage["rewrite"] = usage
        if ai_act:
            check_dates(res, labels)
    return res


# Matched on folded text (no accents, lower case).
_NAMES = {
    "gdpr": re.compile(r"\b(?:gdpr|rgpd|general data protection regulation|reglement general sur la protection des "
                       r"donnees|2016/679)\b"),
    "aiact": re.compile(r"\b(?:ai act|artificial intelligence act|ai regulation|reglement (?:europeen )?(?:sur "
                        r"l['’] ?)?(?:ia|intelligence artificielle)|2024/1689)\b"),
}


def named_docs(question: str) -> set[str]:
    """The regulations a question names ("under the GDPR" -> {"gdpr"}); empty when it names none."""
    folded = fold(question)
    return {doc for doc, rx in _NAMES.items() if rx.search(folded)}


def grounding_issue(question: str, cited: list[dict]) -> str | None:
    """The verifier proves a quote is verbatim, not that its provision is about the question. A breach question
    answered from memory cited GDPR Recital 23 and AI Act Art. 71(1) ("EU database"), every quote verbatim.
    An answer needs at least one quote from binding text (an article or annex) of the regulation the question
    names, or of either regulation when it names none. Otherwise say why: "other_regulation" when no quote comes
    from the named regulation, "recitals_only" when they are all recitals of it. ``cited``: the cited chunks."""
    docs = named_docs(question) or set(_NAMES)
    if any(c.get("doc") in docs and c.get("kind") != "recital" for c in cited):
        return None
    return "recitals_only" if any(c.get("doc") in docs for c in cited) else "other_regulation"


_DOC_LABEL = r"(GDPR|RGPD|AI\s*Act|AIA|r[èe]glement\s+(?:IA|sur\s+l['’]\s?IA))"
_PROVISION = re.compile(r"(?:\b(Art(?:icles?|\.)?|article)\s*(\d+)|\b(Annexe?)\s+([IVXLC]+)\b|\b(Recitals?|consid[ée]rants?)"
                        r"\s*(\d+))", re.I)
_BRACKETED = re.compile(r"\(((?:[^()]|\([^()]*\))*)\)")


def _doc(label: str) -> str:
    return "gdpr" if label.upper() in {"GDPR", "RGPD"} else "aiact"


def provisions(text: str) -> list[tuple[str | None, str, str]]:
    """(doc or None, kind, number) for each provision named in brackets: "(Art. 34(1) GDPR)" -> ("gdpr", "art", "34").
    The regulation named in the same part of the bracket ("Art. 26(11) AI Act; Art. 22 GDPR") applies to the
    provisions of that part, else the only one named in the whole bracket, else none (either regulation)."""
    out = []

    def docs(s: str) -> list[tuple[int, str]]:
        return [(m.start(), _doc(m.group(1))) for m in re.finditer(_DOC_LABEL, s, re.I)]

    for seg in _BRACKETED.findall(text):
        whole = {d for _, d in docs(seg)}
        for part in re.split(r";|,\s*(?=(?:Art|article|Annex|Recital|consid))", seg, flags=re.I):
            labels = docs(part)
            for m in _PROVISION.finditer(part):
                if len({d for _, d in labels}) == 1:
                    doc: str | None = labels[0][1]
                elif labels:
                    doc = next((d for pos, d in reversed(labels) if pos < m.start()), labels[0][1])
                else:
                    doc = next(iter(whole)) if len(whole) == 1 else None
                kind = "art" if m.group(1) else "annex" if m.group(3) else "recital"
                num = m.group(2) or (m.group(4) or "").upper() or m.group(6)
                if (doc, kind, num) not in out:
                    out.append((doc, kind, num))
    return out


def uncited_provisions(answer: str, cited: list[dict]) -> list[str]:
    """Articles the answer names in brackets ("(Art. 34(1))") without quoting them. The verifier checks the
    quotes, not the prose: a line stating an Art. 34 duty while only Art. 33 is quoted is not verified. Only
    articles set duties: an unquoted annex or recital named for context ("(Annex III)") is not counted."""
    have = {key for c in cited for key in provisions(f"({c.get('ref', '')})")}
    missing = []
    for doc, kind, num in provisions(answer):
        if kind == "art" and not any(k == kind and n == num and (doc is None or d == doc) for d, k, n in have):
            missing.append(f"{'GDPR ' if doc == 'gdpr' else 'AI Act ' if doc == 'aiact' else ''}Art. {num}")
    return missing


def check_dates(res: AnswerResult, labels: dict[str, dict]) -> None:
    """Quotes can be verbatim and the dates still wrong (a transitional clause read as the start date, or text
    since amended). Each AI Act date the answer states must agree with copilot.dates: if one does not, the
    answer is no longer "verified", and the table's dates are appended, with Art. 113 / 111 quoted when retrieved."""
    cited = {d for c in res.citations for d in dates.find_dates(dates.applies_from(labels[c["label"]]) or "")}
    issues = dates.check_answer(res.answer, cited)
    if not issues:
        return
    note, used = dates.correction(issues, res.lang)
    res.status, res.answer = "partially_verified", f"{res.answer}\n\n{note}"
    res.date_issues = [i.to_dict() for i in issues]
    wanted = [{"source": label, "quote": m.quote[res.lang]} for m in used if m.article_ref
              for label, chunk in labels.items() if chunk.get("article_ref") == m.article_ref]
    have = {(c["label"], c["quote"]) for c in res.citations}
    for c in check_citations(wanted, labels):
        if c.valid and (c.label, c.quote) not in have:
            have.add((c.label, c.quote))
            res.citations.append({"label": c.label, "chunk_id": c.chunk_id, "ref": c.ref, "quote": c.quote})


_BRACKET_REF = re.compile(r"\s*\((?=\s*(?:GDPR|RGPD|AI\s*Act|Art\b|Art\.|Articles?\b|article|Annex|Annexe|Recitals?|Consid)[^)]*\d)", re.I)


def without_bracket_refs(text: str) -> str:
    """Drop bracketed provision references such as "(Art. 22(2)(a))" from the answer text: the cited provisions
    are shown with each verified quotation, and the prose reads better without them. Deterministic, so the
    model still writes item by item (asking it to omit numbers made it answer "see the items below")."""
    out, i = [], 0
    for m in _BRACKET_REF.finditer(text):
        if m.start() < i:
            continue
        depth, j = 0, m.end() - 1
        while j < len(text):
            depth += {"(": 1, ")": -1}.get(text[j], 0)
            if depth == 0:
                break
            j += 1
        if depth:  # unbalanced: leave the text as it is
            continue
        out.append(text[i:m.start()] + "\0")
        i = j + 1
    # "- Assign oversight: (Art. 26(2))" would end on its colon; one that introduces sub-items keeps it.
    text = re.sub(r"(?m)^([ \t]*[-*•] .*?):[ \t]*\0[\0 \t]*$(?!\n[ \t]+[-*•])", r"\1.", "".join(out) + text[i:])
    text = re.sub(r"[ \t]+([.,;:])", r"\1", text.replace("\0", ""))
    text = re.sub(r":\.(?!\.)", ".", text)  # "... capacity: (Art. 37(1)(a))." left ":."
    return re.sub(r"(?<![.])([.!?])\.(?!\.)", r"\1", text)  # "...systems). (Art. 113)." left a second full stop


def with_quoted_list(answer: str, citations: list[dict]) -> str:
    """Some answers are only an introduction ending on a colon ("... notamment :"), with the substance in
    the citations. Append the verified quotes as the list the introduction announces."""
    if not answer.rstrip().endswith(":") or not citations:
        return answer
    items = [f"- « {c['quote']} » ({c['ref']})" for c in citations]
    return answer.rstrip() + "\n" + "\n".join(items)


def closed_book(question: str, *, llm: LLM, lang: str | None = None) -> dict:
    question, _ = redact(question)
    lang = lang or detect_lang(question)
    messages = [
        {"role": "system", "content": SYSTEM_CLOSED.format(lang_name=LANG_NAME[lang])},
        {"role": "user", "content": question},
    ]
    try:
        comp = llm.complete(messages)
        data = parse_json(comp.text)
    except (LLMError, ValueError) as exc:
        return {"status": "error", "answer": str(exc)[:300], "references": [], "usage": {}}
    status = "refused" if data.get("status") == "insufficient_sources" else "answered"
    return {
        "status": status,
        "answer": answer_text(data),
        "references": article_refs(data.get("references") or []),
        "model": comp.model,
        "usage": {"input_tokens": comp.input_tokens, "output_tokens": comp.output_tokens, "latency_s": comp.latency_s, "cached": comp.cached},
    }
