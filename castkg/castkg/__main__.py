"""Command line interface:  python -m castkg <command>

  doctor          check Python packages, Neo4j and Ollama
  csv-check       validate the CSV files in kg/ (no database needed)
  build           load everything into Neo4j (add --reset to start from empty)
  validate        run the data-quality checks and print counts
  ask "..."       answer a question  (--mode kg | graph | vector | all)
  demo            run the showcase questions with all three modes
  evaluate        compare the three modes on eval/questions.yaml
  search "..."    full-text entity search (what KG-RAG entity linking uses; --chunks for text)
  similar "..."   vector search over text chunks (what Vector RAG uses)
  register-image  add a photo to the graph with its defect label and bounding box
  show-image ID   draw the stored bounding boxes of an image
  sql-demo        the same questions in SQL (SQLite) vs Cypher
"""
from __future__ import annotations

import argparse
import sys
import textwrap
import time
from datetime import datetime

from .config import load_settings

MODE_NAMES = {"vector": "Vector RAG (text only)", "kg": "KG-RAG (graph only)", "graph": "GraphRAG (text + graph)"}
DEMO_QUESTIONS = [
    "DCM-02 is producing cold shuts. What is the likely cause, what should the technician do, and are the needed spare parts in stock? Which bin?",
    "Which machine had the most gas porosity findings in October 2026, and does it have a vacuum system?",
    "What does image IMG-V-261015-04B-1 show, where is the defect, which machine made the casting, and what should be done?",
    "Why does too much plunger lubricant cause porosity?",
    "PL-01 is producing scratched panels. What is the likely cause, what should the technician do, and are the needed spare parts in stock? Which bin?",
]


def rule(title: str = "", ch: str = "=") -> str:
    return f"\n{ch * 3} {title} {ch * max(3, 96 - len(title))}" if title else ch * 100


def wrap(text: str, indent: str = "  ") -> str:
    out = []
    for para in text.splitlines():
        out.append(textwrap.fill(para, 110, initial_indent=indent, subsequent_indent=indent + "  ") if para.strip() else "")
    return "\n".join(out)


def open_graph(settings):
    from .db import Graph
    g = Graph(settings)
    try:
        g.driver.verify_connectivity()
    except Exception as exc:  # noqa: BLE001
        sys.exit(f"Cannot connect to Neo4j at {settings.neo4j_uri} as {settings.neo4j_user}: {exc}\n"
                 f"Is Neo4j running (docker compose up -d) and is NEO4J_PASSWORD in .env correct?")
    return g


def ollama(settings):
    from .llm import OllamaClient
    return OllamaClient(settings.ollama_url, settings.llm_timeout_s)


# ----------------------------------------------------------------------------- commands
def cmd_doctor(args, settings) -> int:
    ok = True
    print(f"Python {sys.version.split()[0]}")
    for mod in ("neo4j", "yaml", "PIL"):
        try:
            m = __import__(mod)
            print(f"  ok    {mod} {getattr(m, '__version__', '')}")
        except ImportError:
            ok = False
            print(f"  MISSING {mod}  ->  pip install -r requirements.txt")
    from .csv_check import check
    rep = check()
    print(f"  {'ok' if rep.ok else 'FAIL'}    CSV files ({len(rep.errors)} errors, {len(rep.warnings)} warnings)")
    ok &= rep.ok
    try:
        g = open_graph(settings)
        print(f"  ok    Neo4j {g.verify()} at {settings.neo4j_uri}")
        n = g.read("MATCH (n) RETURN count(n) AS n")[0]["n"]
        print(f"        graph has {n} nodes" + ("  (empty: run  python -m castkg build)" if n == 0 else ""))
        g.close()
    except SystemExit as exc:
        ok = False
        print(f"  FAIL  {exc}")
    from .llm import OllamaError
    client = ollama(settings)
    try:
        print(f"  ok    Ollama {client.version()} at {settings.ollama_url}")
        for model in (settings.llm_model, settings.embed_model):
            if client.has_model(model):
                print(f"  ok    model {model}")
            else:
                ok = False
                print(f"  MISSING model {model}  ->  ollama pull {model}")
    except OllamaError as exc:
        ok = False
        print(f"  FAIL  {exc}")
    print("\nAll good." if ok else "\nFix the items marked FAIL / MISSING above.")
    return 0 if ok else 1


def cmd_csv_check(args, settings) -> int:
    from .csv_check import check
    rep = check()
    for e in rep.errors:
        print(f"ERROR  {e}")
    for w in rep.warnings:
        print(f"WARN   {w}")
    print(f"{sum(rep.counts.values())} rows in {len(rep.counts)} files: {len(rep.errors)} errors, {len(rep.warnings)} warnings")
    return 0 if rep.ok else 1


def cmd_build(args, settings) -> int:
    from .build import build
    from .llm import OllamaError
    client = None if args.no_embed else ollama(settings)
    if client is not None:
        try:
            client.version()
        except OllamaError as exc:
            print(f"Note: {exc}\nBuilding without embeddings; run  python -m castkg build --step embed  later.")
            client = None
    t = time.perf_counter()
    with open_graph(settings) as g:
        ok = build(g, settings, reset=args.reset, embed=not args.no_embed, client=client, step=args.step)
    print(f"\nBuild {'finished' if ok else 'finished with problems'} in {time.perf_counter() - t:.1f}s")
    return 0 if ok else 1


def cmd_validate(args, settings) -> int:
    from .build import run_checks, stats
    with open_graph(settings) as g:
        problems = run_checks(g)
        nodes, rels = stats(g)
    print("\nNodes:")
    for r in nodes:
        print(f"  {r['label']:<18} {r['count']}")
    print("Relationships:")
    for r in rels:
        print(f"  {r['type']:<18} {r['count']}")
    return 0 if problems == 0 else 1


def _print_retrieval(r, args) -> None:
    """A short summary of the database work. --show-context adds the query names and the full context."""
    from .answer import build_context
    if r.analysis is not None:
        ents = r.analysis.entities
        linked = ", ".join(f"{e.name} ({e.label}, by {e.how})" for e in ents) or "nothing"
        print(f"  Linked entities: {linked}")
        if r.analysis.period != "all data" or r.analysis.wants_stats:
            print(f"  Period: {r.analysis.period}" + ("   (statistics question)" if r.analysis.wants_stats else ""))
    if r.mode == "graph":
        extra = [e for e in r.seeds if e.how == "chunk"]
        if extra:
            print("  Reached from the text: " + ", ".join(e.name for e in extra))
    found = [f"{len(r.facts)} facts"] if r.mode != "vector" else []
    found += [f"{len(r.chunks)} text passages"] if r.mode != "kg" else []
    print(f"  Cypher queries run: {len(r.queries)}  |  Retrieved: {', '.join(found)} "
          f"in {r.timings.get('retrieval_s', 0):.2f}s")
    if args.show_context:
        print("  Queries: " + ", ".join(dict.fromkeys(n for n, _ in r.queries)))
        if r.chunks:
            print("  Chunks: " + ", ".join(f"{c.id} ({c.score})" for c in r.chunks))
        print(rule("Context sent to the LLM", "-"))
        print(build_context(r))


def _print_top(r, n_facts: int = 12, n_chunks: int = 3) -> None:
    """--no-llm: the most relevant facts and passages only (they are ranked), not the whole context."""
    if r.facts:
        print(rule(f"Top {min(n_facts, len(r.facts))} of {len(r.facts)} facts from Neo4j "
                   f"(no AI; add --show-context to see all)", "-"))
        for i, f in enumerate(r.facts[:n_facts], start=1):
            print(wrap(f"[F{i}] {f.render()}"))
    if r.chunks:
        print(rule(f"Top {min(n_chunks, len(r.chunks))} of {len(r.chunks)} text passages from the vector index", "-"))
        for i, c in enumerate(r.chunks[:n_chunks], start=1):
            text = c.text if len(c.text) <= 260 else c.text[:260].rsplit(" ", 1)[0] + " ..."
            print(wrap(f"[C{i}] ({c.doc_title}) {text}"))


def _ask(g, settings, question: str, modes: list[str], args, embedder, llm) -> None:
    from .retrieval import retrieve
    # All database work first (the question is embedded once and shared by Vector RAG and GraphRAG),
    # then the LLM writes the answers, so Ollama does not keep swapping its two models.
    results = [retrieve(g, mode, question, settings, embedder) for mode in modes]
    card = _print_repair_card(g, results)
    for r in results:
        # with a repair card, its chain is THE picture; the per-answer picture only with --show-context
        _show(g, settings, question, r, args, llm, show_evidence=args.show_context or not card)


def _print_repair_card(g, results) -> bool:
    """The worker's view at the top of the output: problem, cause, fix, spare parts, stock and bin,
    from ONE Cypher query (repair_card), with no LLM. Shown when the question names a machine and a defect."""
    from .repair_card import card_rows, chain_cypher, format_card, format_rework, rework_rows
    r = next((x for x in results if x.mode in ("kg", "graph") and x.analysis is not None), None)
    if r is None:
        return False
    machine_ids, defect_ids = r.analysis.ids("Machine"), r.analysis.ids("Defect")
    rows = card_rows(g, machine_ids, defect_ids)
    rework = rework_rows(g, defect_ids) if machine_ids and defect_ids else []

    def print_rework() -> None:
        # the rework of the damaged part (Defect -REPAIRED_BY-> Procedure), when the defect has one
        for title, lines in format_rework(rework):
            print(rule(f"Rework card from Neo4j (one Cypher query, no AI): {title}"))
            print("\n".join(lines))

    if not rows:
        if machine_ids and defect_ids:
            print(rule("Repair card from Neo4j (one Cypher query, no AI)"))
            print(f"  No faulty component of {', '.join(machine_ids)} explains this defect in the plant records. "
                  f"See the facts below\n  (for example SUSPECT_CAUSE when the machine is missing equipment).")
            print_rework()
        return False
    findings = {}
    for f in r.facts:
        if f.rel == "HAD_FINDINGS" and f.s_label == "Machine":
            findings.setdefault((f.s_id, f.o_id), (f.prop("findings"), f.prop("first_seen"), f.prop("last_seen")))
    for title, lines in format_card(rows, findings):
        print(rule(f"Repair card from Neo4j (one Cypher query, no AI): {title}"))
        print("\n".join(lines))
    print_rework()
    machines = list(dict.fromkeys(x["machine"] for x in rows))
    defects = list(dict.fromkeys(x["defect_id"] for x in rows))
    print(rule("Draw this repair chain in Neo4j Browser - one line, copy all of it", "-"))
    print(chain_cypher(machines, defects))
    return True


_STOCK_ROWS: list | None = None


def _stock_checks(g, text: str) -> list:
    """Check the stock and bin claims of an LLM answer against Neo4j (the stock is read once per run)."""
    global _STOCK_ROWS
    from . import cypher_lib
    from .answer import check_stock_claims
    if _STOCK_ROWS is None:
        _STOCK_ROWS = g.read(cypher_lib.library("retrieval.cypher")["stock_of_all_parts"])
    return check_stock_claims(text, _STOCK_ROWS)


def _show(g, settings, question: str, r, args, llm, show_evidence: bool = True) -> None:
    from .answer import answer as make_answer, evidence_cypher, evidence_ids
    mode = r.mode
    print(rule(MODE_NAMES[mode]))
    _print_retrieval(r, args)
    ans = None
    if llm is not None:
        from .llm import OllamaError
        try:
            print("  Generating the local model answer; this can take several minutes...", flush=True)
            ans = make_answer(r, llm, settings)
        except OllamaError as exc:   # for example a slow laptop hit LLM_TIMEOUT_S: still show the database part
            print(rule("Answer", "-"))
            print(wrap(f"No answer from the LLM: {exc}"))
    if ans is not None:
        print(rule("Answer", "-"))
        print(wrap(ans.text))
        stats = ans.stats
        print(f"\n  [{settings.llm_model}: {stats.get('prompt_tokens')} prompt tokens, {stats.get('llm_s')}s]"
              + (f"  WARNING: {stats['warning']}" if stats.get("warning") else ""))
        checks = _stock_checks(g, ans.text)
        if checks:
            print("  Database check of the answer's stock and bin claims (from Neo4j):")
            for c in checks:
                if c.ok:
                    print(f"    ok     {c.part_id} {c.name}: {c.truth}")
                else:
                    print(f"    WRONG  {c.part_id} {c.name}: {c.problem}, but Neo4j says {c.truth}")
        if ans.cited_facts:
            src = sorted({s for i in ans.cited_facts for s in (r.facts[i - 1].prop("src") or ())})
            if src:
                from . import cypher_lib
                rows = g.read(cypher_lib.library("retrieval.cypher")["source_lookup"], ids=src)
                print("  Sources behind the cited facts (from the (:Source) nodes):")
                for s in rows:
                    print(f"    {s['id']:<12} {s['title']} - {s['publisher']}" + (f"  {s['url']}" if s["url"] else ""))
    elif not args.show_context:
        _print_top(r)
    if mode != "vector":
        ids = evidence_ids(r, ans)
        if show_evidence:
            print(rule("Picture of the facts behind this answer - one line, copy all of it into Neo4j Browser", "-"))
            print(evidence_cypher(ids))
        if args.save:
            from . import cypher_lib
            run_id = f"RUN-{datetime.now().strftime('%Y%m%d-%H%M%S')}-{mode}"
            linked = g.write_rows(cypher_lib.library("retrieval.cypher")["save_run"], id=run_id, question=question,
                                  mode=mode, answer=ans.text if ans else "", created=datetime.now().isoformat(timespec="seconds"),
                                  evidence_ids=ids)
            print(f"\n  Saved as (:QARun {{id: '{run_id}'}}) linked to {linked[0]['linked'] if linked else 0} evidence nodes. Show it with:")
            print(f"  MATCH (q:QARun {{id: '{run_id}'}})-[e:EVIDENCE]->(n) OPTIONAL MATCH (n)-[r]->(m) WHERE (q)-[:EVIDENCE]->(m) RETURN q, e, n, r, m")


def _clients(settings, modes, no_llm):
    from .llm import OllamaError
    client = ollama(settings)
    embedder = llm = None
    needs_embed = any(m in ("vector", "graph") for m in modes)
    if needs_embed or not no_llm:
        try:
            client.version()
        except OllamaError as exc:
            sys.exit(str(exc))
    if needs_embed:
        embedder = client
    if not no_llm:
        llm = client
    return embedder, llm


def cmd_ask(args, settings) -> int:
    modes = ["vector", "kg", "graph"] if args.mode == "all" else [args.mode]
    embedder, llm = _clients(settings, modes, args.no_llm)
    print(f"Question: {args.question}")
    with open_graph(settings) as g:
        _ask(g, settings, args.question, modes, args, embedder, llm)
    return 0


def cmd_demo(args, settings) -> int:
    modes = ["vector", "kg", "graph"]
    embedder, llm = _clients(settings, modes, args.no_llm)
    with open_graph(settings) as g:
        from .retrieval import retrieve
        # every retrieval first (embedding model), then every answer (chat model): no model swapping
        prepared = [(qn, [retrieve(g, mode, qn, settings, embedder) for mode in modes]) for qn in DEMO_QUESTIONS]
        for qn, results in prepared:
            print("\n" + "#" * 100 + f"\nQuestion: {qn}")
            card = _print_repair_card(g, results)
            for r in results:
                _show(g, settings, qn, r, args, llm, show_evidence=args.show_context or not card)
    return 0


def cmd_evaluate(args, settings) -> int:
    from .evaluate import run
    modes = args.modes.split(",")
    embedder, llm = _clients(settings, modes, args.no_llm)
    ids = set(args.questions.split(",")) if args.questions else None
    with open_graph(settings) as g:
        out = run(g, settings, embedder, llm, modes=modes, question_ids=ids)
    print((out / "summary.md").read_text(encoding="utf-8"))
    return 0


def cmd_search(args, settings) -> int:
    from . import cypher_lib
    from .linking import analyse_question, lucene_query
    from .text_match import normalize
    with open_graph(settings) as g:
        query = args.lucene or lucene_query(normalize(args.text).split())
        print(f"Lucene query: {query}\n")
        if args.chunks:
            rows = g.read(cypher_lib.library("retrieval.cypher")["keyword_chunks"], search=query, limit=args.limit)
            for r in rows:
                print(f"{r['score']:6.2f}  {r['id']}\n{wrap(r['text'][:300])}\n")
            return 0
        rows = g.read(cypher_lib.library("retrieval.cypher")["entity_fulltext"], search=query, limit=args.limit)
        for r in rows:
            print(f"  {r['score']:6.2f}  {r['label']:<16} {r['id']:<26} {r['name']}")
        a = analyse_question(g, args.text)
        print("\nEntity linking result: " + (", ".join(f"{e.name} [{e.label}, by {e.how}]" for e in a.entities) or "nothing"))
    return 0


def cmd_similar(args, settings) -> int:
    from .retrieval import Retrieval, vector_search
    embedder, _ = _clients(settings, ["vector"], True)
    with open_graph(settings) as g:
        r = Retrieval(mode="vector", question=args.text)
        for c in vector_search(g, r, embedder, settings, args.text):
            print(f"{c.score:.4f}  {c.id}\n{wrap(c.text[:400])}\n")
    return 0


def cmd_register_image(args, settings) -> int:
    from pathlib import Path
    from .images import register_image
    bbox = [int(x) for x in args.bbox.split(",")] if args.bbox else None
    if bbox and len(bbox) != 4:
        sys.exit("--bbox needs four numbers: x1,y1,x2,y2")
    with open_graph(settings) as g:
        image_id = register_image(g, Path(args.file), args.defect, bbox, args.machine, args.inspection, args.by,
                                  args.caption or f"Photo of {args.defect}", args.licence)
    print(f"Registered {image_id}. It is in the graph and in kg/plant/uploads.csv. Try:")
    print(f'  python -m castkg ask "What does image {image_id} show and how do we fix it?" --mode kg')
    return 0


def cmd_show_image(args, settings) -> int:
    from .images import draw_boxes
    with open_graph(settings) as g:
        out = draw_boxes(g, args.image_id, open_it=not args.no_open)
    print(f"Saved {out}")
    return 0


def cmd_sql_demo(args, settings) -> int:
    from .sql_demo import run
    graph = None
    try:
        from .db import Graph
        graph = Graph(settings)
        graph.driver.verify_connectivity()
    except Exception:  # noqa: BLE001
        print("(Neo4j is not reachable - showing SQL only)")
        graph = None
    run(graph)
    if graph:
        graph.close()
    return 0


def _safe_console() -> None:
    """Never crash on a character the terminal cannot show (for example an LLM answer with a
    degree sign, printed to a Windows terminal or piped into a file)."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass


def main(argv: list[str] | None = None) -> int:
    _safe_console()
    p = argparse.ArgumentParser(prog="python -m castkg", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("doctor")
    sub.add_parser("csv-check")
    b = sub.add_parser("build")
    b.add_argument("--reset", action="store_true", help="delete the project graph first")
    b.add_argument("--no-embed", action="store_true", help="skip embeddings (no Ollama needed)")
    b.add_argument("--step", choices=["all", "load", "text", "embed"], default="all")
    sub.add_parser("validate")
    for name in ("ask", "demo"):
        a = sub.add_parser(name)
        if name == "ask":
            a.add_argument("question")
            a.add_argument("--mode", choices=["kg", "graph", "vector", "all"], default="all")
        a.add_argument("--no-llm", action="store_true", help="only show what the database retrieved")
        a.add_argument("--show-context", action="store_true", help="print the full context given to the LLM")
        a.add_argument("--save", action="store_true", help="store the run as a (:QARun) node with EVIDENCE links")
    e = sub.add_parser("evaluate")
    e.add_argument("--modes", default="vector,kg,graph")
    e.add_argument("--no-llm", action="store_true", help="only measure retrieval (fast)")
    e.add_argument("--questions", help="comma-separated question ids, e.g. Q01,Q05")
    s = sub.add_parser("search")
    s.add_argument("text")
    s.add_argument("--lucene", help="use this exact Lucene query instead")
    s.add_argument("--limit", type=int, default=10)
    s.add_argument("--chunks", action="store_true", help="search the text chunks (keyword search) instead of entities")
    v = sub.add_parser("similar")
    v.add_argument("text")
    ri = sub.add_parser("register-image")
    ri.add_argument("file")
    ri.add_argument("--defect", required=True, help="e.g. DEF-COLD-SHUT")
    ri.add_argument("--bbox", help="x1,y1,x2,y2 in pixels")
    ri.add_argument("--machine", help="e.g. DCM-02")
    ri.add_argument("--inspection", help="e.g. INS-V-261006-02A")
    ri.add_argument("--by", required=True, help="who labelled it")
    ri.add_argument("--caption")
    ri.add_argument("--licence", default="Photo taken by the project team")
    si = sub.add_parser("show-image")
    si.add_argument("image_id")
    si.add_argument("--no-open", action="store_true")
    sub.add_parser("sql-demo")

    args = p.parse_args(argv)
    settings = load_settings()
    handler = {
        "doctor": cmd_doctor, "csv-check": cmd_csv_check, "build": cmd_build, "validate": cmd_validate,
        "ask": cmd_ask, "demo": cmd_demo, "evaluate": cmd_evaluate, "search": cmd_search, "similar": cmd_similar,
        "register-image": cmd_register_image, "show-image": cmd_show_image, "sql-demo": cmd_sql_demo,
    }[args.command]
    return handler(args, settings)


if __name__ == "__main__":
    sys.exit(main())
