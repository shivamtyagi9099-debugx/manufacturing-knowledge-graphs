"""Dictionary ("gazetteer") matching of entity names and aliases in free text.

Used twice:
  * text layer: which entities does a chunk MENTION?
  * entity linking: which entities does a question talk about?
It is deterministic and explainable: an entity matches when one of its names or
aliases appears as whole words (plural forms allowed). Longer matches win, so
"gas porosity" is not also counted as the shorter alias "porosity".
"""
from __future__ import annotations

import re
from dataclasses import dataclass

_NON_ALNUM = re.compile(r"[^a-z0-9]+")


def normalize(text: str) -> str:
    """Lower-case, turn every non-alphanumeric run into one space."""
    return " " + _NON_ALNUM.sub(" ", text.lower()).strip() + " "


def variants(form: str) -> set[str]:
    """Singular/plural variants of a normalised surface form."""
    f = normalize(form).strip()
    if not f:
        return set()
    out = {f}
    if f.endswith("ies") and len(f) > 4:
        out.add(f[:-3] + "y")
    elif f.endswith("es") and len(f) > 4:
        out.add(f[:-2])
        out.add(f[:-1])
    elif f.endswith("s") and len(f) > 3:
        out.add(f[:-1])
    else:
        out.add(f + "s")
        if f.endswith(("sh", "ch", "x", "ss")):
            out.add(f + "es")
        if f.endswith("y") and len(f) > 3:
            out.add(f[:-1] + "ies")
    return out


@dataclass(frozen=True)
class Entity:
    id: str
    label: str
    name: str
    aliases: tuple[str, ...] = ()


@dataclass(frozen=True)
class Match:
    entity: Entity
    form: str
    start: int
    end: int


# ids that people write literally in text (machine numbers, part numbers ...)
LITERAL_ID_LABELS = {"Machine", "Part", "Die", "Bin"}


class Matcher:
    def __init__(self, entities: list[Entity], min_len: int = 3):
        self.entities = entities
        self._forms: list[tuple[str, Entity]] = []
        seen: set[tuple[str, str]] = set()
        for e in entities:
            forms = {e.name, *e.aliases}
            if e.label in LITERAL_ID_LABELS:
                forms.add(e.id)
            for form in forms:
                for v in variants(form):
                    if len(v.replace(" ", "")) >= min_len and (v, e.id) not in seen:
                        seen.add((v, e.id))
                        self._forms.append((v, e))
        # longest first, so longer phrases claim their words first
        self._forms.sort(key=lambda fe: (-len(fe[0]), fe[0], fe[1].id))
        self._patterns = {f: re.compile(r"(?<= )" + re.escape(f) + r"(?= )") for f, _ in self._forms}

    def find(self, text: str) -> list[Match]:
        norm = normalize(text)
        covered = [False] * len(norm)
        matches: list[Match] = []
        for form, entity in self._forms:
            for m in self._patterns[form].finditer(norm):
                s, e = m.start(), m.end()
                if any(covered[s:e]):
                    # same span already claimed by a longer form - allow other entities with
                    # exactly the same form (an ambiguous alias such as "porosity")
                    if not any(x.start == s and x.end == e and x.form == form for x in matches):
                        continue
                for i in range(s, e):
                    covered[i] = True
                matches.append(Match(entity, form, s, e))
        return matches

    def counts(self, text: str) -> dict[str, tuple[Entity, int]]:
        result: dict[str, tuple[Entity, int]] = {}
        for m in self.find(text):
            ent, n = result.get(m.entity.id, (m.entity, 0))
            result[m.entity.id] = (ent, n + 1)
        return result
