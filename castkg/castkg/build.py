"""Build the graph:  CSV check -> constraints -> nodes -> relationships -> indexes
-> text layer (chunks + mentions) -> embeddings -> data-quality checks."""
from __future__ import annotations

import csv
import re
import time

from . import cypher_lib
from .config import KG_DIR, Settings
from .csv_check import check as csv_check

BATCH = 500


def _rows(rel_path: str) -> list[dict[str, str]]:
    with (KG_DIR / rel_path).open(encoding="utf-8-sig", newline="") as f:
        return [{k.strip(): (v or "") for k, v in row.items() if k} for row in csv.DictReader(f)]


def run_script(graph, filename: str, settings: Settings, log=print) -> None:
    """Run one numbered .cypher build script statement by statement."""
    for st in cypher_lib.load_file(filename):
        text = st.text
        if filename.startswith("04_"):
            text = re.sub(r"`vector\.dimensions`:\s*\d+", f"`vector.dimensions`: {settings.embed_dim}", text)
        label = text.splitlines()[0][:90]
        t = time.perf_counter()
        if st.is_schema:
            graph.schema(text)
            log(f"  [schema] {label}")
            continue
        if st.csv_path:
            rows = _rows(st.csv_path)
            body = st.for_python()
            totals: dict[str, int] = {}
            for i in range(0, max(len(rows), 1), BATCH):
                batch = rows[i:i + BATCH]
                if not batch:
                    break
                for k, v in graph.write(body, rows=batch).items():
                    totals[k] = totals.get(k, 0) + v
            summary = ", ".join(f"{k}={v}" for k, v in totals.items()) or "no changes"
            log(f"  {st.csv_path:<38} {len(rows):>4} rows  {summary}  ({time.perf_counter() - t:.2f}s)")
        else:
            counters = graph.write(text)
            log(f"  {label}  {counters or ''}")


def run_checks(graph, log=print) -> int:
    lib = cypher_lib.library("06_checks.cypher")
    problems = 0
    for name, query in lib.items():
        if name.startswith("count_"):
            continue
        rows = graph.read(query)
        if name == "chunks_without_embedding":
            if rows:
                log(f"  WARN  {name}: {len(rows)} chunks (run: python -m castkg build --step embed)")
            continue
        if rows:
            problems += 1
            log(f"  FAIL  {name}: {len(rows)} rows, e.g. {rows[:3]}")
        else:
            log(f"  ok    {name}")
    return problems


def stats(graph) -> tuple[list[dict], list[dict]]:
    lib = cypher_lib.library("06_checks.cypher")
    return graph.read(lib["count_nodes"]), graph.read(lib["count_relationships"])


def build(graph, settings: Settings, reset: bool = False, embed: bool = True, client=None, log=print,
          step: str = "all") -> bool:
    from .text_layer import build_text_layer, embed_chunks

    if step in ("all", "load"):
        log("1. Checking CSV files ...")
        rep = csv_check()
        for w in rep.warnings:
            log(f"  WARN  {w}")
        if not rep.ok:
            for e in rep.errors:
                log(f"  ERROR {e}")
            log("Fix the CSV errors above, then run the build again.")
            return False
        log(f"  ok ({sum(rep.counts.values())} rows in {len(rep.counts)} files)")
        if reset:
            log("2. Resetting the database (00_reset.cypher) ...")
            run_script(graph, "00_reset.cypher", settings, log)
        log("3. Constraints (01_constraints.cypher) ...")
        run_script(graph, "01_constraints.cypher", settings, log)
        log("4. Nodes (02_nodes.cypher) ...")
        run_script(graph, "02_nodes.cypher", settings, log)
        log("5. Relationships (03_relationships.cypher) ...")
        run_script(graph, "03_relationships.cypher", settings, log)
        log("6. Indexes (04_indexes.cypher) ...")
        run_script(graph, "04_indexes.cypher", settings, log)
    if step in ("all", "load", "text"):
        log("7. Text layer: chunks and MENTIONS links ...")
        build_text_layer(graph, log)
    if step in ("all", "embed") and embed:
        log("8. Embeddings (Ollama) ...")
        if client is None:
            log("  skipped: no Ollama client")
        else:
            embed_chunks(graph, client, settings, log)
            graph.schema("CALL db.awaitIndexes(300)")
    log("9. Data-quality checks (06_checks.cypher) ...")
    problems = run_checks(graph, log)
    nodes, rels = stats(graph)
    log("   nodes: " + ", ".join(f"{r['label']}={r['count']}" for r in nodes))
    log("   relationships: " + ", ".join(f"{r['type']}={r['count']}" for r in rels))
    return problems == 0
