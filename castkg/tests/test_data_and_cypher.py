"""Checks that need no database: the CSV data, the Cypher files and the query library."""
import re
from pathlib import Path

from castkg import cypher_lib
from castkg.config import KG_DIR, PROJECT_ROOT
from castkg.csv_check import check


def test_csv_files_are_consistent():
    report = check()
    assert report.errors == [], "\n".join(report.errors)


def test_every_load_csv_file_exists():
    for path in cypher_lib.build_scripts():
        for st in cypher_lib.load_file(path.name):
            if st.csv_path:
                assert (KG_DIR / st.csv_path).is_file(), f"{path.name}:{st.line} reads missing {st.csv_path}"


def test_load_csv_is_rewritten_for_python():
    st = cypher_lib.parse_statements(
        "LOAD CSV WITH HEADERS FROM 'file:///knowledge/defects.csv' AS row\nMERGE (d:Defect {id: row.id});")[0]
    assert st.csv_path == "knowledge/defects.csv"
    assert st.for_python().startswith("UNWIND $rows AS row")
    assert "MERGE (d:Defect {id: row.id})" in st.for_python()


def test_schema_statements_are_detected():
    sts = cypher_lib.load_file("01_constraints.cypher") + cypher_lib.load_file("04_indexes.cypher")
    assert sts and all(s.is_schema for s in sts)


def test_named_queries_used_by_python_exist():
    names = {}
    for lib in ("retrieval.cypher", "05_text_layer.cypher", "06_checks.cypher", "images.cypher"):
        names[lib] = set(cypher_lib.library(lib))
    used = set()
    for py in (PROJECT_ROOT / "castkg").glob("*.py"):
        text = py.read_text(encoding="utf-8")
        used |= set(re.findall(r'\bq\("([a-z_]+)"\)', text))
        used |= set(re.findall(r'_run\(graph, r, "([a-z_]+)"', text))
        used |= set(re.findall(r'_q\("([a-z_]+)"\)', text))
        used |= set(re.findall(r'\["([a-z_]+)"\]', text)) & set().union(*names.values())
    missing = used - set().union(*names.values())
    assert not missing, f"queries used in Python but not defined: {missing}"


def test_labels_cannot_be_injected():
    q = cypher_lib.library("retrieval.cypher")["entities_by_id"]
    assert "MATCH (n:Machine)" in cypher_lib.with_label(q, "Machine")
    try:
        cypher_lib.with_label(q, "Machine) DETACH DELETE (x")
    except ValueError:
        return
    raise AssertionError("an unknown label was accepted")


def test_documents_and_images_exist():
    assert len(list((KG_DIR / "documents" / "notes").glob("*.md"))) >= 10
    assert len(list((KG_DIR / "images" / "sop").glob("*.png"))) == 10
    assert Path(KG_DIR / "plant" / "uploads.csv").is_file()
