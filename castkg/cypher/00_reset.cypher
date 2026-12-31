// 00_reset.cypher - wipe the project graph so it can be rebuilt from the CSV files.
// Only use this on the database that belongs to this project.
// (Constraints and indexes are kept; the vector index is dropped because its
//  dimension depends on the embedding model.)

MATCH (n)
DETACH DELETE n;

DROP INDEX chunk_embedding IF EXISTS;
