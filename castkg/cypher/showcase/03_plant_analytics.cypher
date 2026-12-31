// Showcase 3 - analytics over the (simulated) plant records, and the knowledge x plant join.

// Findings per machine and defect in October 2026 (aggregation with a date range).
MATCH (m:Machine)<-[:CAST_ON]-(:Casting)<-[:INSPECTED]-(i:Inspection)-[:FOUND]->(d:Defect)
WHERE i.date >= date('2026-10-01') AND i.date <= date('2026-10-31')
RETURN m.id AS machine, d.name AS defect, count(*) AS findings
ORDER BY findings DESC;

// Weekly trend of cold shuts on DCM-02 (temporal functions).
MATCH (:Machine {id: 'DCM-02'})<-[:CAST_ON]-(:Casting)<-[:INSPECTED]-(i:Inspection)-[:FOUND]->(:Defect {id: 'DEF-COLD-SHUT'})
RETURN date.truncate('week', i.date) AS week, count(*) AS cold_shuts
ORDER BY week;

// Scrap rate per machine.
MATCH (m:Machine)<-[:CAST_ON]-(:Casting)<-[:INSPECTED]-(i:Inspection)
RETURN m.id AS machine, count(*) AS inspections,
       sum(CASE WHEN i.result = 'scrap' THEN 1 ELSE 0 END) AS scrapped,
       round(100.0 * sum(CASE WHEN i.result = 'scrap' THEN 1 ELSE 0 END) / count(*), 1) AS scrap_pct
ORDER BY scrap_pct DESC;

// THE diagnosis join: a machine component that is not OK -> the causes that originate in it
// -> the defects those causes produce.
MATCH (m:Machine)-[e:EQUIPPED_WITH]->(k:Component)
WHERE e.status <> 'ok'
MATCH (d:Defect)-[:CAUSED_BY]->(c:Cause)-[:ORIGINATES_IN]->(k)
RETURN m.id AS machine, k.name AS component, e.status AS status,
       collect(DISTINCT c.name) AS suspect_causes, collect(DISTINCT d.name) AS possible_defects;

// Draw it for DCM-02.
MATCH p = (m:Machine {id: 'DCM-02'})-[e:EQUIPPED_WITH]->(k:Component)<-[:ORIGINATES_IN]-(c:Cause)<-[:CAUSED_BY]-(d:Defect)
WHERE e.status <> 'ok'
RETURN p;

// Absence: which die-casting machines do NOT have a vacuum system? (OPTIONAL MATCH + IS NULL,
// the graph version of a LEFT OUTER JOIN ... WHERE right.id IS NULL). Only machines of the
// die-casting process are asked: the body panel line PL-01 has no use for a vacuum system.
MATCH (m:Machine {process: 'die_casting'})
OPTIONAL MATCH (m)-[e:EQUIPPED_WITH]->(:Component {id: 'CMP-VACUUM'})
WITH m, e
WHERE e IS NULL
RETURN m.id AS machine_without_vacuum;

// The same question with an existential subquery (the graph version of NOT EXISTS in SQL).
MATCH (m:Machine {process: 'die_casting'})
WHERE NOT EXISTS { (m)-[:EQUIPPED_WITH]->(:Component {id: 'CMP-VACUUM'}) }
RETURN m.id AS machine_without_vacuum;

// Die life: shots used versus rated life.
MATCH (m:Machine)-[:RUNS]->(d:Die)
RETURN m.id AS machine, d.id AS die, d.shots_to_date AS shots, d.rated_life_shots AS rated,
       round(100.0 * d.shots_to_date / d.rated_life_shots, 1) AS pct_of_life
ORDER BY pct_of_life DESC;
