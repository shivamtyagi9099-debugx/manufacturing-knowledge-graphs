// Showcase 4 - spare parts and warehouse (simulated stock data).

// Parts below their reorder level, and which procedures need them.
MATCH (p:Part)-[s:STOCKED_IN]->(b:Bin)
WHERE s.qty_on_hand < s.reorder_level
OPTIONAL MATCH (pr:Procedure)-[:REQUIRES]->(p)
RETURN p.id AS part, p.name AS name, s.qty_on_hand AS on_hand, s.reorder_level AS reorder_level,
       b.id AS bin, collect(pr.name) AS needed_by
ORDER BY on_hand;

// Is everything needed for SOP-02 (TCU check) in stock?
MATCH (pr:Procedure {id: 'PRC-RAISE-DIE-TEMP-TCU'})-[rq:REQUIRES]->(p:Part)-[s:STOCKED_IN]->(b:Bin)
RETURN p.id AS part, p.name AS name, rq.qty AS needed, s.qty_on_hand AS on_hand, b.id AS bin,
       s.qty_on_hand >= rq.qty AS enough;

// Parts at risk: needed to fix defects found in the last week (9-15 Oct 2026) and below reorder level.
MATCH (i:Inspection)-[:FOUND]->(d:Defect)
WHERE i.date >= date('2026-10-09')
MATCH (d)-[:CAUSED_BY]->(:Cause)-[:CORRECTED_BY]->(:Procedure)-[:REQUIRES]->(p:Part)-[s:STOCKED_IN]->(b:Bin)
WHERE s.qty_on_hand < s.reorder_level
RETURN p.id AS part, p.name AS name, b.id AS bin, s.qty_on_hand AS on_hand,
       collect(DISTINCT d.name) AS for_defects;

// Stock value per warehouse (simulated prices in INR).
MATCH (p:Part)-[s:STOCKED_IN]->(b:Bin)
RETURN b.warehouse AS warehouse, sum(s.qty_on_hand * p.unit_cost_inr) AS stock_value_inr
ORDER BY stock_value_inr DESC;
