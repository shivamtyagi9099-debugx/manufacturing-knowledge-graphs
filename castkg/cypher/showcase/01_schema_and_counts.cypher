// Showcase 1 - what is in the database? Run each statement in Neo4j Browser (http://localhost:7474).

// The meta-graph: every label and relationship type and how they connect.
CALL db.schema.visualization();

// How many nodes of each type?
MATCH (n)
RETURN labels(n)[0] AS label, count(*) AS nodes
ORDER BY nodes DESC;

// How many relationships of each type?
MATCH ()-[r]->()
RETURN type(r) AS relationship, count(*) AS relationships
ORDER BY relationships DESC;

// The schema rules the database enforces, and its indexes.
SHOW CONSTRAINTS;

SHOW INDEXES;

// The knowledge layer only (the curated domain knowledge).
MATCH p = (:Defect)-[:CAUSED_BY]->(:Cause)-[:CORRECTED_BY]->(:Procedure)
RETURN p
LIMIT 150;
