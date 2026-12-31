"""The repair card: the worker's view of an answer, straight from Neo4j, with no LLM involved.

For a question that names a machine and a defect ("DCM-02 is producing cold shuts ..."), one Cypher
query (`repair_card` in cypher/retrieval.cypher) returns what is wrong on the machine, the likely
cause, the fix and its SOP, and every spare part with its stock and bin. This module prints those
rows as a short card, and builds a one-line query that draws the same chain in Neo4j Browser.

When the defect also has a rework procedure for the damaged part (Defect -REPAIRED_BY-> Procedure),
a second query (`rework_card`) returns its steps and spare parts, printed as the rework card. For the
body panel line this is the PanelCheck answer: repair steps, parts and stock.
"""
from __future__ import annotations

import re
import textwrap

from . import cypher_lib
from .retrieval import STATUS_TEXT, stock_status

LABEL_WIDTH = 15
TEXT_WIDTH = 104


def card_rows(graph, machine_ids: list[str], defect_ids: list[str]) -> list[dict]:
    if not machine_ids or not defect_ids:
        return []
    return graph.read(cypher_lib.library("retrieval.cypher")["repair_card"],
                      machine_ids=machine_ids, defect_ids=defect_ids)


def rework_rows(graph, defect_ids: list[str]) -> list[dict]:
    if not defect_ids:
        return []
    return graph.read(cypher_lib.library("retrieval.cypher")["rework_card"], defect_ids=defect_ids)


def stock_text(on_hand, reorder_level, need) -> str:
    status = stock_status(on_hand, reorder_level, need)
    if status is None:
        return "NOT STOCKED"
    if status.startswith("NOT ENOUGH"):
        return status
    return f"{status} ({on_hand} on hand)"


def _stock_width(parts: list[dict]) -> int:
    """Width of the stock column, so that the 'bin' column lines up (at least 26 characters)."""
    return max([26] + [len(stock_text(p.get("on_hand"), p.get("reorder_level"), p.get("need"))) for p in parts])


def _field(prefix: str, label: str, value: str, hang: int = 0) -> list[str]:
    head = f"{prefix}{label:<{LABEL_WIDTH}}"
    return textwrap.wrap(value, TEXT_WIDTH, initial_indent=head,
                         subsequent_indent=" " * (len(head) + hang)) or [head]


def _unique(values) -> list:
    return list(dict.fromkeys(values))


def format_card(rows: list[dict], findings: dict | None = None) -> list[tuple[str, list[str]]]:
    """Returns [(title, lines)], one card per machine and defect.

    Each faulty component of the machine is one numbered block: what is wrong, the likely cause(s),
    and what to do; each fix lists the spare parts it needs with their stock and bin.
    findings: optional {(machine, defect_id): (count, first_seen, last_seen)} from the plant records."""
    cards: list[tuple[str, list[str]]] = []
    pad = " " * 5
    for key in _unique((r["machine"], r["defect_id"]) for r in rows):
        mrows = [r for r in rows if (r["machine"], r["defect_id"]) == key]
        machine, defect = key[0], mrows[0]["defect"]
        lines: list[str] = []
        seen = (findings or {}).get(key)
        if seen and seen[0]:
            lines += _field(pad, "Seen", f"{defect} found {seen[0]} times on {machine}, {seen[1]} to {seen[2]}")
        components = _unique((r["component"], r["status"], r.get("note")) for r in mrows)
        for n, (component, status, note) in enumerate(components, start=1):
            crows = [r for r in mrows if (r["component"], r["status"], r.get("note")) == (component, status, note)]
            what = f"{component} {STATUS_TEXT.get(status, 'is ' + str(status))}" + (f": {note}" if note else "")
            lines += _field(f"  {n}. ", "What is wrong", what)
            causes = _unique(r["cause"] for r in crows)
            lines += _field(pad, "Likely cause" + ("s" if len(causes) > 1 else ""), "; ".join(causes))
            fixes = _unique((r["fix"], r.get("sop")) for r in crows)
            letters = {fix: (f"{'abcdefgh'[i]}) " if len(fixes) > 1 else "") for i, (fix, _) in enumerate(fixes)}
            parts_of = {fix: list({r["part"]: r for r in crows if r["fix"] == fix and r.get("part")}.values())
                        for fix, _ in fixes}
            for f, (fix, sop) in enumerate(fixes):
                text = letters[fix] + fix + (f". Follow {sop}." if sop else "")
                if len(fixes) > 1 and not parts_of[fix]:
                    text += " (no spare parts needed)"
                lines += _field(pad, "What to do" if f == 0 else "", text, hang=len(letters[fix]))
            all_parts = [p for fix, _ in fixes for p in parts_of[fix]]
            if not all_parts:
                lines += _field(pad, "Spare parts", "none needed")
            width = max((len(p["part_name"] or "") for p in all_parts), default=0)
            swidth = _stock_width(all_parts)
            first = True
            for fix, _ in fixes:
                for i, p in enumerate(parts_of[fix]):
                    stock = stock_text(p.get("on_hand"), p.get("reorder_level"), p.get("need"))
                    letter = letters[fix] if i == 0 else " " * len(letters[fix])
                    label = "Spare parts" if first else ""
                    first = False
                    lines.append(f"{pad}{label:<{LABEL_WIDTH}}{letter}{p['part']}  {p['part_name'] or '':<{width}}  "
                                 f"need {p.get('need') or 1}  {stock:<{swidth}}  bin {p.get('bin') or '-'}")
                    notes = [p["when_needed"]] if p.get("when_needed") else []
                    if not stock.startswith("IN STOCK") and p.get("lead_time_days"):
                        notes.append(f"ORDER NOW: {p['lead_time_days']} days to arrive")
                    if notes:
                        lines.append(f"{pad}{' ' * (LABEL_WIDTH + len(letters[fix]) + len(p['part']) + 2)}"
                                     f"{'. '.join(notes)}.")
        cards.append((f"{machine} / {defect}", lines))
    return cards


def format_rework(rows: list[dict]) -> list[tuple[str, list[str]]]:
    """Returns [(title, lines)], one rework card per defect: the rework procedure, its steps,
    and its spare parts with stock and bin (the same layout as the repair card)."""
    cards: list[tuple[str, list[str]]] = []
    pad = " " * 5
    for defect_id in _unique(r["defect_id"] for r in rows):
        drows = [r for r in rows if r["defect_id"] == defect_id]
        lines: list[str] = []
        for proc_id in _unique(r["procedure_id"] for r in drows):
            prows = [r for r in drows if r["procedure_id"] == proc_id]
            first = prows[0]
            sops = _unique(r["sop"] for r in prows if r.get("sop"))
            lines += _field(pad, "Rework", first["fix"] + (f". Follow {sops[0]}." if sops else ""))
            steps = [s.strip() for s in re.split(r"\s(?=\d\)\s)", first.get("steps") or "") if s.strip()]
            for i, step in enumerate(steps):
                lines += _field(pad, "Steps" if i == 0 else "", step, hang=3)
            parts = list({r["part"]: r for r in prows if r.get("part")}.values())
            if not parts:
                lines += _field(pad, "Spare parts", "none needed")
            width = max((len(p["part_name"] or "") for p in parts), default=0)
            swidth = _stock_width(parts)
            for i, p in enumerate(parts):
                stock = stock_text(p.get("on_hand"), p.get("reorder_level"), p.get("need"))
                label = "Spare parts" if i == 0 else ""
                lines.append(f"{pad}{label:<{LABEL_WIDTH}}{p['part']}  {p['part_name'] or '':<{width}}  "
                             f"need {p.get('need') or 1}  {stock:<{swidth}}  bin {p.get('bin') or '-'}")
                notes = [p["when_needed"]] if p.get("when_needed") else []
                if not stock.startswith("IN STOCK") and p.get("lead_time_days"):
                    notes.append(f"ORDER NOW: {p['lead_time_days']} days to arrive")
                if notes:
                    lines.append(f"{pad}{' ' * (LABEL_WIDTH + len(p['part']) + 2)}{'. '.join(notes)}.")
        cards.append((drows[0]["defect"], lines))
    return cards


def chain_cypher(machine_ids: list[str], defect_ids: list[str]) -> str:
    """One line to paste into Neo4j Browser: draws exactly the chain behind the repair card
    (and the rework of the damaged part, when the defect has one)."""
    def quoted(ids):
        return ", ".join("'" + i.replace("'", "\\'") + "'" for i in ids)
    return (f"MATCH p1 = (d:Defect)-[:CAUSED_BY]->(c:Cause)-[:ORIGINATES_IN]->(k:Component)<-[e:EQUIPPED_WITH]-(m:Machine) "
            f"WHERE d.id IN [{quoted(defect_ids)}] AND m.id IN [{quoted(machine_ids)}] AND e.status <> 'ok' "
            f"MATCH p2 = (c)-[:CORRECTED_BY]->(pr:Procedure)-[:ACTS_ON]->(k) "
            f"OPTIONAL MATCH p3 = (pr)-[:REQUIRES]->(:Part)-[:STOCKED_IN]->(:Bin) "
            f"OPTIONAL MATCH p4 = (:Document)-[:DESCRIBES]->(pr) "
            f"OPTIONAL MATCH p5 = (d)-[:REPAIRED_BY]->(rw:Procedure) "
            f"OPTIONAL MATCH p6 = (rw)-[:REQUIRES]->(:Part)-[:STOCKED_IN]->(:Bin) "
            f"OPTIONAL MATCH p7 = (:Document)-[:DESCRIBES]->(rw) RETURN p1, p2, p3, p4, p5, p6, p7")
