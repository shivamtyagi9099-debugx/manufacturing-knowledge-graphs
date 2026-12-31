"""End-to-end checks against the real database. Run after `python -m castkg build`:

    pytest -m live
"""
import pytest

from castkg.config import load_settings

pytestmark = pytest.mark.live


@pytest.fixture(scope="module")
def graph():
    from castkg.db import Graph
    g = Graph(load_settings())
    try:
        g.driver.verify_connectivity()
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"Neo4j not reachable: {exc}")
    yield g
    g.close()


def test_counts_match_the_csv_files(graph):
    from castkg.csv_check import check
    counts = check().counts
    n = {r["label"]: r["count"] for r in graph.read("MATCH (n) RETURN labels(n)[0] AS label, count(*) AS count")}
    assert n["Defect"] == counts["knowledge/defects.csv"]
    assert n["Cause"] == counts["knowledge/causes.csv"]
    assert n["Inspection"] == counts["plant/inspections.csv"]
    rels = graph.read("MATCH (:Defect)-[r:CAUSED_BY]->(:Cause) RETURN count(r) AS n")[0]["n"]
    assert rels == counts["knowledge/defect_causes.csv"]


def test_data_quality_checks_pass(graph):
    from castkg.build import run_checks
    assert run_checks(graph, log=lambda *_: None) == 0


def test_kg_rag_finds_the_part_and_bin(graph):
    from castkg.retrieval import retrieve
    r = retrieve(graph, "kg", "DCM-02 is producing cold shuts. Are the spare parts in stock and in which bin?",
                 load_settings())
    ctx = r.context_text()
    assert "SP-101" in ctx and "WH1-B-03" in ctx and "SUSPECT_CAUSE" in ctx


def test_body_panel_line_repair_and_rework(graph):
    from castkg.repair_card import card_rows, rework_rows
    rows = card_rows(graph, ["PL-01"], ["DEF-SCRATCH"])
    assert {r["component"] for r in rows} == {"Stamping die"}                 # 1 of the 2 causes: the die is not OK
    assert {(r["part"], r["bin"]) for r in rows} == {("SP-135", "WH3-B-01")}
    rework = rework_rows(graph, ["DEF-SCRATCH"])
    assert {r["part"] for r in rework} == {"SP-128", "SP-129"}                 # Shivam's PanelCheck parts


def test_absence_is_scoped_to_the_process(graph):
    from castkg import cypher_lib
    q = cypher_lib.library("retrieval.cypher")["component_missing"]
    rows = graph.read(q, ids=["CMP-VACUUM"])
    assert [r["machine_id"] for r in rows] == ["DCM-03"]                       # not PL-01: a press line has no vacuum


def test_indexes_exist(graph):
    names = {r["name"] for r in graph.read("SHOW INDEXES YIELD name RETURN name")}
    assert {"entity_search", "chunk_text", "chunk_embedding", "inspection_date"} <= names
