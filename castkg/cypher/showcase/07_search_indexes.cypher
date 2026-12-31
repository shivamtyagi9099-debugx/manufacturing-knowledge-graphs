// Showcase 7 - the search indexes behind the three RAG modes.

// Full-text (Lucene) index with a typo; ~ makes a term fuzzy (edit distance).
CALL db.index.fulltext.queryNodes('entity_search', 'porosty~')
YIELD node, score
RETURN labels(node)[0] AS label, node.name AS name, score;

// Full-text keyword search over the text chunks (Boolean query).
CALL db.index.fulltext.queryNodes('chunk_text', 'heater AND element')
YIELD node, score
RETURN node.id AS chunk, score, left(node.text, 120) AS text;

// Vector index (HNSW) used directly from Cypher: the 5 chunks most similar to one chunk.
MATCH (c:Chunk {id: 'DOC-NOTE-COLD-SHUT#01'})
CALL db.index.vector.queryNodes('chunk_embedding', 5, c.embedding)
YIELD node, score
RETURN node.id AS chunk, round(score, 4) AS similarity, left(node.text, 100) AS text;

// The GraphRAG bridge: which graph entities does a chunk mention?
MATCH p = (:Chunk {id: 'DOC-LOG-2026#04'})-[:MENTIONS]->()
RETURN p;

// Text layer structure: document -> chunks -> next chunk (reading order).
MATCH p = (:Document {id: 'DOC-NOTE-GAS-POROSITY'})-[:HAS_CHUNK]->(c:Chunk)
OPTIONAL MATCH q = (c)-[:NEXT]->(:Chunk)
RETURN p, q;

// Saved question/answer runs and their evidence (python -m castkg ask ... --save).
MATCH p = (:QARun)-[:EVIDENCE]->()
RETURN p
LIMIT 100;
