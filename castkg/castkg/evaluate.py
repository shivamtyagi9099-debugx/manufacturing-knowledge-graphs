"""Compare the three retrieval modes on a fixed question set (eval/questions.yaml).

Metrics (all automatic and reproducible):
  context_recall  - share of the question's gold facts that appear in the retrieved context
                    (does the database give the LLM what it needs? no LLM involved)
  answer_recall   - share of the gold facts that the generated answer mentions
  context_size    - number of facts + chunks handed to the LLM
  retrieval_s / llm_s - time
A gold fact is matched case-insensitively as whole words; "A | B" means A or B counts.
"""
from __future__ import annotations

import csv
import json
import re
import statistics
import time
from datetime import datetime
from pathlib import Path

from .config import EVAL_DIR
from .llm import OllamaError
from .retrieval import retrieve

MODES = ("vector", "kg", "graph")
MODE_NAMES = {"vector": "Vector RAG", "kg": "KG-RAG", "graph": "GraphRAG"}


def load_questions(path: Path | None = None) -> list[dict]:
    import yaml
    data = yaml.safe_load((path or EVAL_DIR / "questions.yaml").read_text(encoding="utf-8"))
    return data["questions"]


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text.lower())


def matches(gold: str, text: str) -> bool:
    """True if any alternative of the gold item occurs in the text as whole words."""
    t = _norm(text)
    for alt in (a.strip() for a in gold.split("|")):
        if alt and re.search(r"(?<![a-z0-9])" + re.escape(_norm(alt)) + r"(?![a-z0-9])", t):
            return True
    return False


def recall(golds: list[str], text: str) -> float:
    if not golds:
        return 1.0
    return sum(matches(g, text) for g in golds) / len(golds)


def run(graph, settings, embedder=None, llm=None, modes=MODES, question_ids=None, log=print) -> Path:
    from .answer import answer as make_answer

    questions = load_questions()
    if question_ids:
        questions = [q for q in questions if q["id"] in question_ids]
    out_dir = EVAL_DIR / "results" / datetime.now().strftime("%Y%m%d-%H%M%S")
    out_dir.mkdir(parents=True, exist_ok=True)
    # Phase 1: retrieval for every question and mode (database + embedding model only).
    rows, prepared = [], []
    for q in questions:
        log(f"{q['id']} [{q['category']}] {q['question']}")
        for mode in modes:
            r = retrieve(graph, mode, q["question"], settings, embedder)
            ctx = r.context_text()
            row = {
                "id": q["id"], "category": q["category"], "mode": mode, "question": q["question"],
                "context_recall": round(recall(q["gold"], ctx), 3),
                "facts": len(r.facts), "chunks": len(r.chunks),
                "retrieval_s": r.timings.get("retrieval_s"),
                "linked": ", ".join(e.id for e in (r.analysis.entities if r.analysis else [])),
                "missing_in_context": "; ".join(g for g in q["gold"] if not matches(g, ctx)),
            }
            rows.append(row)
            prepared.append((q, r, row))
            log(f"   {MODE_NAMES[mode]:<10} context recall {row['context_recall']:.2f}"
                + (f"   missing: {row['missing_in_context']}" if row["missing_in_context"] else ""))
    # Phase 2: the LLM writes every answer. Doing all retrieval first means Ollama loads the chat
    # model once, instead of swapping between the embedding and chat models for every question.
    if llm is not None:
        log(f"\nGenerating {len(prepared)} answers with {settings.llm_model} ...")
        for n, (q, r, row) in enumerate(prepared, start=1):
            t = time.perf_counter()
            try:
                text, note = make_answer(r, llm, settings).text, ""
            except OllamaError as exc:   # e.g. a slow laptop hit LLM_TIMEOUT_S: count it as wrong and go on
                text, note = "", f"   NO ANSWER: {exc}"
            row.update({"answer_recall": round(recall(q["gold"], text), 3),
                        "llm_s": round(time.perf_counter() - t, 2),
                        "answer": text.replace("\n", " ") or "(no answer)"})
            log(f"   [{n}/{len(prepared)}] {q['id']} {MODE_NAMES[row['mode']]:<10} answer recall "
                f"{row['answer_recall']:.2f}  ({row['llm_s']:.0f}s){note}")
    _write(out_dir, rows, llm is not None)
    log(f"\nResults written to {out_dir}")
    return out_dir


def _write(out_dir: Path, rows: list[dict], with_llm: bool) -> None:
    keys = list(rows[0].keys()) if rows else []
    for r in rows:
        for k in r:
            if k not in keys:
                keys.append(k)
    with (out_dir / "results.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)
    (out_dir / "results.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")
    (out_dir / "summary.md").write_text(summary_markdown(rows, with_llm), encoding="utf-8")


def summary_markdown(rows: list[dict], with_llm: bool) -> str:
    modes = [m for m in MODES if any(r["mode"] == m for r in rows)]
    cats = list(dict.fromkeys(r["category"] for r in rows))

    def avg(mode, key, cat=None):
        vals = [r[key] for r in rows if r["mode"] == mode and (cat is None or r["category"] == cat) and key in r]
        return statistics.mean(vals) if vals else float("nan")

    lines = ["# Evaluation summary", "", f"Questions: {len({r['id'] for r in rows})}", ""]
    metrics = [("context_recall", "Context recall")] + ([("answer_recall", "Answer recall")] if with_llm else [])
    for key, title in metrics:
        lines += [f"## {title} by question type", "",
                  "| Question type | " + " | ".join(MODE_NAMES[m] for m in modes) + " |",
                  "|---|" + "---:|" * len(modes)]
        for c in cats:
            n = len({r['id'] for r in rows if r['category'] == c})
            lines.append(f"| {c} ({n}) | " + " | ".join(f"{avg(m, key, c):.2f}" for m in modes) + " |")
        lines.append("| **All** | " + " | ".join(f"**{avg(m, key):.2f}**" for m in modes) + " |")
        lines.append("")
    lines += ["## Average context size and time", "", "| Mode | Facts | Chunks | Retrieval s" + (" | LLM s" if with_llm else "") + " |",
              "|---|---:|---:|---:|" + ("---:|" if with_llm else "")]
    for m in modes:
        lines.append(f"| {MODE_NAMES[m]} | {avg(m, 'facts'):.1f} | {avg(m, 'chunks'):.1f} | {avg(m, 'retrieval_s'):.3f}"
                     + (f" | {avg(m, 'llm_s'):.1f}" if with_llm else "") + " |")
    lines += ["", "## Per question (context recall)", "",
              "| Id | Type | " + " | ".join(MODE_NAMES[m] for m in modes) + " |", "|---|---|" + "---:|" * len(modes)]
    for qid in dict.fromkeys(r["id"] for r in rows):
        cat = next(r["category"] for r in rows if r["id"] == qid)
        vals = []
        for m in modes:
            x = next((r for r in rows if r["id"] == qid and r["mode"] == m), None)
            vals.append(f"{x['context_recall']:.2f}" if x else "-")
        lines.append(f"| {qid} | {cat} | " + " | ".join(vals) + " |")
    return "\n".join(lines) + "\n"
