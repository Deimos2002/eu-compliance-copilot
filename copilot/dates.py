"""AI Act application dates, as amended by Regulation (EU) 2026/1744 (Digital Omnibus on AI), and the check
that an answer's dates agree with them.

The table is code, not model output: every milestone carries the provision it comes from and, where the
consolidated text states it, the verbatim EN/FR quote, which the tests verify against the ingested text. An
answer that states an AI Act application date for a topic (high-risk, AI literacy, prohibitions ...) must use
one of that topic's dates; otherwise the answer is not shown as verified and the correct dates are appended.
A topic the rules do not recognise is not checked (no false alarms on dates the table does not cover).
"""
from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass

from copilot.retrieval import fold
from copilot.verify import normalize

AMENDED_BY = {"en": "Regulation (EU) 2026/1744", "fr": "règlement (UE) 2026/1744"}


@dataclass(frozen=True)
class Milestone:
    key: str
    date: dt.date
    topics: tuple[str, ...]
    provision: str             # where the date is set, e.g. "AI Act Art. 113(c)(i)"
    article_ref: str | None    # the chunk that states it ("AI Act Art. 113"), None if outside the corpus
    quote: dict[str, str]      # verbatim from the consolidated text, per language
    what: dict[str, str]       # plain description used in a correction
    previous: dt.date | None = None  # the date before Regulation (EU) 2026/1744 moved it


D = dt.date
MILESTONES = (
    Milestone("entry_into_force", D(2024, 8, 1), ("entry_into_force",), "AI Act Art. 113, first paragraph",
              "AI Act Art. 113",
              {"en": "This Regulation shall enter into force on the twentieth day following that of its publication",
               "fr": "Le présent règlement entre en vigueur le vingtième jour suivant celui de sa publication"},
              {"en": "the AI Act entered into force on 1 August 2024 (it applies in stages)",
               "fr": "le règlement sur l'IA est entré en vigueur le 1er août 2024 (il s'applique par étapes)"}),
    Milestone("chapters_i_ii", D(2025, 2, 2), ("literacy", "prohibited"), "AI Act Art. 113(a)", "AI Act Art. 113",
              {"en": "Chapters I and II shall apply from 2 February 2025",
               "fr": "les chapitres I et II s'appliquent à partir du 2 février 2025"},
              {"en": "Chapters I and II, including AI literacy (Art. 4) and the prohibited practices (Art. 5), apply "
                     "from 2 February 2025",
               "fr": "les chapitres I et II, dont la maîtrise de l'IA (art. 4) et les pratiques interdites (art. 5), "
                     "s'appliquent depuis le 2 février 2025"}),
    Milestone("gpai_governance_penalties", D(2025, 8, 2), ("gpai", "penalties"), "AI Act Art. 113(b)",
              "AI Act Art. 113",
              {"en": "Chapter III Section 4, Chapter V, Chapter VII and Chapter XII and Article 78 shall apply from "
                     "2 August 2025",
               "fr": "le chapitre III, section 4, le chapitre V, le chapitre VII, le chapitre XII et l'article 78 "
                     "s'appliquent à partir du 2 août 2025"},
              {"en": "the rules for general-purpose AI models (Chapter V), governance and penalties (Chapter XII, "
                     "except Art. 101) apply from 2 August 2025",
               "fr": "les règles sur les modèles d'IA à usage général (chapitre V), la gouvernance et les sanctions "
                     "(chapitre XII, sauf l'art. 101) s'appliquent depuis le 2 août 2025"}),
    Milestone("omnibus_in_force", D(2026, 7, 27), ("literacy", "amending_act"), "Regulation (EU) 2026/1744, Art. 4",
              None, {},
              {"en": "the amendments of Regulation (EU) 2026/1744, including the new wording of Art. 4 on AI literacy, "
                     "apply since 27 July 2026",
               "fr": "les modifications du règlement (UE) 2026/1744, dont la nouvelle rédaction de l'art. 4 sur la "
                     "maîtrise de l'IA, s'appliquent depuis le 27 juillet 2026"}),
    Milestone("articles_102_110", D(2026, 7, 27), ("amending_act",), "AI Act Art. 113(d)", "AI Act Art. 113",
              {"en": "Articles 102 to 110 shall apply from 27 July 2026",
               "fr": "les articles 102 à 110 sont applicables à partir du 27 juillet 2026"},
              {"en": "Articles 102 to 110 apply from 27 July 2026",
               "fr": "les articles 102 à 110 s'appliquent depuis le 27 juillet 2026"}),
    Milestone("general", D(2026, 8, 2), ("general", "transparency", "penalties", "gpai"),
              "AI Act Art. 113, second paragraph", "AI Act Art. 113",
              {"en": "It shall apply from 2 August 2026", "fr": "Il est applicable à partir du 2 août 2026"},
              {"en": "the rest of the AI Act, including the transparency duties of Art. 50, applies from 2 August 2026",
               "fr": "le reste du règlement, dont les obligations de transparence de l'art. 50, s'applique depuis le "
                     "2 août 2026"}),
    Milestone("new_prohibitions", D(2026, 12, 2), ("prohibited",), "AI Act Art. 113(a)", "AI Act Art. 113",
              {"en": "Article 5(1a) and (1b) which shall apply from 2 December 2026",
               "fr": "qui s'appliquent à partir du 2 décembre 2026"},
              {"en": "the prohibitions added in Art. 5(1), points (ba) and (bb), apply from 2 December 2026",
               "fr": "les interdictions ajoutées à l'art. 5, paragraphe 1, points b bis) et b ter), s'appliquent à "
                     "partir du 2 décembre 2026"}),
    Milestone("legacy_generative", D(2026, 12, 2), ("transparency",), "AI Act Art. 111(4)", "AI Act Art. 111",
              {"en": "shall take the necessary steps in order to comply with Article 50(2) by 2 December 2026",
               "fr": "prennent les mesures nécessaires pour se conformer à l'article 50, paragraphe 2, d'ici au "
                     "2 décembre 2026"},
              {"en": "generative AI systems placed on the market before 2 August 2026 must comply with Art. 50(2) "
                     "by 2 December 2026",
               "fr": "les systèmes d'IA générative mis sur le marché avant le 2 août 2026 doivent respecter "
                     "l'art. 50, paragraphe 2, d'ici au 2 décembre 2026"}),
    Milestone("legacy_gpai", D(2027, 8, 2), ("gpai",), "AI Act Art. 111(3)", "AI Act Art. 111",
              {"en": "shall take the necessary steps in order to comply with the obligations laid down in this "
                     "Regulation by 2 August 2027",
               "fr": "prennent les mesures nécessaires pour se conformer aux obligations prévues par le présent "
                     "règlement au plus tard le 2 août 2027"},
              {"en": "general-purpose AI models placed on the market before 2 August 2025 must comply by 2 August 2027",
               "fr": "les modèles d'IA à usage général mis sur le marché avant le 2 août 2025 doivent être en "
                     "conformité au plus tard le 2 août 2027"}),
    Milestone("high_risk_annex_iii", D(2027, 12, 2), ("high_risk", "annex_iii"), "AI Act Art. 113(c)(i)",
              "AI Act Art. 113",
              {"en": "2 December 2027 as regards AI systems classified as high-risk pursuant to Article 6(2) and "
                     "Annex III",
               "fr": "du 2 décembre 2027 en ce qui concerne les systèmes d'IA classés comme étant à haut risque en "
                     "vertu de l'article 6, paragraphe 2, et de l'annexe III"},
              {"en": "the obligations for high-risk AI systems listed in Annex III (Chapter III, Sections 1 to 3) "
                     "apply from 2 December 2027",
               "fr": "les obligations relatives aux systèmes d'IA à haut risque de l'annexe III (chapitre III, "
                     "sections 1 à 3) s'appliquent à partir du 2 décembre 2027"}, D(2026, 8, 2)),
    Milestone("high_risk_annex_i", D(2028, 8, 2), ("high_risk", "annex_i"), "AI Act Art. 113(c)(ii)",
              "AI Act Art. 113",
              {"en": "2 August 2028 as regards AI systems classified as high-risk pursuant to Article 6(1) and Annex I",
               "fr": "du 2 août 2028 en ce qui concerne les systèmes d'IA classés à haut risque en vertu de "
                     "l'article 6, paragraphe 1, et de l'annexe I"},
              {"en": "for high-risk AI systems covered by the product legislation in Annex I, they apply from "
                     "2 August 2028",
               "fr": "pour les systèmes d'IA à haut risque couverts par la législation de l'annexe I, elles "
                     "s'appliquent à partir du 2 août 2028"}, D(2027, 8, 2)),
    Milestone("public_authorities", D(2030, 8, 2), ("high_risk", "annex_iii", "annex_i"), "AI Act Art. 111(2)",
              "AI Act Art. 111",
              {"en": "shall take the necessary steps to comply with the requirements and obligations laid down in "
                     "this Regulation by 2 August 2030",
               "fr": "prennent les mesures nécessaires pour se conformer aux exigences et obligations prévues dans "
                     "le présent règlement au plus tard le 2 août 2030"},
              {"en": "high-risk AI systems already in use by public authorities must comply by 2 August 2030",
               "fr": "les systèmes d'IA à haut risque déjà utilisés par des autorités publiques doivent être en "
                     "conformité au plus tard le 2 août 2030"}),
    Milestone("large_scale_it", D(2030, 12, 31), ("large_scale_it",), "AI Act Art. 111(1)", "AI Act Art. 111",
              {"en": "shall be brought into compliance with this Regulation by 31 December 2030",
               "fr": "sont mis en conformité avec le présent règlement au plus tard le 31 décembre 2030"},
              {"en": "AI systems in the large-scale EU IT systems of Annex X placed on the market before 2 August 2027 "
                     "must comply by 31 December 2030",
               "fr": "les systèmes d'IA des systèmes d'information à grande échelle de l'annexe X mis sur le marché "
                     "avant le 2 août 2027 doivent être en conformité au plus tard le 31 décembre 2030"}),
)

# Dates that are not application dates but cut-offs named in Art. 111 ("placed on the market before ...").
CUTOFFS = {"transparency": {D(2026, 8, 2)}, "gpai": {D(2025, 8, 2)}, "large_scale_it": {D(2027, 8, 2)}}

# Topic rules on the folded (lower-case, unaccented) sentence. A more specific topic hides a generic one.
TOPICS = {
    "large_scale_it": r"large[- ]scale|grande echelle|\bannexe? x\b",
    "annex_iii": r"\bannexe? iii\b",
    "annex_i": r"\bannexe? i\b(?! ?[iv])",
    "high_risk": r"high[- ]risk|haut risque",
    "literacy": r"literacy|maitrise de l.?ia|\bart(?:icle)?\.? ?4\b(?!\.\d)|\btrain\w* (?:\w+ ){0,3}staff|\bform\w* (?:\w+ ){0,3}personnel",
    "prohibited": r"prohibit|interdi",
    "gpai": r"general[- ]purpose ai|\bgpai\b|d.?ia a usage general",
    "transparency": r"transparen|article 50\b|art\. ?50\b|synthetic|deep ?fake|chatbot|hypertrucage|contenus? de synthese|"
                    r"interact\w* (?:directly )?with (?:natural persons|an ai)|"
                    r"interag\w* (?:directement )?avec (?:des personnes physiques|un systeme d.?ia)",
    "penalties": r"penalt|\bfines?\b|sanction|amendes?\b",
    "entry_into_force": r"entry into force|entered into force|entre(?:ra)? en vigueur",
    # Weakest: a sentence about chapters or the whole Regulation restates Art. 113 (see topics_of).
    # Art. 78 and 102 to 110 have their own dates in Art. 113 and are named on their own when its schedule is listed.
    "schedule": r"\bart(?:icle)?s?\.? ?(?:78|102)\b|\bchapters?\b|\bchapitres?\b|this regulation|the (?:rest of the |whole )?(?:regulation|ai act)\b|"
                r"\ble (?:present |reste du )?reglement\b|texte entier|\bart(?:icle)?\.? ?113\b",
}
SCHEDULE = "schedule"
HIDES = {"large_scale_it": {"high_risk"}, "annex_iii": {"high_risk"}, "annex_i": {"high_risk"}}
_TOPIC_RE = {k: re.compile(v) for k, v in TOPICS.items()}

_MONTHS = {
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6, "july": 7, "august": 8,
    "september": 9, "october": 10, "november": 11, "december": 12,
    "janvier": 1, "fevrier": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6, "juillet": 7, "aout": 8,
    "septembre": 9, "octobre": 10, "novembre": 11, "decembre": 12,
}
_MON = "|".join(sorted(_MONTHS, key=len, reverse=True)) + "|jan|feb|mar|apr|jun|jul|aug|sept|sep|oct|nov|dec"
_DATE = re.compile(
    rf"\b(?P<d>\d{{1,2}})(?:er|st|nd|rd|th)?\s+(?P<m>{_MON})\.?\s+(?P<y>20\d\d)\b"
    rf"|\b(?P<m2>{_MON})\.?\s+(?P<d2>\d{{1,2}}),?\s+(?P<y2>20\d\d)\b"
    r"|\b(?P<y3>20\d\d)-(?P<m3>\d\d)-(?P<d3>\d\d)\b"
)
# "applies from the entry into force" without a date: the AI Act's own entry into force.
_FROM_ENTRY = re.compile(r"(?:from|since|as from|a partir de|des|depuis)\s+(?:the |its |l.|son |sa )?"
                         r"(?:regulation.s |ai act.s )?(?:entry into force|entree en vigueur)")
_SENTENCE = re.compile(r"(?<=[.;!?])(?<![Aa]rt\.)\s+|\n+")  # "Art. 78" does not end a sentence
_PAREN = re.compile(r"\([^()]*\)")
_QUOTED = re.compile(r"«[^»]*»|“[^”]*”|\"[^\"\n]*\"")  # the law quoted verbatim is not a claim of the answer
# A sentence saying a date was moved may name the old one ("postponed from 2 August 2026 to 2 December 2027").
_SUPERSEDED_TALK = re.compile(r"origin|previous|initial|postpon|delay|defer|moved|pushed|instead|replac|amend|"
                              r"no longer|was set|were due|was due|report|auparavant|au lieu|decal|repouss|modifi")


def superseded(topic: str) -> set[dt.date]:
    return {m.previous for m in MILESTONES if topic in m.topics and m.previous}


def _cap(s: str) -> str:
    return s[0].upper() + s[1:]


def amendment_note() -> str:
    """What Regulation (EU) 2026/1744 changed, and every application date of the table, for the model: the
    consolidated sources show the new text only, and Art. 113 names chapters, not the articles in them."""
    moved = [f"- {_cap(m.what['en'])} (before the amendment: {m.previous.day} {m.previous:%B %Y})."
             for m in MILESTONES if m.previous]
    return "\n".join([
        "AMENDMENTS (Regulation (EU) 2026/1744 of 8 July 2026, in force since 27 July 2026; the sources are the "
        "consolidated AI Act text, which already includes them):", *moved,
        "- Article 4 (AI literacy) was replaced by a new text; it still applies from 2 February 2025 (Chapter I).",
        "- New prohibitions in Article 5(1), points (ba) and (bb), apply from 2 December 2026.",
        "APPLICATION DATES (Article 113 as amended). Chapters I and II are Articles 1 to 5 only: every other "
        "obligation, including the transparency duties of Article 50 (Chapter IV), applies from its own date below.",
        *(f"- {_cap(m.what['en'])} ({m.provision})." for m in MILESTONES),
    ])


def applies_from(chunk: dict) -> str | None:
    """When an AI Act provision applies (Art. 113), in words: Art. 113 names chapters and sections, which the model
    cannot see from an article number (it dated Art. 73, Chapter IX, like the high-risk rules of Chapter III)."""
    m = re.match(r"AI Act Art\. (\d+)([a-z]*)(\(5\))?", chunk.get("ref") or "")
    if not m or int(m[1]) > 110:  # Art. 111 and 113 set the dates themselves
        return None
    n = int(m[1])
    if m[2]:  # inserted by the amending Regulation
        return "27 July 2026"
    if n == 6 and m[3]:
        return "2 August 2026"
    if n <= 5:
        return "2 February 2025" + ("; points (ba) and (bb), (1a) and (1b): 2 December 2026" if n == 5 else "")
    if n <= 27:
        return "2 December 2027 for Annex III systems, 2 August 2028 for Annex I systems"
    if n <= 39 or 51 <= n <= 56 or 64 <= n <= 70 or n in (78, 99, 100):
        return "2 August 2025"
    return "27 July 2026" if 102 <= n <= 110 else "2 August 2026"


def find_dates(text: str) -> list[dt.date]:
    """Calendar dates written in English or French ("2 August 2026", "August 2, 2026", "2 août 2026", ISO)."""
    out = []
    for m in _DATE.finditer(fold(text)):
        day, mon, year = ((m["d"], m["m"], m["y"]) if m["d"] else (m["d2"], m["m2"], m["y2"]) if m["d2"]
                          else (m["d3"], m["m3"], m["y3"]))
        month = int(mon) if mon.isdigit() else next(v for k, v in _MONTHS.items() if k.startswith(mon))
        try:
            out.append(dt.date(int(year), month, int(day)))
        except ValueError:
            continue
    return out


def schedule_sources(text: str, selected: list[str], chunks: dict[str, dict], lang: str) -> list[str] | None:
    """Match the specific Article 113 clauses, not just dates. None means a required clause is missing."""
    stated = set(find_dates(text))
    if not stated:
        return []
    applicable = {day for k in selected for day in find_dates(applies_from(chunks[k]) or "")
                  if day != D(2026, 7, 27) or re.match(r"AI Act Art\. (?:10[2-9]|110)\b", chunks[k]["ref"])}
    labels = []
    for m in MILESTONES:
        if m.article_ref != "AI Act Art. 113" or m.date not in stated & applicable:
            continue
        label = next((k for k, c in chunks.items() if c.get("article_ref") == m.article_ref
                      and normalize(m.quote[lang]) in normalize(c["text"])), None)
        if label is None:
            return None
        if label not in selected and label not in labels:
            labels.append(label)
    return labels


def topics_of(sentence: str) -> set[str]:
    """Known topics of a sentence. "schedule" (chapters, the Regulation as a whole) only when no other is named."""
    s = fold(sentence)
    found = {k for k, rx in _TOPIC_RE.items() if rx.search(s)}
    for specific, hidden in HIDES.items():
        if specific in found:
            found -= hidden
    return found - {SCHEDULE} or found


def allowed(topic: str) -> set[dt.date]:
    return {m.date for m in MILESTONES if topic in m.topics} | CUTOFFS.get(topic, set())


@dataclass
class DateIssue:
    sentence: str
    date: str            # ISO date the answer states
    topics: list[str]
    expected: list[str]  # the table's dates for those topics

    def to_dict(self) -> dict:
        return {"sentence": self.sentence, "date": self.date, "topics": self.topics, "expected": self.expected}


def check_answer(answer: str, cited: set[dt.date] | frozenset[dt.date] = frozenset()) -> list[DateIssue]:
    """Sentences that state a date for a known AI Act topic that the table does not give for it.
    cited: start dates of the provisions the answer quotes. A sentence that names no topic itself ("This applies from
    2 August 2026", in an answer on reporting incidents, Art. 73) may be about one of them."""
    issues: list[DateIssue] = []
    seen: set[str] = set()
    sentences = [s for s in (s.strip() for s in _SENTENCE.split(_QUOTED.sub(" ", answer))) if s]
    for i, sentence in enumerate(sentences):
        dates = find_dates(sentence)
        if _FROM_ENTRY.search(fold(sentence)):  # "applies from the entry into force": a date, not a topic
            dates.append(D(2024, 8, 1))
        topics = topics_of(_FROM_ENTRY.sub(" ", fold(sentence)))
        if topics == {SCHEDULE}:  # "This obligation applies from ... (Chapters I and II ...)": an aside, not the subject
            topics = topics_of(_PAREN.sub(" ", _FROM_ENTRY.sub(" ", fold(sentence))))
        seen |= topics - {SCHEDULE, "entry_into_force"}  # one event: the next sentences are about something else
        if not topics and sentence.endswith(":") and i + 1 < len(sentences):
            # A heading ("Already in force from 2 February 2025:") is about the items under it, not what came before.
            topics = topics_of(fold(sentences[i + 1]))
        inherited = not topics
        topics = topics or set(seen)  # "This applies from ..." is about what the answer named before
        if not topics or topics == {SCHEDULE}:  # nothing to check, or a restatement of Art. 113's own schedule
            continue
        ok = set().union(*(allowed(t) for t in topics), cited if inherited else ())
        if "entry_into_force" in topics and re.search(r"\bappl", fold(sentence)):
            ok |= allowed("general")  # "entered into force in 2024 and mostly applies from 2 August 2026"
        if _SUPERSEDED_TALK.search(fold(sentence)):
            ok |= set().union(*(superseded(t) for t in topics))
        issues += [DateIssue(sentence[:300], d.isoformat(), sorted(topics), sorted(x.isoformat() for x in ok))
                   for d in dates if d not in ok]
    return issues


def correction(issues: list[DateIssue], lang: str) -> tuple[str, list[Milestone]]:
    """A note giving the table's dates for the topics the answer got wrong, and the milestones it relies on."""
    topics = {t for i in issues for t in i.topics}
    used = [m for m in MILESTONES if topics & set(m.topics)]
    if lang == "fr":
        head = (f"Vérification des dates : une date ci-dessus ne correspond pas au règlement sur l'IA modifié par le "
                f"{AMENDED_BY['fr']}. Dates applicables :")
    else:
        head = f"Date check: a date above does not match the AI Act as amended by {AMENDED_BY['en']}. The dates are:"
    return "\n".join([head, *(f"- {m.what[lang]} ({m.provision})." for m in used)]), used
