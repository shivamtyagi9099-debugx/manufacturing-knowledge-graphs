"""Question analysis for KG-RAG: which graph entities and which time period does a
question talk about?

Three steps, all deterministic:
  1. literal ids in the question (DCM-02, PL-01, SP-101, IMG-..., SOP-02)  -> exact index lookups
  2. dictionary match of names/aliases (text_match.Matcher)        -> "cold shuts", "TCU"
  3. Neo4j full-text index (Lucene, fuzzy)                         -> typos such as "porosty"
"""
from __future__ import annotations

import calendar
import difflib
import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from weakref import WeakKeyDictionary

from . import cypher_lib
from .text_match import Entity, Matcher, normalize

# The simulated plant data ends on this day; "last week" etc. are relative to it.
REFERENCE_DATE = date(2026, 10, 15)
DATA_YEAR = 2026

ID_PATTERNS: list[tuple[str, re.Pattern, callable]] = [
    ("Machine", re.compile(r"\bDCM[\s-]?(\d{1,2})\b", re.I), lambda m: f"DCM-{int(m.group(1)):02d}"),
    ("Machine", re.compile(r"\bPL-(\d{1,2})\b", re.I), lambda m: f"PL-{int(m.group(1)):02d}"),
    ("Part", re.compile(r"\bSP[\s-]?(\d{3})\b", re.I), lambda m: f"SP-{m.group(1)}"),
    ("Die", re.compile(r"\b(DIE-EB\d{2}-\d{2})\b", re.I), lambda m: m.group(1).upper()),
    ("Bin", re.compile(r"\b(WH\d-[A-Z]-\d{2})\b", re.I), lambda m: m.group(1).upper()),
    ("Image", re.compile(r"\b(IMG-[A-Z0-9]+(?:-[A-Z0-9]+)+)\b", re.I), lambda m: m.group(1).upper()),
    ("Image", re.compile(r"\bSOP[\s-]?(\d{2})\b", re.I), lambda m: f"IMG-SOP-{m.group(1)}"),
    ("Inspection", re.compile(r"\b(INS-[VXU]-\d{6}-\d{2}[AB])\b", re.I), lambda m: m.group(1).upper()),
    ("Defect", re.compile(r"\b(DEF-[A-Z0-9-]+)\b"), lambda m: m.group(1)),
    ("Cause", re.compile(r"\b(CAU-[A-Z0-9-]+)\b"), lambda m: m.group(1)),
    ("Procedure", re.compile(r"\b(PRC-[A-Z0-9-]+)\b"), lambda m: m.group(1)),
    ("ProcessParameter", re.compile(r"\b(PAR-[A-Z0-9-]+)\b"), lambda m: m.group(1)),
    ("Component", re.compile(r"\b(CMP-[A-Z0-9-]+)\b"), lambda m: m.group(1)),
]

STOPWORDS = set("""a an the and or of in on at to for from by with without is are was were be been being do does did
what which who whom whose why how when where whats this that these those it its we our us you your i me my they them
their there here can could should would will shall may might must have has had not no yes any all some more most much
many very also than then so if into out up down over under about after before between during per each every other
same such only own just tell show give list explain need needs needed please find get got make made use used using
happen happens happening problem problems issue issues happen""".split())

STATS_RE = re.compile(r"\b(how many|most|least|count|number of|frequen\w*|top|trend|per machine|each machine|"
                      r"compare|total|statistics|stats|rate|worst|overall|across the plant|plant[- ]wide)\b", re.I)

INTENT_WORDS = {
    "cause": r"\b(why|cause[sd]?|reason|root cause|because|origin)\b",
    "fix": r"\b(fix|correct|prevent|avoid|reduce|remed\w*|repair|solve|do|action|procedure|sop|steps?|technician)\b",
    "detect": r"\b(detect\w*|inspect\w*|find|found|test\w*|x-?ray|ct|ultrasonic|penetrant|leak)\b",
    "stock": r"\b(stock|spare|parts?|bin|warehouse|inventory|reorder|available|availability)\b",
    "parameter": r"\b(parameter|setting|temperature|pressure|speed|time|setpoint)\b",
    "image": r"\b(image|photo|picture|bbox|bounding box|where on)\b",
}

MONTHS = {name.lower(): i for i, name in enumerate(calendar.month_name) if name}
MONTHS.update({name.lower(): i for i, name in enumerate(calendar.month_abbr) if name})


@dataclass
class LinkedEntity:
    id: str
    label: str
    name: str
    how: str          # 'id', 'name' or 'fulltext'
    score: float = 1.0
    text: str = ""    # the words in the question that matched


@dataclass
class QuestionAnalysis:
    question: str
    entities: list[LinkedEntity] = field(default_factory=list)
    date_from: str | None = None
    date_to: str | None = None
    period: str = "all data"
    wants_stats: bool = False
    intents: set[str] = field(default_factory=set)

    def ids(self, label: str | None = None) -> list[str]:
        return [e.id for e in self.entities if label is None or e.label == label]

    def labels(self) -> set[str]:
        return {e.label for e in self.entities}


# ----------------------------------------------------------------------------- dates
def _month_range(year: int, month: int) -> tuple[date, date]:
    return date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1])


def parse_period(question: str) -> tuple[str | None, str | None, str]:
    q = question.lower()
    iso = re.findall(r"\b(20\d\d-\d\d-\d\d)\b", q)
    if len(iso) >= 2:
        a, b = sorted(iso)[:2]
        return a, b, f"{a} to {b}"
    if len(iso) == 1:
        d = iso[0]
        if re.search(r"\b(since|after|from)\b", q):
            return d, None, f"since {d}"
        if re.search(r"\b(before|until|till|up to)\b", q):
            return None, d, f"until {d}"
        return d, d, d
    if re.search(r"\blast (7 days|week)\b|\bpast week\b", q):
        a = REFERENCE_DATE - timedelta(days=6)
        return a.isoformat(), REFERENCE_DATE.isoformat(), f"last week ({a} to {REFERENCE_DATE})"
    if re.search(r"\bthis week\b", q):
        a = REFERENCE_DATE - timedelta(days=REFERENCE_DATE.weekday())
        return a.isoformat(), REFERENCE_DATE.isoformat(), f"this week ({a} to {REFERENCE_DATE})"
    if re.search(r"\bthis month\b", q):
        a, b = _month_range(REFERENCE_DATE.year, REFERENCE_DATE.month)
        return a.isoformat(), b.isoformat(), f"{calendar.month_name[a.month]} {a.year}"
    if re.search(r"\blast month\b", q):
        m = REFERENCE_DATE.month - 1 or 12
        y = REFERENCE_DATE.year if REFERENCE_DATE.month > 1 else REFERENCE_DATE.year - 1
        a, b = _month_range(y, m)
        return a.isoformat(), b.isoformat(), f"{calendar.month_name[m]} {y}"
    found = []
    for m in re.finditer(r"\b(" + "|".join(sorted(MONTHS, key=len, reverse=True)) + r")\b\.?(?:\s+(20\d\d))?", q):
        word = m.group(1)
        if word == "may" and not m.group(2):
            continue                       # "may" is usually the verb
        found.append((int(m.group(2) or DATA_YEAR), MONTHS[word]))
    if found:
        found.sort()
        a, _ = _month_range(*found[0])
        _, b = _month_range(*found[-1])
        label = " to ".join(sorted({f"{calendar.month_name[mm]} {yy}" for yy, mm in found},
                                   key=lambda s: (s[-4:], list(calendar.month_name).index(s.split()[0]))))
        return a.isoformat(), b.isoformat(), label
    return None, None, "all data"


# ----------------------------------------------------------------------------- linking
_ENTITY_CACHE: WeakKeyDictionary[object, tuple[list[Entity], Matcher]] = WeakKeyDictionary()


def _dictionary(graph) -> tuple[list[Entity], Matcher]:
    # Object IDs can be reused after a connection is collected. Weak object
    # keys keep each dictionary tied to its own live graph connection.
    if graph not in _ENTITY_CACHE:
        rows = graph.read(cypher_lib.library("05_text_layer.cypher")["entity_dictionary"])
        ents = [Entity(r["id"], r["label"], r["name"] or r["id"], tuple(r["aliases"] or ())) for r in rows]
        _ENTITY_CACHE[graph] = (ents, Matcher(ents))
    return _ENTITY_CACHE[graph]


def lucene_query(words: list[str]) -> str:
    """Build a Lucene query: fuzzy (~) for longer words, plain for short ones."""
    terms = []
    for w in words:
        w = re.sub(r"[^a-z0-9]", "", w.lower())
        if len(w) < 3 or w in STOPWORDS:
            continue
        terms.append(f"{w}~" if len(w) >= 5 else w)
    return " ".join(dict.fromkeys(terms))


def _fuzzy_covers(form: str, words: list[str], cutoff: float = 0.8) -> bool:
    tokens = normalize(form).split()
    return bool(tokens) and all(difflib.get_close_matches(t, words, n=1, cutoff=cutoff) for t in tokens)


def analyse_question(graph, question: str) -> QuestionAnalysis:
    qa = QuestionAnalysis(question=question)
    qa.date_from, qa.date_to, qa.period = parse_period(question)
    qa.wants_stats = bool(STATS_RE.search(question))
    qa.intents = {k for k, pat in INTENT_WORDS.items() if re.search(pat, question, re.I)}
    found: dict[str, LinkedEntity] = {}

    # 1) literal ids -> index seek per label
    wanted: dict[str, dict[str, str]] = {}
    text_wo_ids = question
    for label, pattern, fmt in ID_PATTERNS:
        for m in pattern.finditer(question):
            wanted.setdefault(label, {})[fmt(m)] = m.group(0)
            text_wo_ids = text_wo_ids.replace(m.group(0), " ")
    lib = cypher_lib.library("retrieval.cypher")
    for label, ids in wanted.items():
        for r in graph.read(cypher_lib.with_label(lib["entities_by_id"], label), ids=sorted(ids)):
            found[r["id"]] = LinkedEntity(r["id"], r["label"], r["name"], "id", 1.0, ids[r["id"]])

    # 2) dictionary match of names and aliases
    _, matcher = _dictionary(graph)
    matches = matcher.find(text_wo_ids)
    covered_words = set()
    for m in matches:
        e = m.entity
        covered_words.update(m.form.split())
        if e.id not in found:
            found[e.id] = LinkedEntity(e.id, e.label, e.name, "name", 1.0, m.form)

    # 3) full-text index (fuzzy) for words that did not match exactly
    words = [w for w in normalize(text_wo_ids).split() if w not in covered_words and w not in STOPWORDS]
    query = lucene_query(words)
    if query:
        rows = graph.read(lib["entity_fulltext"], search=query, limit=15)
        for r in rows:
            if r["id"] in found:
                continue
            forms = [r["name"] or "", *(r["aliases"] or [])]
            if any(_fuzzy_covers(f, words) for f in forms if len(normalize(f).split()) <= 3):
                found[r["id"]] = LinkedEntity(r["id"], r["label"], r["name"], "fulltext", round(r["score"], 2))

    qa.entities = list(found.values())
    return qa
