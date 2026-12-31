// Showcase 2 - multi-hop traversals over the knowledge graph.

// The full diagnostic path of one defect, drawn as a graph:
// Defect -> Cause -> Procedure -> Part -> Bin
MATCH p = (d:Defect {id: 'DEF-COLD-SHUT'})-[:CAUSED_BY]->(:Cause)-[:CORRECTED_BY]->(:Procedure)
          -[:REQUIRES]->(:Part)-[:STOCKED_IN]->(:Bin)
RETURN p;

// The same path as a table (this is what the SQL demo needs 7 JOINs for).
MATCH (d:Defect {id: 'DEF-COLD-SHUT'})-[:CAUSED_BY]->(c:Cause)-[:CORRECTED_BY]->(p:Procedure)
      -[rq:REQUIRES]->(pt:Part)-[s:STOCKED_IN]->(b:Bin)
RETURN c.name AS cause, p.name AS procedure, pt.id AS part, rq.qty AS needed,
       s.qty_on_hand AS on_hand, b.id AS bin
ORDER BY cause, procedure;

// Causes shared by several defects: the most "central" root causes.
MATCH (d:Defect)-[:CAUSED_BY]->(c:Cause)
RETURN c.name AS cause, count(d) AS defects, collect(d.name) AS defect_names
ORDER BY defects DESC
LIMIT 10;

// Which defects share a cause with blisters? (two hops: out and back in)
// Within one pattern Neo4j never uses the same relationship twice, so `other` cannot be
// the blister itself through the same CAUSED_BY; the WHERE makes that explicit.
MATCH (b:Defect {id: 'DEF-BLISTER'})-[:CAUSED_BY]->(c:Cause)<-[:CAUSED_BY]-(other:Defect)
WHERE other <> b
RETURN other.name AS defect, collect(c.name) AS shared_causes
ORDER BY size(shared_causes) DESC;

// Variable-length traversal: everything within 1 to 4 hops of a defect.
MATCH p = (:Defect {id: 'DEF-BLISTER'})-[:CAUSED_BY|VARIANT_OF|CORRECTED_BY|REQUIRES|STOCKED_IN*1..4]->(x)
RETURN p
LIMIT 200;

// Shortest path between a defect and a warehouse bin (any relationship, any direction).
// The comma makes a cartesian product, which is harmless here: each side is one node found
// through the uniqueness index, so the product has exactly 1 x 1 rows.
MATCH (d:Defect {id: 'DEF-COLD-SHUT'}), (b:Bin {id: 'WH1-B-03'})
MATCH p = shortestPath((d)-[*..6]-(b))
RETURN p;

// Process parameters to check when two defects appear together (intersection of two traversals).
MATCH (:Defect {id: 'DEF-COLD-SHUT'})-[:CAUSED_BY]->(:Cause)-[:INVOLVES]->(p:ProcessParameter)
MATCH (:Defect {id: 'DEF-FLOW-MARKS'})-[:CAUSED_BY]->(:Cause)-[:INVOLVES]->(p)
RETURN DISTINCT p.name AS parameter, p.unit AS unit;
