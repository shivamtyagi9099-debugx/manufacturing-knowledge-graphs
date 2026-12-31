"""The three retrieval pipelines.

  vector  : question -> embedding -> vector index -> top-k text chunks          (text only)
  kg      : question -> entity linking -> Cypher graph traversals -> facts       (graph only)
  graph   : question -> vector index -> chunks -> MENTIONS -> entities
                     + entity linking  -> Cypher graph traversals -> facts + chunks  (both)

All database work is done by the named queries in cypher/retrieval.cypher.
"""
from __future__ import annotations

import time
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from . import cypher_lib
from .linking import LinkedEntity, QuestionAnalysis, analyse_question

Q = None  # query library, loaded lazily


def q(name: str) -> str:
    global Q
    if Q is None:
        Q = cypher_lib.library("retrieval.cypher")
    return Q[name]


# ----------------------------------------------------------------------------- data classes
ID_LABELS = {"Part", "Machine", "Die", "Bin", "Image", "Inspection", "Casting"}


@dataclass(frozen=True)
class Fact:
    s_id: str
    s_label: str
    s_name: str
    rel: str
    o_id: str
    o_label: str
    o_name: str
    props: tuple = ()          # sorted (key, value) pairs
    hop: int = 1
    derived: bool = False      # True = computed by an aggregation query, not a stored relationship
    priority: float = 0.0      # set by the ranking step

    @property
    def key(self) -> tuple:
        return (self.s_id, self.rel, self.o_id, self.props)

    def prop(self, name: str, default: Any = None) -> Any:
        return dict(self.props).get(name, default)

    @staticmethod
    def _node(name: str, label: str, nid: str) -> str:
        if label in ID_LABELS and nid and nid != name:
            return f"{name} [{nid}] ({label})"
        return f"{name} ({label})"

    def render(self) -> str:
        if self.rel == "DEFINITION":
            return f"{self._node(self.s_name, self.s_label, self.s_id)}: {self.o_name}"
        if self.s_id == self.o_id and self.derived:          # summary of one node, e.g. inspection results
            shown = ", ".join(f"{k}: {_fmt(v)}" for k, v in self.props)
            return f"{self._node(self.s_name, self.s_label, self.s_id)} {self.rel} {{{shown}}}  | computed by query"
        shown = [(k, v) for k, v in self.props if k not in ("src", "ref", "simulated", "annotated_on")]
        brace = (" {" + ", ".join(f"{k}: {_fmt(v)}" for k, v in shown) + "}") if shown else ""
        text = f"{self._node(self.s_name, self.s_label, self.s_id)} -{self.rel}{brace}-> {self._node(self.o_name, self.o_label, self.o_id)}"
        src = self.prop("src")
        if src:
            text += f"  | source: {', '.join(src)}"
        if self.derived:
            text += "  | computed by query"
        return text


def _fmt(v: Any) -> str:
    if isinstance(v, (list, tuple)):
        return "[" + ", ".join(str(x) for x in v) + "]"
    return str(v)


def _props(d: dict | None) -> tuple:
    if not d:
        return ()
    return tuple(sorted((k, tuple(v) if isinstance(v, list) else v) for k, v in d.items() if v is not None and v != ""))


def stock_status(qty_on_hand, reorder_level, qty_needed=None) -> str | None:
    """Spell out what the stock numbers mean, so the LLM cannot misread `qty_on_hand: 0`."""
    if qty_on_hand is None:
        return None
    if qty_on_hand <= 0:
        return "OUT OF STOCK"
    if qty_needed is not None and qty_on_hand < qty_needed:
        return f"NOT ENOUGH (need {qty_needed}, have {qty_on_hand})"
    if reorder_level is not None and qty_on_hand < reorder_level:
        return "IN STOCK but below reorder level"
    return "IN STOCK"


STATUS_TEXT = {"degraded": "is degraded", "worn": "is worn", "attention": "needs attention", "failed": "has failed"}


@dataclass
class Chunk:
    id: str
    text: str
    doc_id: str
    doc_title: str
    doc_kind: str
    score: float


@dataclass
class Retrieval:
    mode: str
    question: str
    analysis: QuestionAnalysis | None = None
    facts: list[Fact] = field(default_factory=list)
    chunks: list[Chunk] = field(default_factory=list)
    seeds: list[LinkedEntity] = field(default_factory=list)
    queries: list[tuple[str, dict]] = field(default_factory=list)   # (query name, parameters) actually run
    timings: dict[str, float] = field(default_factory=dict)

    def evidence_ids(self, limit: int = 60) -> list[str]:
        ids: list[str] = []
        for f in self.facts:
            for i in (f.s_id, f.o_id):
                if i and i not in ids:
                    ids.append(i)
        for c in self.chunks:
            ids.append(c.id)
        return ids[:limit]

    def context_text(self) -> str:
        """Everything the LLM gets to see (used for the context-recall metric)."""
        parts = [f.render() for f in self.facts] + [f"{c.doc_title}: {c.text}" for c in self.chunks]
        return "\n".join(parts)


# ----------------------------------------------------------------------------- ranking
REL_PRIORITY = {
    "DEFINITION": 3.0, "CAUSED_BY": 3.0, "SUSPECT_CAUSE": 3.5, "CORRECTED_BY": 2.6, "REPAIRED_BY": 2.0,
    "HAD_FINDINGS": 2.8, "FINDING": 2.4, "EQUIPPED_WITH": 2.2, "LACKS": 3.2, "REQUIRES": 2.0, "STOCKED_IN": 2.0,
    "RUNS": 1.8, "SHOWS": 3.0, "CAPTURED": 2.0, "INSPECTED": 1.5, "CAST_ON": 1.5, "INSPECTION_RESULTS": 1.6,
    "INVOLVES": 1.6, "ORIGINATES_IN": 1.4, "DETECTED_BY": 1.4, "ILLUSTRATED_BY": 1.4, "VARIANT_OF": 2.0,
    "ACTS_ON": 0.8, "PART_OF": 0.6, "NEEDS_EQUIPMENT": 2.4, "TOTAL_FINDINGS": 2.6, "REPAIR_NEEDS_PART": 3.4,
}
INTENT_BOOST = {
    "cause": {"CAUSED_BY", "SUSPECT_CAUSE", "INVOLVES", "ORIGINATES_IN"},
    "fix": {"CORRECTED_BY", "REPAIRED_BY", "REQUIRES", "ILLUSTRATED_BY", "NEEDS_EQUIPMENT", "REPAIR_NEEDS_PART"},
    "detect": {"DETECTED_BY"},
    "stock": {"REQUIRES", "STOCKED_IN", "PART_OF", "REPAIR_NEEDS_PART"},
    "parameter": {"INVOLVES"},
    "image": {"SHOWS", "CAPTURED", "ILLUSTRATED_BY"},
}


def rank_facts(facts: list[Fact], analysis: QuestionAnalysis | None, max_facts: int) -> list[Fact]:
    """Remove duplicates, score each fact and keep the best `max_facts`."""
    best: dict[tuple, Fact] = {}
    for f in facts:
        if f.key not in best or f.hop < best[f.key].hop:
            best[f.key] = f
    intents = analysis.intents if analysis else set()
    suspects = {f.o_id for f in best.values() if f.rel == "SUSPECT_CAUSE"}
    scored = []
    for f in best.values():
        score = REL_PRIORITY.get(f.rel, 1.0) - 0.6 * (f.hop - 1)
        if any(f.rel in INTENT_BOOST[i] for i in intents):
            score += 1.2
        if f.s_id in suspects:           # e.g. how to correct the cause that this machine's records point to
            score += 0.8
        scored.append(Fact(**{**f.__dict__, "priority": round(score, 2)}))
    scored.sort(key=lambda f: (-f.priority, f.hop, f.rel, f.s_id, f.o_id))
    return scored[:max_facts]


# ----------------------------------------------------------------------------- graph facts
def _run(graph, r: Retrieval, name: str, query: str | None = None, **params) -> list[dict]:
    r.queries.append((name, params))
    return graph.read(query or q(name), **params)


def _rows_to_facts(rows: list[dict]) -> list[Fact]:
    out = []
    for row in rows:
        props = dict(row.get("props") or {})
        if row["rel"] == "STOCKED_IN" and "qty_on_hand" in props:
            props["stock_status"] = stock_status(props.get("qty_on_hand"), props.get("reorder_level"))
        out.append(Fact(row["s_id"], row["s_label"], row["s_name"], row["rel"], row["o_id"], row["o_label"],
                        row["o_name"], _props(props), int(row.get("hop") or 1)))
    return out


def _window(a: QuestionAnalysis) -> dict:
    return {"date_from": a.date_from, "date_to": a.date_to}


def _period_props(a: QuestionAnalysis) -> tuple:
    return (("period", a.period),)


def graph_facts(graph, r: Retrieval, a: QuestionAnalysis, seeds: list[LinkedEntity]) -> list[Fact]:
    """Run the label-specific Cypher traversals for every seed entity."""
    by_label: dict[str, list[str]] = {}
    for e in seeds:
        by_label.setdefault(e.label, [])
        if e.id not in by_label[e.label]:
            by_label[e.label].append(e.id)
    facts: list[Fact] = []
    win = _window(a)

    # definitions / descriptions of knowledge entities
    knowledge_ids = [i for lbl in ("Defect", "Cause", "ProcessParameter", "Procedure", "InspectionMethod", "Component", "Part")
                     for i in by_label.get(lbl, [])]
    if knowledge_ids:
        for row in _run(graph, r, "node_details", ids=knowledge_ids):
            if row.get("text"):
                text = row["text"] + (f" (unit: {row['unit']})" if row.get("unit") else "")
                facts.append(Fact(row["id"], row["label"], row["name"], "DEFINITION", row["id"], row["label"], text,
                                  (("src", tuple(row.get("sources") or ())),), 1))

    # images and inspections first: they add the defect/machine they are about as new seeds
    extra_defects: list[str] = []
    extra_machines: list[str] = []
    if by_label.get("Image"):
        for row in _run(graph, r, "image_context", ids=by_label["Image"]):
            img = row["image_id"]
            if row.get("defect_id"):
                facts.append(Fact(img, "Image", row.get("caption") or img, "SHOWS", row["defect_id"], "Defect", row["defect"],
                                  _props({"bbox": row.get("bbox"), "annotated_by": row.get("annotated_by")}), 1))
                extra_defects.append(row["defect_id"])
            if row.get("inspection_id"):
                facts.append(Fact(row["inspection_id"], "Inspection", row["inspection_id"], "CAPTURED", img, "Image",
                                  row.get("caption") or img,
                                  _props({"date": row.get("date"), "result": row.get("result")}), 1))
            if row.get("machine_id"):
                if row.get("casting_id"):
                    facts.append(Fact(row["casting_id"], "Casting", row["casting_id"], "CAST_ON", row["machine_id"],
                                      "Machine", row["machine"], (), 2))
                else:
                    facts.append(Fact(img, "Image", row.get("caption") or img, "TAKEN_AT", row["machine_id"],
                                      "Machine", row["machine"], (), 1))
                extra_machines.append(row["machine_id"])
            if row.get("procedure_id"):
                facts.append(Fact(row["procedure_id"], "Procedure", row["procedure"], "ILLUSTRATED_BY", img, "Image",
                                  row.get("caption") or img, (("file", row.get("file")),), 1))
                by_label.setdefault("Procedure", [])
                if row["procedure_id"] not in by_label["Procedure"]:
                    by_label["Procedure"].append(row["procedure_id"])
    if by_label.get("Inspection"):
        for row in _run(graph, r, "inspection_context", ids=by_label["Inspection"]):
            props = {"date": row.get("date"), "result": row.get("result"), "inspector": row.get("inspector"),
                     "method": row.get("method"), "notes": row.get("notes")}
            if row.get("casting_id"):
                facts.append(Fact(row["inspection_id"], "Inspection", row["inspection_id"], "INSPECTED", row["casting_id"],
                                  "Casting", row["casting_id"], _props(props), 1))
            if row.get("machine_id"):
                facts.append(Fact(row["casting_id"], "Casting", row["casting_id"], "CAST_ON", row["machine_id"], "Machine",
                                  row["machine"], (), 2))
                extra_machines.append(row["machine_id"])
            for did, dname in zip(row.get("defect_ids") or [], row.get("defects") or []):
                facts.append(Fact(row["inspection_id"], "Inspection", row["inspection_id"], "FOUND", did, "Defect", dname,
                                  _props({"zones": row.get("zones")}), 1))
                extra_defects.append(did)
            for img in row.get("images") or []:
                facts.append(Fact(row["inspection_id"], "Inspection", row["inspection_id"], "CAPTURED", img, "Image", img, (), 1))

    defects = list(dict.fromkeys(by_label.get("Defect", []) + extra_defects))
    machines = list(dict.fromkeys(by_label.get("Machine", []) + extra_machines))

    # ---- knowledge traversals
    if defects:
        facts += _rows_to_facts(_run(graph, r, "defect_diagnostics", ids=defects))
        for row in _run(graph, r, "defect_findings_by_machine", ids=defects, **win):
            facts.append(Fact(row["machine_id"], "Machine", row["machine"], "HAD_FINDINGS", row["defect_id"], "Defect",
                              row["defect"], _props({"findings": row["findings"], "first_seen": row["first_seen"],
                                                     "last_seen": row["last_seen"], "period": a.period}), 2, True))
    if by_label.get("Cause"):
        facts += _rows_to_facts(_run(graph, r, "cause_defects", ids=by_label["Cause"]))
        facts += _rows_to_facts(_run(graph, r, "cause_expansion", ids=by_label["Cause"]))
    if by_label.get("Procedure"):
        facts += _rows_to_facts(_run(graph, r, "procedure_expansion", ids=by_label["Procedure"]))
        facts += _rows_to_facts(_run(graph, r, "procedure_uses", ids=by_label["Procedure"]))
    if by_label.get("ProcessParameter"):
        facts += _rows_to_facts(_run(graph, r, "parameter_context", ids=by_label["ProcessParameter"]))
    if by_label.get("Component"):
        facts += _rows_to_facts(_run(graph, r, "component_context", ids=by_label["Component"]))
        for row in _run(graph, r, "component_missing", ids=by_label["Component"]):
            facts.append(Fact(row["machine_id"], "Machine", row["machine"], "LACKS", row["component_id"], "Component",
                              row["component"], (), 1, True))
    if by_label.get("Part"):
        facts += _rows_to_facts(_run(graph, r, "part_context", ids=by_label["Part"]))
    if by_label.get("Bin"):
        facts += _rows_to_facts(_run(graph, r, "bin_context", ids=by_label["Bin"]))
    if by_label.get("InspectionMethod"):
        facts += _rows_to_facts(_run(graph, r, "method_context", ids=by_label["InspectionMethod"]))

    # ---- plant (simulated) data
    if machines:
        for row in _run(graph, r, "machine_profile", ids=machines):
            if row.get("die_id"):
                facts.append(Fact(row["id"], "Machine", row["name"], "RUNS", row["die_id"], "Die", row["die_id"],
                                  _props({"product": row.get("die_product"), "shots_to_date": row.get("shots_to_date"),
                                          "rated_life_shots": row.get("rated_life_shots"),
                                          "last_maintenance": row.get("die_last_maintenance")}), 1))
        for row in _run(graph, r, "machine_components", ids=machines):
            if not row["equipped"]:
                facts.append(Fact(row["machine_id"], "Machine", row["machine"], "LACKS", row["component_id"], "Component",
                                  row["component"], (), 1, True))
            elif row.get("status") and row["status"] != "ok":
                facts.append(Fact(row["machine_id"], "Machine", row["machine"], "EQUIPPED_WITH", row["component_id"],
                                  "Component", row["component"], _props({"status": row["status"], "note": row.get("note")}), 1))
        for row in _run(graph, r, "machine_findings", ids=machines, **win):
            facts.append(Fact(row["machine_id"], "Machine", row["machine"], "HAD_FINDINGS", row["defect_id"], "Defect",
                              row["defect"], _props({"findings": row["findings"], "first_seen": row["first_seen"],
                                                     "last_seen": row["last_seen"], "period": a.period}), 1, True))
        results: dict[str, dict[str, int]] = {}
        names: dict[str, str] = {}
        for row in _run(graph, r, "machine_inspection_results", ids=machines, **win):
            results.setdefault(row["machine_id"], {})[row["result"]] = row["inspections"]
            names[row["machine_id"]] = row["machine"]
        for mid, counts in results.items():
            facts.append(Fact(mid, "Machine", names[mid], "INSPECTION_RESULTS", mid, "Machine", names[mid],
                              _props({**counts, "period": a.period}), 1, True))
        for row in _run(graph, r, "machine_recent_findings", ids=machines, defect_ids=defects or None, limit=4, **win):
            facts.append(Fact(row["inspection_id"], "Inspection", row["inspection_id"], "FINDING", row["defect_id"], "Defect",
                              row["defect"], _props({"date": row["date"], "machine": row["machine_id"], "zone": row.get("zone"),
                                                     "severity": row.get("severity"), "result": row.get("result"),
                                                     "image": row.get("image_id"), "bbox": row.get("bbox"),
                                                     "notes": row.get("notes")}), 2))
        if defects:
            for row in _run(graph, r, "machine_suspect_causes", machine_ids=machines, defect_ids=defects):
                state = STATUS_TEXT.get(row["status"], f"is {row['status']}")
                why = (f"{row['component']} {state}: {row.get('note') or ''}".strip(": ")
                       if row["equipped"] else f"{row['machine_id']} has no {row['component']}")
                facts.append(Fact(row["machine_id"], "Machine", row["machine"], "SUSPECT_CAUSE", row["cause_id"], "Cause",
                                  row["cause"], _props({"for_defect": row["defect"], "because": why}), 1, True))
            for row in _run(graph, r, "machine_repair_parts", machine_ids=machines, defect_ids=defects):
                facts.append(Fact(row["machine_id"], "Machine", row["machine"], "REPAIR_NEEDS_PART", row["part_id"],
                                  "Part", row["part"],
                                  _props({"for_component": f"{row['component']} (status on this machine: {row['status']})",
                                          "procedure": row["procedure"], "when": row.get("note"),
                                          "qty_needed": row.get("qty_needed"), "qty_on_hand": row.get("qty_on_hand"),
                                          "stock_status": stock_status(row.get("qty_on_hand"), row.get("reorder_level"),
                                                                       row.get("qty_needed")) or "NOT STOCKED",
                                          "bin": row.get("bin"),
                                          "lead_time_days": row.get("lead_time_days")}), 1, True))
            for row in _run(graph, r, "machine_procedure_readiness", machine_ids=machines, defect_ids=defects):
                state = row["status"] if row["equipped"] else "not installed"
                facts.append(Fact(row["procedure_id"], "Procedure", row["procedure"], "NEEDS_EQUIPMENT", row["component_id"],
                                  "Component", row["component"], _props({"on_machine": row["machine_id"], "state": state}), 2, True))
    if by_label.get("Die"):
        for row in _run(graph, r, "die_context", ids=by_label["Die"]):
            if row.get("machine_id"):
                facts.append(Fact(row["machine_id"], "Machine", row["machine"], "RUNS", row["die_id"], "Die", row["die_id"],
                                  _props({"product": row.get("product"), "shots_to_date": row.get("shots_to_date"),
                                          "rated_life_shots": row.get("rated_life_shots"),
                                          "last_maintenance": row.get("last_maintenance")}), 1))
        for row in _run(graph, r, "die_findings", ids=by_label["Die"], **win):
            facts.append(Fact(row["die_id"], "Die", row["die_id"], "HAD_FINDINGS", row["defect_id"], "Defect", row["defect"],
                              _props({"findings": row["findings"], "first_seen": row["first_seen"],
                                      "last_seen": row["last_seen"], "period": a.period}), 1, True))

    # ---- plant-wide aggregations for "which / how many / most" questions (or nothing linked)
    if (a.wants_stats or not seeds) and not defects and not machines:
        for row in _run(graph, r, "plant_defect_totals", **win):
            facts.append(Fact("PLANT", "Plant", "Whole plant (all machines)", "HAD_FINDINGS", row["defect_id"], "Defect",
                              row["defect"], _props({"findings": row["findings"], "period": a.period}), 1, True))
        for row in _run(graph, r, "plant_machine_totals", **win):
            facts.append(Fact(row["machine_id"], "Machine", row["machine"], "TOTAL_FINDINGS", row["machine_id"], "Machine",
                              row["machine"], _props({"findings": row["findings"], "period": a.period}), 1, True))
        for row in _run(graph, r, "plant_defect_counts", **win):
            facts.append(Fact(row["machine_id"], "Machine", row["machine"], "HAD_FINDINGS", row["defect_id"], "Defect",
                              row["defect"], _props({"findings": row["findings"], "period": a.period}), 2, True))
        results = {}
        names = {}
        for row in _run(graph, r, "plant_inspection_results", **win):
            results.setdefault(row["machine_id"], {})[row["result"]] = row["inspections"]
            names[row["machine_id"]] = row["machine"]
        for mid, counts in results.items():
            facts.append(Fact(mid, "Machine", names[mid], "INSPECTION_RESULTS", mid, "Machine", names[mid],
                              _props({**counts, "period": a.period}), 1, True))
    if "stock" in a.intents and (a.wants_stats or not seeds or "reorder" in a.question.lower()):
        facts += _rows_to_facts(_run(graph, r, "parts_below_reorder"))
    return facts


# ----------------------------------------------------------------------------- the three modes
_EMBED_CACHE: dict[tuple[str, str], list[float]] = {}


def vector_search(graph, r: Retrieval, embedder, settings, question: str) -> list[Chunk]:
    _, query_prefix = settings.embed_prefixes
    t = time.perf_counter()
    key = (settings.embed_model, query_prefix + question)
    if key not in _EMBED_CACHE:          # the same question is embedded once, not once per mode
        _EMBED_CACHE[key] = embedder.embed(settings.embed_model, [query_prefix + question])[0]
    vec = _EMBED_CACHE[key]
    r.timings["embed_s"] = round(time.perf_counter() - t, 3)
    r.queries.append(("vector_chunks", {"k": settings.top_k_chunks, "embedding": f"<{len(vec)} numbers>"}))
    rows = graph.read(q("vector_chunks"), k=settings.top_k_chunks, embedding=vec)
    return [Chunk(x["id"], x["text"], x["doc_id"], x["doc_title"], x["doc_kind"], round(x["score"], 4)) for x in rows]


def retrieve(graph, mode: str, question: str, settings, embedder=None) -> Retrieval:
    if mode not in ("vector", "kg", "graph"):
        raise ValueError("mode must be vector, kg or graph")
    r = Retrieval(mode=mode, question=question)
    t0 = time.perf_counter()

    if mode in ("kg", "graph"):
        t = time.perf_counter()
        r.analysis = analyse_question(graph, question)
        r.timings["linking_s"] = round(time.perf_counter() - t, 3)
    if mode in ("vector", "graph"):
        if embedder is None:
            raise ValueError(f"mode {mode} needs the embedding model (Ollama)")
        r.chunks = vector_search(graph, r, embedder, settings, question)

    if mode == "kg":
        r.seeds = list(r.analysis.entities)
        facts = graph_facts(graph, r, r.analysis, r.seeds)
        r.facts = rank_facts(facts, r.analysis, settings.max_facts)
    elif mode == "graph":
        # bridge: chunks -> MENTIONS / ABOUT / DESCRIBES -> entities
        rows = _run(graph, r, "chunk_entities", ids=[c.id for c in r.chunks])
        chunk_score = {c.id: c.score for c in r.chunks}
        weight: Counter = Counter()
        info: dict[str, LinkedEntity] = {}
        for row in rows:
            if row["label"] in ("Source", "Document", "Chunk"):
                continue
            weight[row["id"]] += chunk_score.get(row["chunk_id"], 0) * min(int(row.get("count") or 1), 3)
            info[row["id"]] = LinkedEntity(row["id"], row["label"], row["name"], "chunk", 0.0)
        question_seeds = list(r.analysis.entities)
        taken = {e.id for e in question_seeds}
        candidates = [eid for eid, _ in weight.most_common() if eid not in taken]
        q_defects = [e.id for e in question_seeds if e.label == "Defect"]
        if q_defects and candidates:
            # keep the text-found entities that the graph places close to the question's defect
            near = {row["id"] for row in _run(graph, r, "text_entities_near_question",
                                              defect_ids=q_defects, ids=candidates)}
            candidates = [eid for eid in candidates if eid in near]
        chunk_seeds = []
        for eid in candidates[:4]:
            e = info[eid]
            e.score = round(weight[eid], 3)
            chunk_seeds.append(e)
        r.seeds = question_seeds + chunk_seeds
        # Facts about the entities named in the question come first, with the same budget as KG-RAG.
        # The graph neighbourhood of the entities found through the text is added after them: it gets
        # the room that is left, and at least a third of the budget, so GraphRAG always adds something.
        budget = settings.max_facts
        extra = budget // 3
        ranked_q = rank_facts(graph_facts(graph, r, r.analysis, question_seeds), r.analysis, budget)
        ranked_c = rank_facts(graph_facts(graph, r, r.analysis, chunk_seeds), r.analysis, budget) if chunk_seeds else []
        taken_keys = {f.key for f in ranked_q}
        ranked_c = [f for f in ranked_c if f.key not in taken_keys]
        r.facts = ranked_q + ranked_c[:max(extra, budget - len(ranked_q))]
    r.timings["retrieval_s"] = round(time.perf_counter() - t0, 3)
    return r
