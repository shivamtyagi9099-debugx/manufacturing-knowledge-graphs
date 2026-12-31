"""Relational vs graph: the same questions in SQL (SQLite, built into Python) and in Cypher.

python -m castkg sql-demo
  * creates the normalised relational schema in sql/relational_schema.sql (one table per
    node type, a foreign key or a join table per relationship type) and loads the same CSV files
  * shows that PRIMARY KEY, FOREIGN KEY and CHECK constraints reject bad rows
  * runs each question in SQL and shows the query plan
  * runs the equivalent Cypher in Neo4j (if it is running) and checks that both
    databases return the same rows
"""
from __future__ import annotations

import csv
import re
import sqlite3
import time

from .config import KG_DIR, PROJECT_ROOT

SCHEMA_FILE = PROJECT_ROOT / "sql" / "relational_schema.sql"

# Loaded in this order so that every FOREIGN KEY points at rows that already exist.
TABLES = {
    "defects": "knowledge/defects.csv",
    "causes": "knowledge/causes.csv",
    "procedures": "knowledge/procedures.csv",
    "components": "knowledge/components.csv",
    "parts": "knowledge/parts.csv",
    "bins": "plant/bins.csv",
    "machines": "plant/machines.csv",
    "dies": "plant/dies.csv",
    "inspection_methods": "knowledge/inspection_methods.csv",
    "castings": "plant/castings.csv",
    "inspections": "plant/inspections.csv",
    "findings": "plant/findings.csv",
    "defect_causes": "knowledge/defect_causes.csv",
    "cause_procedures": "knowledge/cause_procedures.csv",
    "procedure_parts": "knowledge/procedure_parts.csv",
    "stock": "plant/stock.csv",
}

DEMOS = [
    {
        "title": "Diagnostic path: cold shut -> causes -> procedures -> parts -> stock and bin (4 hops)",
        "sql": """
SELECT d.name AS defect, c.name AS cause, p.name AS procedure, pt.id AS part_id,
       s.qty_on_hand, s.bin_id AS bin
FROM defects d
JOIN defect_causes dc     ON dc.defect_id = d.id
JOIN causes c             ON c.id = dc.cause_id
JOIN cause_procedures cp  ON cp.cause_id = c.id
JOIN procedures p         ON p.id = cp.procedure_id
JOIN procedure_parts pp   ON pp.procedure_id = p.id
JOIN parts pt             ON pt.id = pp.part_id
JOIN stock s              ON s.part_id = pt.id
WHERE d.id = 'DEF-COLD-SHUT'
ORDER BY cause, procedure, part_id""",
        "cypher": """
MATCH (d:Defect {id: 'DEF-COLD-SHUT'})-[:CAUSED_BY]->(c:Cause)-[:CORRECTED_BY]->(p:Procedure)
      -[:REQUIRES]->(pt:Part)-[s:STOCKED_IN]->(b:Bin)
RETURN d.name AS defect, c.name AS cause, p.name AS procedure, pt.id AS part_id,
       s.qty_on_hand AS qty_on_hand, b.id AS bin
ORDER BY cause, procedure, part_id""",
    },
    {
        "title": "Aggregation: gas porosity findings per machine in October 2026",
        "sql": """
SELECT m.id AS machine, COUNT(*) AS findings
FROM findings f
JOIN inspections i ON i.id = f.inspection_id
JOIN castings c    ON c.id = i.casting_id
JOIN machines m    ON m.id = c.machine_id
WHERE f.defect_id = 'DEF-GAS-POROSITY' AND i.date BETWEEN '2026-10-01' AND '2026-10-31'
GROUP BY m.id
ORDER BY findings DESC, machine""",
        "cypher": """
MATCH (m:Machine)<-[:CAST_ON]-(:Casting)<-[:INSPECTED]-(i:Inspection)-[:FOUND]->(:Defect {id: 'DEF-GAS-POROSITY'})
WHERE i.date >= date('2026-10-01') AND i.date <= date('2026-10-31')
RETURN m.id AS machine, count(*) AS findings
ORDER BY findings DESC, machine""",
    },
    {
        "title": "Variable depth: every node reachable from 'Blister' in 1-4 hops (recursive CTE vs *1..4)",
        "sql": """
WITH RECURSIVE edges(src, dst) AS (
    SELECT defect_id, cause_id FROM defect_causes
    UNION ALL SELECT cause_id, procedure_id FROM cause_procedures
    UNION ALL SELECT procedure_id, part_id FROM procedure_parts
    UNION ALL SELECT part_id, bin_id FROM stock
),
reach(node, depth) AS (
    SELECT 'DEF-BLISTER', 0
    UNION
    SELECT e.dst, r.depth + 1 FROM reach r JOIN edges e ON e.src = r.node WHERE r.depth < 4
)
SELECT COUNT(DISTINCT node) AS reachable_nodes FROM reach WHERE depth > 0""",
        "cypher": """
MATCH (:Defect {id: 'DEF-BLISTER'})-[:CAUSED_BY|CORRECTED_BY|REQUIRES|STOCKED_IN*1..4]->(x)
RETURN count(DISTINCT x) AS reachable_nodes""",
    },
]


def _csv_rows(rel: str) -> list[dict[str, str]]:
    with (KG_DIR / rel).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def load_sqlite() -> sqlite3.Connection:
    """Create the relational schema (sql/relational_schema.sql) and load the same CSV files into it.
    Foreign keys, primary keys and CHECK constraints are enforced while loading."""
    con = sqlite3.connect(":memory:")
    con.executescript(SCHEMA_FILE.read_text(encoding="utf-8"))
    con.execute("PRAGMA foreign_keys = ON")
    for table, rel in TABLES.items():
        cols = [r[1] for r in con.execute(f"PRAGMA table_info({table})")]
        rows = _csv_rows(rel)
        con.executemany(f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join('?' for _ in cols)})",
                        [tuple(r[c] if r[c] != "" else None for c in cols) for r in rows])
        if table == "defects":   # the multi-valued 'aliases' column becomes its own table (1NF)
            con.executemany("INSERT INTO defect_aliases VALUES (?, ?)",
                            [(r["id"], a.strip()) for r in rows for a in r["aliases"].split("|") if a.strip()])
    con.commit()
    return con


def integrity_demo(con: sqlite3.Connection, log=print) -> None:
    """The relational database rejects rows that break the schema - like the graph's constraints."""
    log("\n" + "=" * 100 + "\nIntegrity: the relational schema rejects bad rows (compare cypher/showcase/09)\n" + "=" * 100)
    tests = [
        ("finding for a defect that does not exist (FOREIGN KEY)",
         "INSERT INTO findings VALUES ('INS-V-261015-04B', 'DEF-NOT-A-DEFECT', 'minor', 'deck face')"),
        ("second defect with the same id (PRIMARY KEY)",
         "INSERT INTO defects VALUES ('DEF-COLD-SHUT', 'Cold shut again', 'filling', 'surface', 'duplicate')"),
        ("negative stock (CHECK)",
         "UPDATE stock SET qty_on_hand = -1 WHERE part_id = 'SP-101'"),
        ("delete a defect that findings still refer to (FOREIGN KEY)",
         "DELETE FROM defects WHERE id = 'DEF-COLD-SHUT'"),
    ]
    for what, sql in tests:
        try:
            con.execute(sql)
            log(f"  accepted (unexpected!): {what}")
        except sqlite3.IntegrityError as exc:
            log(f"  rejected: {what:<62} -> {exc}")
    con.rollback()


def run(graph=None, log=print) -> None:
    con = load_sqlite()
    counts = {t: con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in list(TABLES) + ["defect_aliases"]}
    log(f"SQLite: schema from {SCHEMA_FILE.relative_to(PROJECT_ROOT)} ({len(counts)} tables), "
        f"loaded from the same CSV files with foreign keys switched on:")
    log("  " + ", ".join(f"{t} {n}" for t, n in counts.items()))
    for demo in DEMOS:
        log("\n" + "=" * 100 + f"\n{demo['title']}\n" + "=" * 100)
        log("SQL:" + demo["sql"])
        t = time.perf_counter()
        cur = con.execute(demo["sql"])
        sql_rows = [tuple(r) for r in cur.fetchall()]
        sql_ms = (time.perf_counter() - t) * 1000
        log(f"-> {len(sql_rows)} rows in {sql_ms:.1f} ms (SQLite)")
        for r in sql_rows[:8]:
            log(f"   {r}")
        if len(sql_rows) > 8:
            log(f"   ... {len(sql_rows) - 8} more")
        plan = con.execute("EXPLAIN QUERY PLAN " + demo["sql"]).fetchall()
        log("SQLite query plan:")
        for p in plan:
            log(f"   {p[-1]}")
        log("\nCypher:" + demo["cypher"])
        if "RECURSIVE" in demo["sql"]:
            log("(SQL needs a recursive CTE over a UNION of every join table; Cypher uses one variable-length "
                "pattern *1..4)")
        else:
            joins = len(re.findall(r"\bJOIN\b", demo["sql"].upper()))
            log(f"(SQL needs {joins} JOINs; Cypher expresses the same path as one pattern)")
        if graph is not None:
            t = time.perf_counter()
            rows = graph.read(demo["cypher"])
            cy_ms = (time.perf_counter() - t) * 1000
            cy_rows = [tuple(r.values()) for r in rows]
            same = sorted(map(str, cy_rows)) == sorted(map(str, sql_rows))
            log(f"-> {len(cy_rows)} rows in {cy_ms:.1f} ms (Neo4j, includes network round trip)")
            log("   SAME RESULT as SQL" if same else "   results differ - check the data")
    integrity_demo(con, log)
    log("\nNote: with a few hundred rows both databases answer in milliseconds; timing differences here are not a benchmark.")


if __name__ == "__main__":
    print(PROJECT_ROOT)
    run()
