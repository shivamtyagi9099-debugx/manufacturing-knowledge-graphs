"""Three small, visible retrieval paths for the same body-panel question."""
from dataclasses import dataclass, field
import re


ALIASES = {
    "normal": r"\b(normal|undamaged|no defect|no damage)\b",
    "scratch": r"\b(scratch|scratches|scratched)\b",
    "dent": r"\b(dent|dents|dented|paintless)\b",
    "rust": r"\b(rust|rusty|rusted|corrosion|corroded)\b",
}
PART_PATTERN = re.compile(r"\bSIM-(?:SCR|DEN|RUS)-\d{3}\b", re.I)


@dataclass
class Evidence:
    mode: str
    question: str
    facts: list[str] = field(default_factory=list)
    chunks: list[dict] = field(default_factory=list)
    ids: list[str] = field(default_factory=list)

    def context(self):
        facts = [f"[F{i}] {text}" for i,text in enumerate(self.facts,1)]
        chunks = [f"[C{i}] {c['title']}: {c['text']}" for i,c in enumerate(self.chunks,1)]
        blocks = []
        if facts:
            blocks.append("GRAPH FACTS FROM NEO4J:\n" + "\n".join(facts))
        if chunks:
            blocks.append("TEXT PASSAGES FROM STUDY NOTES:\n" + "\n".join(chunks))
        return "\n\n".join(blocks)


def analyse(question):
    classes = [name for name,pattern in ALIASES.items() if re.search(pattern,question,re.I)]
    parts = list(dict.fromkeys(p.upper() for p in PART_PATTERN.findall(question)))
    return classes,parts


def graph_facts(graph, question, ids, part_ids):
    facts = []
    stock_only = bool(re.search(r"\b(stock|inventory|price|cost|quantity|available|availability)\b", question,re.I)) and not re.search(r"\b(how|fix|steps|instructions|procedure)\b",question,re.I)
    defects = graph.read("MATCH (d:Defect) WHERE d.id IN $ids RETURN d.id AS id, d.class_name AS class_name, d.name AS name, d.description AS description ORDER BY d.class_name",ids=ids)
    for d in defects:
        facts.append(f"{d['id']}: {d['name']}. {d['description']}")
    if not stock_only:
        rows = graph.read("MATCH (d:Defect)-[r:HAS_REPAIR_STEP]->(s:RepairStep) WHERE d.id IN $ids RETURN d.class_name AS defect, r.position AS position, s.instruction AS instruction, s.id AS id ORDER BY defect, position",ids=ids)
        facts += [f"{r['defect']} repair step {r['position']} ({r['id']}): {r['instruction']}" for r in rows]
    rows = graph.read("MATCH (d:Defect)-[:MAY_REQUIRE]->(p:Part)-[:HAS_INVENTORY]->(i:InventoryRecord) WHERE d.id IN $ids AND (size($parts)=0 OR p.id IN $parts) RETURN d.class_name AS defect, p.id AS id, p.name AS name, i.fake_stock_quantity AS quantity, i.availability_status AS status, i.mock_price AS price, i.currency AS currency, i.last_updated AS updated ORDER BY id",ids=ids,parts=part_ids)
    facts += [f"{r['defect']}: {r['id']} {r['name']}; stock={r['status']}; quantity={r['quantity']}; mock price={r['currency']} {r['price']:g}; inventory date={r['updated']}. Simulated inventory." for r in rows]
    if re.search(r"\b(image|photo|picture)\b|IMG-",question,re.I):
        images = graph.read("MATCH (i:Image)-[:SHOWS]->(d:Defect) WHERE d.id IN $ids RETURN i.id AS id, d.class_name AS defect, i.file AS file, i.annotation_method AS method ORDER BY id",ids=ids)
        facts += [f"{i['id']} is a stored {i['defect']} example: {i['file']}. {i['method']}." for i in images]
    return facts


def retrieve(graph, question, mode, settings, client=None):
    if mode not in {"kg","vector","graph"}: raise ValueError("Unsupported retrieval mode")
    result = Evidence(mode,question)
    classes,part_ids = analyse(question)
    explicit = ["DEF-"+c.upper() for c in classes]
    if part_ids:
        explicit += [r["id"] for r in graph.read("MATCH (d:Defect)-[:MAY_REQUIRE]->(p:Part) WHERE p.id IN $ids RETURN DISTINCT d.id AS id",ids=part_ids)]
    if mode in {"vector","graph"}:
        if client is None: raise ValueError("Vector retrieval needs the embedding model.")
        _,prefix = settings.embed_prefixes
        vector = client.embed(settings.embed_model,[prefix+question])[0]
        result.chunks = graph.read("CALL db.index.vector.queryNodes('chunk_embedding',$k,$vector) YIELD node,score RETURN node.id AS id,node.text AS text,node.doc_title AS title,score ORDER BY score DESC",k=settings.top_k_chunks,vector=vector)
    if mode in {"kg","graph"}:
        seeds = list(explicit)
        if mode == "graph" and not seeds:
            seeds += [r["id"] for r in graph.read("MATCH (c:Chunk)-[:MENTIONS]->(d:Defect) WHERE c.id IN $chunks RETURN DISTINCT d.id AS id",chunks=[c["id"] for c in result.chunks])]
        if not seeds and re.search(r"\b(list|supported|classes|inventory|stock|parts|prices)\b",question,re.I):
            seeds = ["DEF-NORMAL","DEF-SCRATCH","DEF-DENT","DEF-RUST"]
        result.ids = list(dict.fromkeys(seeds))
        result.facts = graph_facts(graph,question,result.ids,part_ids)[:settings.max_facts]
    return result


def answer(evidence, client, settings):
    if not evidence.facts and not evidence.chunks:
        return "The retrieved evidence does not answer this question.", {}
    system = ("You are PanelKG, a study assistant for car body-panel defects. "
              "Answer using ONLY the numbered evidence and cite its [F#] or [C#] IDs. "
              "GRAPH FACTS [F#] are authoritative for stock quantities and mock prices. "
              "When a graph fact supplies a requested value, report that value even if the TEXT PASSAGES omit it. "
              "TEXT PASSAGES [C#] supply supplementary repair guidance. "
              "If neither facts nor passages supply the requested information, say the evidence is insufficient. "
              "Copy part IDs, quantities, statuses, prices, and repair order exactly. "
              "Inventory is simulated. Image labels are stored annotations, not new image inference. "
              "Keep the answer under 120 words.")
    return client.chat(settings.llm_model,system,f"Question: {evidence.question}\n\nEvidence:\n{evidence.context()}",num_ctx=settings.llm_num_ctx)


def evidence_query(evidence):
    # Every value is derived from fixed IDs, not arbitrary user-entered Cypher.
    ids = [i for i in evidence.ids if re.fullmatch(r"DEF-(NORMAL|SCRATCH|DENT|RUST)",i)]
    if ids == ["DEF-NORMAL"]:
        return "MATCH p=(:ObjectType)-[:CAN_HAVE]->(:Defect {id:'DEF-NORMAL'}) RETURN p"
    values = ", ".join("'"+i+"'" for i in ids)
    return (f"MATCH p=(d:Defect)-[:HAS_REPAIR_STEP|MAY_REQUIRE|HAS_INVENTORY*1..2]->(n) "
            f"WHERE d.id IN [{values}] RETURN p") if ids else "MATCH (d:Defect) RETURN d"


def answer_warnings(text):
    """Flag two observed presentation errors; this is not a semantic grader."""
    warnings = []
    if re.search(r"\bquantity\s*[:=]\s*(?:out[_ ]of[_ ]stock|in[_ ]stock|low[_ ]stock)\b", text, re.I):
        warnings.append("The model wrote a stock status as a quantity. Use the numeric quantity in the graph facts above.")
    refusal = re.search(r"\b(cannot answer|evidence is insufficient|insufficient evidence)\b",text,re.I)
    if not refusal and not re.search(r"\[(?:F|C)\d+\]", text):
        warnings.append("The model omitted evidence citations. Check its claims against the numbered evidence above.")
    return warnings
