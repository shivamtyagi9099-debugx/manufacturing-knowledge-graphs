// Showcase 8 - how Neo4j executes queries. PROFILE runs the query and shows the plan
// with "db hits"; EXPLAIN shows the plan without running it.

// Index seek: the uniqueness constraint on Defect.id created an index (NodeUniqueIndexSeek).
PROFILE MATCH (d:Defect {id: 'DEF-COLD-SHUT'})
RETURN d.name;

// No index on Defect.name: label scan + filter (NodeByLabelScan, Filter). Compare the db hits.
PROFILE MATCH (d:Defect)
WHERE d.name = 'Cold shut'
RETURN d.id;

// Range index on Inspection.date used for a date range (NodeIndexSeekByRange).
// The planner is cost-based: if it estimates that the range covers most of the 420
// inspections, it may choose NodeByLabelScan + Filter instead. PROFILE shows its choice.
PROFILE MATCH (i:Inspection)
WHERE i.date >= date('2026-10-01') AND i.date <= date('2026-10-31')
RETURN count(i);

// Multi-hop traversal: one index seek, then Expand(All) steps that follow stored
// relationship pointers (index-free adjacency) instead of join operators.
PROFILE MATCH (d:Defect {id: 'DEF-COLD-SHUT'})-[:CAUSED_BY]->(c:Cause)-[:CORRECTED_BY]->(p:Procedure)
              -[:REQUIRES]->(pt:Part)-[:STOCKED_IN]->(b:Bin)
RETURN c.name, p.name, pt.id, b.id;

// Plan only.
EXPLAIN MATCH (m:Machine)<-[:CAST_ON]-(:Casting)<-[:INSPECTED]-(i:Inspection)-[:FOUND]->(d:Defect)
RETURN m.id, d.name, count(*);
