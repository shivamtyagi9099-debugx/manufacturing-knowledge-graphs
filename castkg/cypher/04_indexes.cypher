// 04_indexes.cypher - search indexes used by the retrieval pipelines.
//
// 1. FULL-TEXT index (Apache Lucene inside Neo4j) over entity names and aliases.
//    KG-RAG uses it for entity linking: it finds "cold shuts", "cold lap" or the
//    typo "porosty~" and returns the matching Defect/Cause/Part... nodes with a score.
// 2. FULL-TEXT index over chunk text (keyword search demo).
// 3. VECTOR index (HNSW, approximate nearest neighbours) over chunk embeddings.
//    Vector RAG and GraphRAG use it for semantic search. The dimension must match
//    the embedding model (nomic-embed-text = 768). The Python runner replaces 768
//    with EMBED_DIM from .env if you use another model.
// 4. RANGE indexes on dates, used by "in October 2026" style filters.

CREATE FULLTEXT INDEX entity_search IF NOT EXISTS
FOR (n:Defect|Cause|ProcessParameter|Procedure|InspectionMethod|Component|Part|Machine|Die|Bin)
ON EACH [n.search_text];

CREATE FULLTEXT INDEX chunk_text IF NOT EXISTS
FOR (c:Chunk)
ON EACH [c.text];

CREATE VECTOR INDEX chunk_embedding IF NOT EXISTS
FOR (c:Chunk) ON (c.embedding)
OPTIONS {indexConfig: {`vector.dimensions`: 768, `vector.similarity_function`: 'cosine'}};

CREATE INDEX inspection_date IF NOT EXISTS FOR (i:Inspection) ON (i.date);

CREATE INDEX casting_date IF NOT EXISTS FOR (c:Casting) ON (c.cast_date);

CREATE INDEX image_kind IF NOT EXISTS FOR (img:Image) ON (img.kind);
