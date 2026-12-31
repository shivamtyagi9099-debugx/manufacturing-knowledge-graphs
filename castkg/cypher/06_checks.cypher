// 06_checks.cypher - data-quality checks run after loading (python -m castkg validate).
// Every check returns the rows that VIOLATE the rule, so 0 rows = pass.
// Community Edition has no existence constraints, so these checks play that role.

// name: defects_without_causes
MATCH (d:Defect)
OPTIONAL MATCH (d)-[r:CAUSED_BY]->(:Cause)
WITH d, count(r) AS n
WHERE n = 0
RETURN d.id AS id, d.name AS name;

// name: causes_without_fix
MATCH (c:Cause)
OPTIONAL MATCH (c)-[r:CORRECTED_BY]->(:Procedure)
WITH c, count(r) AS n
WHERE n = 0
RETURN c.id AS id, c.name AS name;

// name: causes_without_defect
MATCH (c:Cause)
OPTIONAL MATCH (:Defect)-[r:CAUSED_BY]->(c)
WITH c, count(r) AS n
WHERE n = 0
RETURN c.id AS id, c.name AS name;

// name: knowledge_facts_without_source
MATCH (a)-[r]->(b)
WHERE type(r) IN ['CAUSED_BY', 'VARIANT_OF', 'INVOLVES', 'ORIGINATES_IN', 'CORRECTED_BY', 'REPAIRED_BY', 'DETECTED_BY']
  AND (r.src IS NULL OR size(r.src) = 0)
RETURN a.id AS from_id, type(r) AS rel, b.id AS to_id;

// name: unknown_source_ids
MATCH ()-[r]->()
WHERE r.src IS NOT NULL
UNWIND r.src AS sid
WITH DISTINCT sid
OPTIONAL MATCH (s:Source {id: sid})
WITH sid, s
WHERE s IS NULL
RETURN sid AS source_id;

// name: parts_without_stock
MATCH (p:Part)
OPTIONAL MATCH (p)-[s:STOCKED_IN]->(:Bin)
WITH p, count(s) AS n
WHERE n = 0
RETURN p.id AS id, p.name AS name;

// name: inspections_without_casting
MATCH (i:Inspection)
OPTIONAL MATCH (i)-[r:INSPECTED]->(:Casting)
WITH i, count(r) AS n
WHERE n = 0
RETURN i.id AS id;

// name: findings_without_image
MATCH (i:Inspection)-[f:FOUND]->(d:Defect)
OPTIONAL MATCH (i)-[:CAPTURED]->(img:Image)-[:SHOWS]->(d)
WITH i, d, count(img) AS n
WHERE n = 0
RETURN i.id AS inspection_id, d.id AS defect_id;

// name: orphan_nodes
MATCH (n)
WHERE NOT n:QARun
OPTIONAL MATCH (n)-[r]-()
WITH n, count(r) AS degree
WHERE degree = 0
RETURN labels(n)[0] AS label, n.id AS id;

// name: chunks_without_embedding
MATCH (c:Chunk)
WHERE c.embedding IS NULL
RETURN c.id AS id;

// name: count_nodes
MATCH (n)
RETURN labels(n)[0] AS label, count(*) AS count
ORDER BY count DESC;

// name: count_relationships
MATCH ()-[r]->()
RETURN type(r) AS type, count(*) AS count
ORDER BY count DESC;
