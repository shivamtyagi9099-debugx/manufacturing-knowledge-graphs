"""Text matching, chunking, question analysis and evaluation metrics (no database needed)."""
from castkg.answer import evidence_cypher, parse_citations
from castkg.evaluate import matches, recall
from castkg.linking import analyse_question, lucene_query, parse_period
from castkg.text_layer import split_markdown
from castkg.text_match import Entity, Matcher

ENTITIES = [
    Entity("DEF-GAS-POROSITY", "Defect", "Gas porosity", ("porosity", "blowholes")),
    Entity("DEF-SHRINK-POROSITY", "Defect", "Shrinkage porosity", ("porosity",)),
    Entity("DEF-COLD-SHUT", "Defect", "Cold shut", ("cold lap",)),
    Entity("CAU-LOW-DIE-TEMP", "Cause", "Low die temperature", ("cold die",)),
    Entity("PAR-DIE-TEMP", "ProcessParameter", "Die temperature", ()),
    Entity("DCM-02", "Machine", "Die casting machine DCM-02", ()),
]


def test_longest_match_wins_and_plurals_work():
    m = Matcher(ENTITIES)
    found = {x.entity.id for x in m.find("Cold shuts appear when the low die temperature is not fixed")}
    assert found == {"DEF-COLD-SHUT", "CAU-LOW-DIE-TEMP"}      # not also PAR-DIE-TEMP


def test_ambiguous_alias_links_both_entities():
    m = Matcher(ENTITIES)
    ids = {x.entity.id for x in m.find("We found porosity in the bulkhead")}
    assert ids == {"DEF-GAS-POROSITY", "DEF-SHRINK-POROSITY"}
    ids = {x.entity.id for x in m.find("Gas porosity again")}
    assert ids == {"DEF-GAS-POROSITY"}


def test_machine_ids_are_matched_literally():
    m = Matcher(ENTITIES)
    assert {x.entity.id for x in m.find("DCM-02 had cold laps")} == {"DCM-02", "DEF-COLD-SHUT"}


def test_chunking_keeps_title_and_section():
    text = "# T\n\n*provenance*\n\n## Why it happens\nPara one.\n\nPara two.\n\n## Fix\n1. step one\n2. step two\n"
    chunks = split_markdown("DOC-X", "Note X", text)
    assert [c.id for c in chunks] == ["DOC-X#01", "DOC-X#02"]
    assert chunks[0].text.startswith("Note X - Why it happens:")
    assert "provenance" not in chunks[0].text


def test_period_parsing():
    assert parse_period("findings in October 2026")[:2] == ("2026-10-01", "2026-10-31")
    assert parse_period("between 2026-09-05 and 2026-09-01")[:2] == ("2026-09-01", "2026-09-05")
    assert parse_period("since 2026-10-05")[:2] == ("2026-10-05", None)
    assert parse_period("what may cause this")[:2] == (None, None)
    assert parse_period("last week")[1] == "2026-10-15"


def test_lucene_query_is_fuzzy_for_long_words_only():
    assert lucene_query(["porosty", "the", "dcm", "lube"]) == "porosty~ dcm lube"


class FakeGraph:
    """Answers the three queries entity linking sends, from ENTITIES."""

    def read(self, query, **params):
        if "fulltext" in query:
            return [{"id": e.id, "label": e.label, "name": e.name, "aliases": list(e.aliases), "score": 1.0}
                    for e in ENTITIES if e.label == "Defect"]
        if "WHERE n.id IN $ids" in query:
            return [{"id": e.id, "label": e.label, "name": e.name} for e in ENTITIES if e.id in params["ids"]]
        return [{"id": e.id, "label": e.label, "name": e.name, "aliases": list(e.aliases)} for e in ENTITIES]


def test_question_analysis():
    a = analyse_question(FakeGraph(), "Which machine had the most cold shuts in October 2026? DCM 2?")
    assert {e.id for e in a.entities} == {"DEF-COLD-SHUT", "DCM-02"}
    assert a.wants_stats and a.period == "October 2026"
    b = analyse_question(FakeGraph(), "Is there porosty on the castings?")
    assert {e.id for e in b.entities} == {"DEF-GAS-POROSITY", "DEF-SHRINK-POROSITY"}
    assert all(e.how == "fulltext" for e in b.entities)


def test_metrics_and_citations():
    assert matches("qty_on_hand: 0|out of stock", "SP-101 is out of stock")
    assert not matches("ten", "it happens often")              # whole words only
    assert recall(["a", "b"], "only a here") == 0.5
    assert parse_citations("Low die temperature [F1][F3]. See [C2, F7].", 10, 5) == ([1, 3, 7], [2])
    q = evidence_cypher(["DCM-02", "PLANT", "SP-101"])
    assert "'DCM-02', 'SP-101'" in q and "PLANT" not in q
    assert q.startswith("WITH [") and "\n" not in q          # one line: easy to copy from a terminal


def test_repair_card_layout():
    from castkg.repair_card import chain_cypher, format_card
    base = {"machine": "DCM-02", "defect_id": "DEF-COLD-SHUT", "defect": "Cold shut",
            "component": "Thermal control unit (hot oil)", "status": "degraded", "note": "heater element fault",
            "cause": "Low die temperature", "fix": "Raise overall die temperature", "sop": "SOP-02 TCU check",
            "need": 1, "reorder_level": 2, "bin": "WH1-B-03", "lead_time_days": 21, "when_needed": None}
    rows = [dict(base, part="SP-101", part_name="TCU heater element 9 kW", on_hand=0),
            dict(base, part="SP-102", part_name="TCU circulation pump seal kit", on_hand=3)]
    (title, lines), = format_card(rows, {("DCM-02", "DEF-COLD-SHUT"): (9, "2026-10-05", "2026-10-15")})
    text = "\n".join(lines)
    assert title == "DCM-02 / Cold shut"
    assert "Cold shut found 9 times on DCM-02" in text
    assert "is degraded: heater element fault" in text and "Follow SOP-02 TCU check." in text
    assert "OUT OF STOCK (0 on hand)" in text and "ORDER NOW: 21 days to arrive." in text
    assert "IN STOCK (3 on hand)" in text and text.count("bin WH1-B-03") == 2
    q = chain_cypher(["DCM-02"], ["DEF-COLD-SHUT"])
    assert "\n" not in q and "m.id IN ['DCM-02']" in q and q.endswith("RETURN p1, p2, p3, p4, p5, p6, p7")
    assert "(d)-[:REPAIRED_BY]->(rw:Procedure)" in q          # the rework of the part, when there is one


def test_rework_card_layout():
    from castkg.repair_card import format_rework
    base = {"defect_id": "DEF-RUST", "defect": "Rust", "procedure_id": "PRC-REWORK-RUST", "fix": "Rework a rusted panel",
            "steps": "1) Clean the area and inspect both sides. 2) Remove the coating and the rust down to sound metal. "
                     "3) Restore the primer and paint.",
            "sop": "SOP-13 Panel rework", "need": 1, "bin": "WH3-A-02", "when_needed": None}
    rows = [dict(base, part="SP-132", part_name="Corrosion-removal abrasive kit", on_hand=11, reorder_level=5, lead_time_days=7),
            dict(base, part="SP-133", part_name="Corrosion-protection coating kit", on_hand=0, reorder_level=3, lead_time_days=10),
            dict(base, part="SP-134", part_name="Replacement outer panel", on_hand=2, reorder_level=3, lead_time_days=21,
                 when_needed="if the metal is perforated or weakened")]
    (title, lines), = format_rework(rows)
    text = "\n".join(lines)
    assert title == "Rust"
    assert "Rework a rusted panel. Follow SOP-13 Panel rework." in text
    assert sum(1 for line in lines if line.strip()[:2] in ("1)", "2)", "3)") or "Steps" in line) == 3   # one line per step
    assert "IN STOCK (11 on hand)" in text and "OUT OF STOCK (0 on hand)" in text
    assert "ORDER NOW: 10 days to arrive." in text
    assert "IN STOCK but below reorder level (2 on hand)" in text
    assert "if the metal is perforated or weakened." in text
    bins = [line.index("bin WH3-A-02") for line in lines if "bin WH3-A-02" in line]
    assert len(bins) == 3 and len(set(bins)) == 1                     # the bin column lines up


def test_press_line_machine_id_is_linked():
    extra = [Entity("PL-01", "Machine", "Body panel line PL-01", ()),
             Entity("DEF-SCRATCH", "Defect", "Scratch", ("scratches", "scratched"))]

    class PressGraph(FakeGraph):
        def read(self, query, **params):
            ents = ENTITIES + extra
            if "fulltext" in query:
                return []
            if "WHERE n.id IN $ids" in query:
                return [{"id": e.id, "label": e.label, "name": e.name} for e in ents if e.id in params["ids"]]
            return [{"id": e.id, "label": e.label, "name": e.name, "aliases": list(e.aliases)} for e in ents]

    a = analyse_question(PressGraph(), "PL-01 is producing scratched panels. Which bin?")
    assert {e.id: e.how for e in a.entities} == {"PL-01": "id", "DEF-SCRATCH": "name"}


def test_answer_stock_claims_are_checked_against_the_database():
    from castkg.answer import check_stock_claims
    rows = [{"id": "SP-101", "name": "TCU heater element 9 kW", "qty_on_hand": 0, "reorder_level": 2, "bins": ["WH1-B-03"]},
            {"id": "SP-102", "name": "TCU circulation pump seal kit", "qty_on_hand": 3, "reorder_level": 2, "bins": ["WH1-B-03"]}]
    # a real mistake made by llama3.2:3b: two parts lumped together as out of stock
    bad = ("The needed spare parts are the TCU heater element 9 kW (SP-101) and the TCU circulation pump "
           "seal kit (SP-102), which are currently OUT OF STOCK (qty_on_hand: 0).")
    for text in (bad, bad.replace(" seal kit (SP-102)", " seal kit\n(SP-102)")):   # also when hard-wrapped
        res = {c.part_id: c for c in check_stock_claims(text, rows)}
        assert res["SP-101"].ok and not res["SP-102"].ok
        assert res["SP-102"].truth == "IN STOCK, 3 on hand, bin WH1-B-03"
    good = "- SP-101: OUT OF STOCK, bin WH1-B-03 [F2]\n- SP-102: IN STOCK (3 on hand), bin WH1-B-03 [F3]"
    assert [c.ok for c in check_stock_claims(good, rows)] == [True, True]
    assert not check_stock_claims("SP-101 is available in bin WH1-B-03.", rows)[0].ok      # 0 on hand
    assert not check_stock_claims("Take SP-102 from bin WH1-A-02.", rows)[0].ok           # wrong bin
    mixed = check_stock_claims("SP-101 is out of stock but SP-102 is in stock.", rows)
    assert [c.ok for c in mixed] == [True, True]                                          # no false alarm
    assert check_stock_claims("Replace the heater element.", rows) == []                  # no claim, no check


def test_stock_status_is_spelled_out():
    from castkg.retrieval import stock_status
    assert stock_status(0, 2) == "OUT OF STOCK"
    assert stock_status(1, 3) == "IN STOCK but below reorder level"
    assert stock_status(1, 3, qty_needed=2) == "NOT ENOUGH (need 2, have 1)"
    assert stock_status(15, 10) == "IN STOCK"
    assert stock_status(None, 2) is None
