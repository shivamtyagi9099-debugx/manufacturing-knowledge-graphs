// 05_text_layer.cypher - statements used by `python -m castkg build` to add the
// TEXT layer: documents are split into chunks, chunks are linked to the entities
// they mention, and each chunk gets an embedding vector.
//
// Each statement has a name (// name: ...) so the Python code can call it.
// __LABEL__ is replaced by Python with one label from a fixed allow-list
// (labels cannot be query parameters in Cypher).

// name: entity_dictionary
// All entities that can be mentioned in text, with their names and aliases.
MATCH (n)
WHERE n:Defect OR n:Cause OR n:ProcessParameter OR n:Procedure OR n:InspectionMethod
   OR n:Component OR n:Part OR n:Machine OR n:Die
RETURN n.id AS id, labels(n)[0] AS label, n.name AS name, coalesce(n.aliases, []) AS aliases
ORDER BY id;

// name: list_documents
MATCH (d:Document)
RETURN d.id AS id, d.title AS title, d.kind AS kind, d.file AS file
ORDER BY id;

// name: delete_chunks
MATCH (c:Chunk)
DETACH DELETE c;

// name: create_chunks
UNWIND $rows AS row
MATCH (d:Document {id: row.doc_id})
MERGE (c:Chunk {id: row.id})
SET c.name = row.id,
    c.text = row.text,
    c.seq = row.seq,
    c.doc_title = d.title
MERGE (d)-[:HAS_CHUNK]->(c);

// name: link_next_chunks
UNWIND $pairs AS pair
MATCH (a:Chunk {id: pair.a})
MATCH (b:Chunk {id: pair.b})
MERGE (a)-[:NEXT]->(b);

// name: create_mentions
UNWIND $rows AS row
MATCH (c:Chunk {id: row.chunk_id})
MATCH (e:__LABEL__ {id: row.entity_id})
MERGE (c)-[m:MENTIONS]->(e)
SET m.count = row.count;

// name: chunks_to_embed
MATCH (d:Document)-[:HAS_CHUNK]->(c:Chunk)
WHERE c.embedding IS NULL OR c.embed_model IS NULL OR c.embed_model <> $model
RETURN c.id AS id, c.text AS text, d.title AS title
ORDER BY id;

// name: set_embeddings
UNWIND $rows AS row
MATCH (c:Chunk {id: row.id})
SET c.embedding = row.embedding,
    c.embed_model = $model;
