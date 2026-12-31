"""Build and inspect the small body-panel graph using parameterized Cypher."""
from collections import Counter
import hashlib
import json
from pathlib import Path

from .config import PROJECT_ROOT

DATA = PROJECT_ROOT / "data"
LABELS = {"ObjectType", "Defect", "RepairStep", "Part", "InventoryRecord", "Document", "Chunk", "Source", "Image"}
TYPES = {"CAN_HAVE", "HAS_REPAIR_STEP", "MAY_REQUIRE", "HAS_INVENTORY", "ABOUT", "CITES", "CITED_IN", "HAS_CHUNK", "MENTIONS", "NEXT", "SHOWS"}


def dataset():
    data = json.loads((DATA / "graph.json").read_text())
    nodes = data["nodes"]
    ids = [n["id"] for n in nodes]
    if len(set(ids)) != len(ids) or any(n["label"] not in LABELS for n in nodes):
        raise ValueError("Graph source has duplicate IDs or unsupported labels.")
    if any(n["properties"]["id"] != n["id"] for n in nodes):
        raise ValueError("Node ID and properties disagree.")
    for r in data["relationships"]:
        if r["type"] not in TYPES or r["start"] not in ids or r["end"] not in ids:
            raise ValueError("Graph source has an invalid relationship.")
    triples = [(r["start"], r["type"], r["end"]) for r in data["relationships"]]
    if len(triples) != len(set(triples)):
        raise ValueError("Duplicate source relationships.")
    for n in nodes:
        if n["label"] in {"Image", "Document"} and not (DATA / n["properties"]["file"]).is_file():
            raise ValueError(f"Missing example file for {n['id']}.")
    return data


def source_signature(settings):
    return hashlib.sha256((DATA / "graph.json").read_bytes() +
                          f"{settings.embed_model}:{settings.embed_dim}:panel-v1".encode()).hexdigest()


def stats(graph):
    return (graph.read("MATCH (n) UNWIND labels(n) AS label RETURN label, count(*) AS count ORDER BY label"),
            graph.read("MATCH ()-[r]->() RETURN type(r) AS type, count(*) AS count ORDER BY type"))


def validate(graph, *, embeddings=True, log=print):
    source = dataset()
    actual = graph.read("MATCH (n) RETURN n.id AS id, labels(n) AS labels, properties(n) AS props")
    expected = {n["id"]:n for n in source["nodes"]}
    errors = []
    if len(actual) != len(expected) or {r["id"] for r in actual} != set(expected):
        errors.append("Node IDs/count do not match the body-panel source.")
    for row in actual:
        n = expected.get(row["id"])
        if n and (row["labels"] != [n["label"]] or any(row["props"].get(k) != v for k,v in n["properties"].items())):
            errors.append(f"Node properties differ: {row['id']}")
    edges = graph.read("MATCH (a)-[r]->(b) RETURN a.id AS start, type(r) AS type, b.id AS end, properties(r) AS properties")
    canonical = lambda r: (r["start"],r["type"],r["end"],json.dumps(r["properties"],sort_keys=True))
    if Counter(map(canonical,edges)) != Counter(map(canonical,source["relationships"])):
        errors.append("Relationships/properties do not match the source.")
    if embeddings:
        missing = graph.read("MATCH (c:Chunk) WHERE c.embedding IS NULL OR size(c.embedding) <> $dim RETURN c.id AS id", dim=768)
        if missing: errors.append(f"Missing/invalid embeddings: {len(missing)} chunks.")
    for error in errors: log("  FAIL  " + error)
    if not errors:
        log(f"  ok    {len(expected)} nodes, {len(edges)} relationships; all source properties match")
        log("  ok    normal has no repair steps or parts; all image/document files exist")
        if embeddings: log("  ok    all seven text chunks have 768-dimensional embeddings")
    return errors


def build(graph, settings, client=None, *, log=print):
    source = dataset()
    for label in sorted(LABELS):
        graph.schema(f"CREATE CONSTRAINT panel_{label.lower()}_id IF NOT EXISTS FOR (n:{label}) REQUIRE n.id IS UNIQUE")
    for label in sorted(LABELS):
        rows = [n for n in source["nodes"] if n["label"] == label]
        if label == "Chunk":
            graph.write("UNWIND $rows AS row MATCH (c:Chunk {id:row.id}) WHERE c.text <> row.properties.text REMOVE c.embedding, c.embed_model", rows=rows)
        graph.write(f"UNWIND $rows AS row MERGE (n:{label} {{id:row.id}}) SET n += row.properties", rows=rows)
    for kind in sorted(TYPES):
        rows = [r for r in source["relationships"] if r["type"] == kind]
        graph.write(f"UNWIND $rows AS row MATCH (a {{id:row.start}}), (b {{id:row.end}}) MERGE (a)-[r:{kind}]->(b) SET r += row.properties", rows=rows)
    graph.schema("CREATE FULLTEXT INDEX entity_search IF NOT EXISTS FOR (n:Defect|Part|RepairStep) ON EACH [n.name, n.id]")
    graph.schema("CREATE FULLTEXT INDEX chunk_text IF NOT EXISTS FOR (c:Chunk) ON EACH [c.text]")
    graph.schema("CREATE VECTOR INDEX chunk_embedding IF NOT EXISTS FOR (c:Chunk) ON c.embedding OPTIONS {indexConfig: {`vector.dimensions`: 768, `vector.similarity_function`: 'cosine'}}")
    if client:
        todo = graph.read("MATCH (c:Chunk) WHERE c.embedding IS NULL OR c.embed_model <> $model RETURN c.id AS id, c.text AS text ORDER BY c.id", model=settings.embed_model)
        if todo:
            prefix,_ = settings.embed_prefixes
            vectors = client.embed(settings.embed_model,[prefix+r["text"] for r in todo])
            if len(vectors) != len(todo) or any(len(v)!=settings.embed_dim for v in vectors):
                raise ValueError("Embedding model returned an unexpected vector size.")
            graph.write("UNWIND $rows AS row MATCH (c:Chunk {id:row.id}) SET c.embedding=row.embedding, c.embed_model=$model", rows=[{"id":r["id"],"embedding":v} for r,v in zip(todo,vectors)],model=settings.embed_model)
            log(f"Embedded {len(todo)} body-panel passages.")
    graph.schema("CALL db.awaitIndexes(180)")
    return not validate(graph,embeddings=client is not None,log=log)
