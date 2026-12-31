"""Turn retrieved context into a prompt, call the LLM, and collect what it cited."""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field

from .retrieval import Retrieval

SYSTEM_PROMPT = """You are CastKG, an assistant for maintenance engineers in an automotive parts plant with two lines:
aluminium engine-block die casting (machines DCM-01 to DCM-04) and a body panel line for steel car body panels (PL-01).
Answer the question using ONLY the numbered context below: graph facts [F#] and text passages [C#].
Rules:
- Every sentence with a fact must cite its context ids in square brackets, e.g. [F3] or [C2][F7].
- Do not add knowledge that is not in the context. If the context does not answer the question, reply exactly:
  "The knowledge graph does not contain enough information to answer this."
- Copy machine ids, part numbers, bin locations, quantities and dates exactly as written.
- Stock: give each spare part its own bullet with its own stock_status, exactly as written. Never put
  two parts with a different stock_status in one sentence. OUT OF STOCK means none on hand
  (qty_on_hand: 0): never call such a part available or in stock.
- When the question names a machine, base the diagnosis and the spare parts first on the facts computed
  for that machine (SUSPECT_CAUSE, REPAIR_NEEDS_PART, HAD_FINDINGS); they come from its own records.
- Plant records, stock levels and machines are simulated demo data; report them as given.
- Be concise: at most about 150 words. Use short bullet points for lists."""

NO_ANSWER = "The knowledge graph does not contain enough information to answer this."


@dataclass
class Answer:
    text: str
    prompt: str
    cited_facts: list[int] = field(default_factory=list)
    cited_chunks: list[int] = field(default_factory=list)
    stats: dict = field(default_factory=dict)


def build_context(r: Retrieval) -> str:
    lines: list[str] = []
    if r.mode in ("kg", "graph"):
        lines.append("GRAPH FACTS (from Neo4j):")
        if r.facts:
            lines += [f"[F{i}] {f.render()}" for i, f in enumerate(r.facts, start=1)]
        else:
            lines.append("(no facts found)")
    if r.mode in ("vector", "graph"):
        lines.append("")
        lines.append("TEXT PASSAGES (from the vector index):")
        if r.chunks:
            lines += [f"[C{i}] ({c.doc_title}) {c.text}" for i, c in enumerate(r.chunks, start=1)]
        else:
            lines.append("(no passages found)")
    return "\n".join(lines)


def build_prompt(r: Retrieval) -> str:
    return f"Question: {r.question}\n\nContext:\n{build_context(r)}\n\nAnswer (with [F#]/[C#] citations):"


def answer(r: Retrieval, llm, settings) -> Answer:
    prompt = build_prompt(r)
    t = time.perf_counter()
    text, stats = llm.chat(settings.llm_model, SYSTEM_PROMPT, prompt, num_ctx=settings.llm_num_ctx)
    stats["llm_s"] = round(time.perf_counter() - t, 2)
    facts, chunks = parse_citations(text, len(r.facts), len(r.chunks))
    return Answer(text=text, prompt=prompt, cited_facts=facts, cited_chunks=chunks, stats=stats)


def parse_citations(text: str, n_facts: int, n_chunks: int) -> tuple[list[int], list[int]]:
    """Find [F3], [C2][F7], [F3, F8] ... in the answer."""
    facts, chunks = set(), set()
    for group in re.findall(r"\[([^\]]{1,60})\]", text):
        facts |= {int(n) for n in re.findall(r"\bF(\d+)\b", group) if 0 < int(n) <= n_facts}
        chunks |= {int(n) for n in re.findall(r"\bC(\d+)\b", group) if 0 < int(n) <= n_chunks}
    return sorted(facts), sorted(chunks)


def evidence_cypher(ids: list[str]) -> str:
    """A query to paste into Neo4j Browser that draws the evidence: the nodes behind the answer and
    only the stored relationships that directly connect two of them (no detours through other nodes).
    It is ONE line, so it is easy to select and copy as a whole from the terminal."""
    shown = [i for i in ids if i and i != "PLANT"]
    id_list = ", ".join("'" + i.replace("'", "\\'") + "'" for i in shown)
    return (f"WITH [{id_list}] AS ids MATCH (a) WHERE a.id IN ids "
            f"OPTIONAL MATCH (a)-[r]->(b) WHERE b.id IN ids RETURN a, r, b")


# --------------------------------------------------------------------------- database check of the answer
# A small LLM can mix up facts it was given correctly (for example call two parts "out of stock" when
# only one is). So after it answers, every stock or bin claim about a spare part is checked against
# Neo4j, which is the source of truth.
_PART_ID = re.compile(r"\bSP-\d{3}\b")
_BIN_ID = re.compile(r"\bWH\d-[A-Z]-\d{2}\b")
_SAYS_OUT = re.compile(r"out of stock|not in stock|no stock|none (?:left|on hand|in stock)|not available|"
                       r"unavailable|qty_on_hand\W{0,3}0\b|\b0\s+(?:on hand|left|in stock)|zero stock", re.I)
_SAYS_IN = re.compile(r"\bin stock\b|\bavailable\b|qty_on_hand\W{0,3}[1-9]|\b[1-9]\d*\s+(?:on hand|left|in stock)", re.I)


@dataclass
class StockCheck:
    part_id: str
    name: str
    ok: bool
    truth: str          # what Neo4j says, e.g. "IN STOCK, 3 on hand, bin WH1-B-03"
    problem: str = ""   # what the answer said that is wrong


def check_stock_claims(text: str, stock_rows: list[dict]) -> list[StockCheck]:
    """Compare what the answer says about each spare part's stock and bin with the database.

    stock_rows: rows of the query stock_of_all_parts (id, name, qty_on_hand, reorder_level, bins).
    Only clear contradictions count as wrong: a sentence that mentions a part and says it is out of
    stock (or available, or in another bin) while the database says otherwise."""
    from .retrieval import stock_status

    parts = {r["id"]: r for r in stock_rows}
    names = {r["id"]: (r.get("name") or "").lower() for r in stock_rows}
    results: dict[str, StockCheck] = {}
    flat = re.sub(r"\n(?!\s*(?:[-*•]|\d+[.)])\s)", " ", text)   # join hard-wrapped lines, keep bullets apart
    for sentence in re.split(r"(?<=[.!?])\s+|\n+", flat):
        low = sentence.lower()
        mentioned = set(_PART_ID.findall(sentence)) | {pid for pid, n in names.items() if n and n in low}
        mentioned &= parts.keys()
        if not mentioned:
            continue
        says_out = bool(_SAYS_OUT.search(sentence))
        says_in = bool(_SAYS_IN.search(_SAYS_OUT.sub(" ", sentence)))
        bins_said = set(_BIN_ID.findall(sentence))
        if not (says_out or says_in or bins_said):
            continue
        for pid in sorted(mentioned):
            row = parts[pid]
            qty = row.get("qty_on_hand") or 0
            qty = int(qty) if float(qty).is_integer() else qty
            bins = [b for b in (row.get("bins") or []) if b]
            truth = (f"{stock_status(qty, row.get('reorder_level')) if bins else 'NOT STOCKED'}, {qty} on hand"
                     + (f", bin {', '.join(bins)}" if bins else ""))
            problem = ""
            if qty == 0 and says_in and not says_out:
                problem = "the answer says it is available"
            elif qty > 0 and says_out and not says_in:
                problem = "the answer says it is out of stock"
            elif bins_said and bins and not bins_said & set(bins):
                problem = f"the answer puts it in bin {', '.join(sorted(bins_said))}"
            previous = results.get(pid)
            if previous is None or (previous.ok and problem):
                results[pid] = StockCheck(pid, row.get("name") or pid, not problem, truth, problem)
    return [results[pid] for pid in sorted(results)]


def evidence_ids(r: Retrieval, ans: Answer | None = None, limit: int = 45) -> list[str]:
    """Node ids behind the answer: the cited facts and chunks if the LLM cited any, else the top-ranked
    retrieved facts (the first 12) and passages (the first 3), so the picture stays readable."""
    ids: list[str] = []
    facts = [r.facts[i - 1] for i in ans.cited_facts] if ans and ans.cited_facts else r.facts[:12]
    chunks = [r.chunks[i - 1] for i in ans.cited_chunks] if ans and ans.cited_chunks else r.chunks[:3]
    for f in facts:
        for i in (f.s_id, f.o_id):
            if i not in ids and i != "PLANT":
                ids.append(i)
    for c in chunks:
        ids.append(c.id)
        if c.doc_id not in ids:
            ids.append(c.doc_id)
    return ids[:limit]
