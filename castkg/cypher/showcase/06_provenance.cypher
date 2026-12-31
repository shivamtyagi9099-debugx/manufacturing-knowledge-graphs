// Showcase 6 - provenance: every knowledge fact records where it came from.

// All facts about cold shuts, with the source and the place in the source.
MATCH (d:Defect {id: 'DEF-COLD-SHUT'})-[r]->(x)
WHERE r.src IS NOT NULL
UNWIND r.src AS sid
MATCH (s:Source {id: sid})
RETURN type(r) AS relationship, x.name AS object, r.ref AS where_in_source, s.title AS source, s.url AS url;

// How many facts each source supports.
MATCH ()-[r]->()
WHERE r.src IS NOT NULL
UNWIND r.src AS sid
RETURN sid AS source, count(*) AS facts
ORDER BY facts DESC;

// Facts supported only by our simulated plant documents (to be checked by the team).
MATCH (a)-[r]->(b)
WHERE r.src = ['SRC-PLANT']
RETURN a.name AS subject, type(r) AS relationship, b.name AS object
LIMIT 25;

// Node-level citations drawn as a graph.
MATCH p = (:Defect)-[:CITED_IN]->(:Source)
RETURN p;
