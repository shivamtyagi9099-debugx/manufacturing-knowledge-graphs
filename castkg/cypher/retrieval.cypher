// retrieval.cypher - EVERY query the three RAG pipelines send to Neo4j.
// The Python code only chooses which named query to run and formats the rows.
// All of them run in READ transactions (session.execute_read) with parameters
// ($ids, $date_from ...), never by pasting user text into the query string.
//
// "Fact rows" have the same columns everywhere:
//   s_id, s_label, s_name, rel, props, o_id, o_label, o_name, hop
// i.e. one relationship (subject)-[rel {props}]->(object) found `hop` steps away
// from the entity the question mentioned.

// =====================================================================
// ENTITY LINKING (KG-RAG step 1)
// =====================================================================

// name: entity_fulltext
// Lucene full-text search over names + aliases. $search looks like: porosty~ lubricant~ cold
CALL db.index.fulltext.queryNodes('entity_search', $search, {limit: $limit})
YIELD node, score
RETURN node.id AS id, labels(node)[0] AS label, node.name AS name,
       coalesce(node.aliases, []) AS aliases, score
ORDER BY score DESC;

// name: entities_by_id
// Exact lookup of ids written in the question (DCM-02, SP-101 ...). __LABEL__ is filled
// in by Python from an allow-list, so this is an index seek on the uniqueness constraint.
MATCH (n:__LABEL__)
WHERE n.id IN $ids
RETURN n.id AS id, labels(n)[0] AS label, coalesce(n.name, n.id) AS name;

// =====================================================================
// KNOWLEDGE TRAVERSALS (multi-hop)
// =====================================================================

// name: defect_diagnostics
// The diagnostic path: Defect -> Cause -> Procedure -> Part -> Bin (+ parameters,
// components, inspection methods, salvage repairs, SOP diagrams), up to 4 hops.
MATCH (d:Defect)
WHERE d.id IN $ids
MATCH path = (d)-[:CAUSED_BY|VARIANT_OF|CORRECTED_BY|REPAIRED_BY|DETECTED_BY|INVOLVES|ORIGINATES_IN|REQUIRES|STOCKED_IN|ILLUSTRATED_BY*1..4]->(x)
WITH relationships(path) AS rels
UNWIND range(0, size(rels) - 1) AS i
WITH rels[i] AS r, i + 1 AS hop
WITH r, min(hop) AS hop
WITH r, hop, startNode(r) AS a, endNode(r) AS b
RETURN a.id AS s_id, labels(a)[0] AS s_label, coalesce(a.name, a.id) AS s_name,
       type(r) AS rel, properties(r) AS props,
       b.id AS o_id, labels(b)[0] AS o_label, coalesce(b.name, b.id) AS o_name, hop
ORDER BY hop, rel, s_id, o_id;

// name: cause_expansion
// From a cause: how to correct it, which parameter/component it involves, parts and bins.
MATCH (c:Cause)
WHERE c.id IN $ids
MATCH path = (c)-[:CORRECTED_BY|INVOLVES|ORIGINATES_IN|REQUIRES|STOCKED_IN|ILLUSTRATED_BY*1..3]->(x)
WITH relationships(path) AS rels
UNWIND range(0, size(rels) - 1) AS i
WITH rels[i] AS r, i + 1 AS hop
WITH r, min(hop) AS hop
WITH r, hop, startNode(r) AS a, endNode(r) AS b
RETURN a.id AS s_id, labels(a)[0] AS s_label, coalesce(a.name, a.id) AS s_name,
       type(r) AS rel, properties(r) AS props,
       b.id AS o_id, labels(b)[0] AS o_label, coalesce(b.name, b.id) AS o_name, hop
ORDER BY hop, rel, s_id, o_id;

// name: cause_defects
// Which defects does this cause produce? (incoming CAUSED_BY)
MATCH (d:Defect)-[r:CAUSED_BY]->(c:Cause)
WHERE c.id IN $ids
RETURN d.id AS s_id, 'Defect' AS s_label, d.name AS s_name,
       type(r) AS rel, properties(r) AS props,
       c.id AS o_id, 'Cause' AS o_label, c.name AS o_name, 1 AS hop
ORDER BY s_id;

// name: procedure_expansion
// Parts (with stock), SOP diagrams and components for a procedure.
MATCH (p:Procedure)
WHERE p.id IN $ids
MATCH path = (p)-[:REQUIRES|STOCKED_IN|ILLUSTRATED_BY|ACTS_ON*1..2]->(x)
WITH relationships(path) AS rels
UNWIND range(0, size(rels) - 1) AS i
WITH rels[i] AS r, i + 1 AS hop
WITH r, min(hop) AS hop
WITH r, hop, startNode(r) AS a, endNode(r) AS b
RETURN a.id AS s_id, labels(a)[0] AS s_label, coalesce(a.name, a.id) AS s_name,
       type(r) AS rel, properties(r) AS props,
       b.id AS o_id, labels(b)[0] AS o_label, coalesce(b.name, b.id) AS o_name, hop
ORDER BY hop, rel, s_id, o_id;

// name: procedure_uses
// Which causes / defects is this procedure used for? (incoming, 1-2 hops)
MATCH (a)-[r:CORRECTED_BY|REPAIRED_BY]->(p:Procedure)
WHERE p.id IN $ids
RETURN a.id AS s_id, labels(a)[0] AS s_label, coalesce(a.name, a.id) AS s_name,
       type(r) AS rel, properties(r) AS props,
       p.id AS o_id, 'Procedure' AS o_label, p.name AS o_name, 1 AS hop
UNION ALL
MATCH (d:Defect)-[r:CAUSED_BY]->(c:Cause)-[:CORRECTED_BY]->(p:Procedure)
WHERE p.id IN $ids
RETURN d.id AS s_id, 'Defect' AS s_label, d.name AS s_name,
       type(r) AS rel, properties(r) AS props,
       c.id AS o_id, 'Cause' AS o_label, c.name AS o_name, 2 AS hop;

// name: parameter_context
// Causes that involve this parameter, the defects they produce and their fixes.
MATCH (c:Cause)-[r:INVOLVES]->(p:ProcessParameter)
WHERE p.id IN $ids
RETURN c.id AS s_id, 'Cause' AS s_label, c.name AS s_name,
       type(r) AS rel, properties(r) AS props,
       p.id AS o_id, 'ProcessParameter' AS o_label, p.name AS o_name, 1 AS hop
UNION ALL
MATCH (d:Defect)-[r:CAUSED_BY]->(c:Cause)-[:INVOLVES]->(p:ProcessParameter)
WHERE p.id IN $ids
RETURN d.id AS s_id, 'Defect' AS s_label, d.name AS s_name,
       type(r) AS rel, properties(r) AS props,
       c.id AS o_id, 'Cause' AS o_label, c.name AS o_name, 2 AS hop
UNION ALL
MATCH (c:Cause)-[:INVOLVES]->(p:ProcessParameter)
WHERE p.id IN $ids
MATCH (c)-[r:CORRECTED_BY]->(pr:Procedure)
RETURN c.id AS s_id, 'Cause' AS s_label, c.name AS s_name,
       type(r) AS rel, properties(r) AS props,
       pr.id AS o_id, 'Procedure' AS o_label, pr.name AS o_name, 2 AS hop;

// name: component_context
// Causes that originate in a component, its spare parts (with stock), the machines
// that have it (with status) and the procedures that act on it.
MATCH (a)-[r:ORIGINATES_IN|PART_OF|EQUIPPED_WITH|ACTS_ON]->(k:Component)
WHERE k.id IN $ids
RETURN a.id AS s_id, labels(a)[0] AS s_label, coalesce(a.name, a.id) AS s_name,
       type(r) AS rel, properties(r) AS props,
       k.id AS o_id, 'Component' AS o_label, k.name AS o_name, 1 AS hop
UNION ALL
MATCH (pt:Part)-[:PART_OF]->(k:Component)
WHERE k.id IN $ids
MATCH (pt)-[r:STOCKED_IN]->(b:Bin)
RETURN pt.id AS s_id, 'Part' AS s_label, pt.name AS s_name,
       type(r) AS rel, properties(r) AS props,
       b.id AS o_id, 'Bin' AS o_label, b.id AS o_name, 2 AS hop;

// name: component_missing
// Machines that do NOT have this component (absence is answered with OPTIONAL MATCH ... IS NULL).
// Only machines of the component's own process count: a press line does not "lack" a vacuum system.
MATCH (k:Component)
WHERE k.id IN $ids
MATCH (m:Machine)
WHERE coalesce(m.process, '') = coalesce(k.process, '')
OPTIONAL MATCH (m)-[e:EQUIPPED_WITH]->(k)
WITH m, k, e
WHERE e IS NULL
RETURN m.id AS machine_id, m.name AS machine, k.id AS component_id, k.name AS component
ORDER BY machine_id;

// name: part_context
// Where a part is stored, what it belongs to, and which procedures / causes / defects need it.
MATCH (pt:Part)-[r:STOCKED_IN|PART_OF]->(x)
WHERE pt.id IN $ids
RETURN pt.id AS s_id, 'Part' AS s_label, pt.name AS s_name,
       type(r) AS rel, properties(r) AS props,
       x.id AS o_id, labels(x)[0] AS o_label, coalesce(x.name, x.id) AS o_name, 1 AS hop
UNION ALL
MATCH (p:Procedure)-[r:REQUIRES]->(pt:Part)
WHERE pt.id IN $ids
RETURN p.id AS s_id, 'Procedure' AS s_label, p.name AS s_name,
       type(r) AS rel, properties(r) AS props,
       pt.id AS o_id, 'Part' AS o_label, pt.name AS o_name, 1 AS hop
UNION ALL
MATCH (c:Cause)-[r:CORRECTED_BY]->(p:Procedure)-[:REQUIRES]->(pt:Part)
WHERE pt.id IN $ids
RETURN c.id AS s_id, 'Cause' AS s_label, c.name AS s_name,
       type(r) AS rel, properties(r) AS props,
       p.id AS o_id, 'Procedure' AS o_label, p.name AS o_name, 2 AS hop
UNION ALL
MATCH (d:Defect)-[r:CAUSED_BY]->(c:Cause)-[:CORRECTED_BY]->(:Procedure)-[:REQUIRES]->(pt:Part)
WHERE pt.id IN $ids
RETURN d.id AS s_id, 'Defect' AS s_label, d.name AS s_name,
       type(r) AS rel, properties(r) AS props,
       c.id AS o_id, 'Cause' AS o_label, c.name AS o_name, 3 AS hop;

// name: bin_context
MATCH (pt:Part)-[r:STOCKED_IN]->(b:Bin)
WHERE b.id IN $ids
RETURN pt.id AS s_id, 'Part' AS s_label, pt.name AS s_name,
       type(r) AS rel, properties(r) AS props,
       b.id AS o_id, 'Bin' AS o_label, b.id AS o_name, 1 AS hop
ORDER BY s_id;

// name: method_context
// Which defects does an inspection method detect?
MATCH (d:Defect)-[r:DETECTED_BY]->(m:InspectionMethod)
WHERE m.id IN $ids
RETURN d.id AS s_id, 'Defect' AS s_label, d.name AS s_name,
       type(r) AS rel, properties(r) AS props,
       m.id AS o_id, 'InspectionMethod' AS o_label, m.name AS o_name, 1 AS hop
ORDER BY s_id;

// name: node_details
// Descriptions of the linked entities themselves (definitions, steps, units ...).
MATCH (n)
WHERE n.id IN $ids
  AND (n:Defect OR n:Cause OR n:ProcessParameter OR n:Procedure OR n:InspectionMethod OR n:Component OR n:Part)
OPTIONAL MATCH (n)-[:CITED_IN]->(s:Source)
RETURN n.id AS id, labels(n)[0] AS label, n.name AS name,
       coalesce(n.description, n.steps) AS text, n.unit AS unit,
       collect(s.id) AS sources;

// =====================================================================
// PLANT DATA (simulated) - joins between knowledge and records
// =====================================================================

// name: machine_profile
MATCH (m:Machine)
WHERE m.id IN $ids
OPTIONAL MATCH (m)-[:RUNS]->(die:Die)
RETURN m.id AS id, m.name AS name, m.line AS line, m.model AS model, m.product AS product,
       die.id AS die_id, die.product_name AS die_product, die.shots_to_date AS shots_to_date,
       die.rated_life_shots AS rated_life_shots, toString(die.last_maintenance) AS die_last_maintenance;

// name: machine_components
// Equipment of the machine, including components of its process that it does NOT have (equipped = false).
MATCH (m:Machine)
WHERE m.id IN $ids
MATCH (k:Component)
WHERE coalesce(k.process, '') = coalesce(m.process, '')
OPTIONAL MATCH (m)-[e:EQUIPPED_WITH]->(k)
RETURN m.id AS machine_id, m.name AS machine, k.id AS component_id, k.name AS component,
       e IS NOT NULL AS equipped, e.status AS status, e.note AS note
ORDER BY machine_id, component_id;

// name: machine_findings
// Aggregation: how often each defect was found on castings from this machine.
MATCH (m:Machine)
WHERE m.id IN $ids
MATCH (m)<-[:CAST_ON]-(:Casting)<-[:INSPECTED]-(i:Inspection)-[:FOUND]->(d:Defect)
WHERE ($date_from IS NULL OR i.date >= date($date_from))
  AND ($date_to IS NULL OR i.date <= date($date_to))
RETURN m.id AS machine_id, m.name AS machine, d.id AS defect_id, d.name AS defect,
       count(*) AS findings, toString(min(i.date)) AS first_seen, toString(max(i.date)) AS last_seen
ORDER BY findings DESC, defect_id;

// name: machine_inspection_results
MATCH (m:Machine)
WHERE m.id IN $ids
MATCH (m)<-[:CAST_ON]-(:Casting)<-[:INSPECTED]-(i:Inspection)
WHERE ($date_from IS NULL OR i.date >= date($date_from))
  AND ($date_to IS NULL OR i.date <= date($date_to))
RETURN m.id AS machine_id, m.name AS machine, i.result AS result, count(*) AS inspections
ORDER BY machine_id, result;

// name: machine_recent_findings
// Latest findings (optionally only for some defects) with the image and bounding box.
MATCH (m:Machine)
WHERE m.id IN $ids
MATCH (m)<-[:CAST_ON]-(c:Casting)<-[:INSPECTED]-(i:Inspection)-[f:FOUND]->(d:Defect)
WHERE ($date_from IS NULL OR i.date >= date($date_from))
  AND ($date_to IS NULL OR i.date <= date($date_to))
  AND ($defect_ids IS NULL OR d.id IN $defect_ids)
OPTIONAL MATCH (i)-[:CAPTURED]->(img:Image)-[s:SHOWS]->(d)
RETURN m.id AS machine_id, i.id AS inspection_id, toString(i.date) AS date, i.result AS result,
       i.notes AS notes, c.id AS casting_id, d.id AS defect_id, d.name AS defect,
       f.zone AS zone, f.severity AS severity, img.id AS image_id, s.bbox AS bbox
ORDER BY date DESC, inspection_id
LIMIT $limit;

// name: machine_suspect_causes
// THE diagnosis join: knowledge (Defect -> Cause -> Component) meets plant data
// (Machine -[:EQUIPPED_WITH {status}]-> Component). A cause becomes a suspect on this
// machine when its component is degraded / needs attention, or is missing (a component of
// the machine's own process that the machine does not have).
MATCH (m:Machine)
WHERE m.id IN $machine_ids
MATCH (d:Defect)
WHERE d.id IN $defect_ids
MATCH (d)-[:CAUSED_BY]->(c:Cause)-[:ORIGINATES_IN]->(k:Component)
OPTIONAL MATCH (m)-[e:EQUIPPED_WITH]->(k)
WITH m, d, c, k, e
WHERE (e IS NULL AND coalesce(k.process, '') = coalesce(m.process, '')) OR e.status <> 'ok'
RETURN m.id AS machine_id, m.name AS machine, d.id AS defect_id, d.name AS defect,
       c.id AS cause_id, c.name AS cause, k.id AS component_id, k.name AS component,
       e IS NOT NULL AS equipped, e.status AS status, e.note AS note
ORDER BY cause_id;

// name: machine_procedure_readiness
// For each procedure that fixes a cause of the defect: is the needed equipment on this machine?
MATCH (m:Machine)
WHERE m.id IN $machine_ids
MATCH (d:Defect)
WHERE d.id IN $defect_ids
MATCH (d)-[:CAUSED_BY]->(:Cause)-[:CORRECTED_BY]->(p:Procedure)-[:ACTS_ON]->(k:Component)
OPTIONAL MATCH (m)-[e:EQUIPPED_WITH]->(k)
WITH DISTINCT m, p, k, e
WHERE (e IS NULL AND coalesce(k.process, '') = coalesce(m.process, '')) OR e.status <> 'ok'
RETURN m.id AS machine_id, m.name AS machine, p.id AS procedure_id, p.name AS procedure,
       k.id AS component_id, k.name AS component, e IS NOT NULL AS equipped, e.status AS status
ORDER BY procedure_id;

// name: machine_repair_parts
// The repair list for one machine, in a single query across all three layers:
//   knowledge  Defect -> Cause -> Component, and Cause -> Procedure -> Component
//   plant      this Machine's component is degraded / worn / needs attention
//   inventory  the parts the procedure requires, and their stock and bin
// Only procedures that act on the faulty component are kept, so the list is short.
MATCH (m:Machine)
WHERE m.id IN $machine_ids
MATCH (d:Defect)
WHERE d.id IN $defect_ids
MATCH (d)-[:CAUSED_BY]->(c:Cause)-[:ORIGINATES_IN]->(k:Component)<-[e:EQUIPPED_WITH]-(m)
WHERE e.status <> 'ok'
MATCH (c)-[:CORRECTED_BY]->(p:Procedure)-[:ACTS_ON]->(k)
MATCH (p)-[rq:REQUIRES]->(pt:Part)
OPTIONAL MATCH (pt)-[s:STOCKED_IN]->(b:Bin)
RETURN DISTINCT m.id AS machine_id, m.name AS machine, k.name AS component, e.status AS status,
       p.id AS procedure_id, p.name AS procedure, pt.id AS part_id, pt.name AS part,
       rq.qty AS qty_needed, rq.note AS note, s.qty_on_hand AS qty_on_hand,
       s.reorder_level AS reorder_level, b.id AS bin, pt.lead_time_days AS lead_time_days
ORDER BY machine_id, procedure_id, part_id;

// name: defect_findings_by_machine
// Aggregation: where (on which machines) was this defect found, and when?
MATCH (d:Defect)
WHERE d.id IN $ids
MATCH (i:Inspection)-[:FOUND]->(d)
WHERE ($date_from IS NULL OR i.date >= date($date_from))
  AND ($date_to IS NULL OR i.date <= date($date_to))
MATCH (i)-[:INSPECTED]->(:Casting)-[:CAST_ON]->(m:Machine)
RETURN d.id AS defect_id, d.name AS defect, m.id AS machine_id, m.name AS machine,
       count(*) AS findings, toString(min(i.date)) AS first_seen, toString(max(i.date)) AS last_seen
ORDER BY findings DESC, machine_id;

// name: die_context
MATCH (die:Die)
WHERE die.id IN $ids
OPTIONAL MATCH (m:Machine)-[:RUNS]->(die)
RETURN die.id AS die_id, die.product_name AS product, die.shots_to_date AS shots_to_date,
       die.rated_life_shots AS rated_life_shots, toString(die.last_maintenance) AS last_maintenance,
       m.id AS machine_id, m.name AS machine;

// name: die_findings
MATCH (die:Die)
WHERE die.id IN $ids
MATCH (die)<-[:CAST_IN]-(:Casting)<-[:INSPECTED]-(i:Inspection)-[:FOUND]->(d:Defect)
WHERE ($date_from IS NULL OR i.date >= date($date_from))
  AND ($date_to IS NULL OR i.date <= date($date_to))
RETURN die.id AS die_id, d.id AS defect_id, d.name AS defect, count(*) AS findings,
       toString(min(i.date)) AS first_seen, toString(max(i.date)) AS last_seen
ORDER BY findings DESC;

// name: image_context
// Multimodal lookup: what an image shows (with bounding box), where and when it was taken.
MATCH (img:Image)
WHERE img.id IN $ids
OPTIONAL MATCH (img)-[s:SHOWS]->(d:Defect)
OPTIONAL MATCH (i:Inspection)-[:CAPTURED]->(img)
OPTIONAL MATCH (i)-[:INSPECTED]->(c:Casting)-[:CAST_ON]->(m:Machine)
OPTIONAL MATCH (p:Procedure)-[:ILLUSTRATED_BY]->(img)
OPTIONAL MATCH (img)-[:TAKEN_AT]->(m2:Machine)
RETURN img.id AS image_id, img.kind AS kind, img.caption AS caption, img.file AS file,
       d.id AS defect_id, d.name AS defect, s.bbox AS bbox, s.annotated_by AS annotated_by,
       i.id AS inspection_id, toString(i.date) AS date, i.result AS result, c.id AS casting_id,
       coalesce(m.id, m2.id) AS machine_id, coalesce(m.name, m2.name) AS machine,
       p.id AS procedure_id, p.name AS procedure;

// name: inspection_context
MATCH (i:Inspection)
WHERE i.id IN $ids
OPTIONAL MATCH (i)-[:INSPECTED]->(c:Casting)-[:CAST_ON]->(m:Machine)
OPTIONAL MATCH (i)-[:USED_METHOD]->(meth:InspectionMethod)
OPTIONAL MATCH (i)-[f:FOUND]->(d:Defect)
OPTIONAL MATCH (i)-[:CAPTURED]->(img:Image)
RETURN i.id AS inspection_id, toString(i.date) AS date, i.result AS result, i.inspector AS inspector,
       i.notes AS notes, c.id AS casting_id, m.id AS machine_id, m.name AS machine, meth.name AS method,
       collect(DISTINCT d.id) AS defect_ids, collect(DISTINCT d.name) AS defects,
       collect(DISTINCT f.zone) AS zones, collect(DISTINCT img.id) AS images;

// =====================================================================
// PLANT-WIDE AGGREGATIONS (for "which / how many / most" questions)
// =====================================================================

// name: plant_defect_counts
MATCH (m:Machine)<-[:CAST_ON]-(:Casting)<-[:INSPECTED]-(i:Inspection)-[:FOUND]->(d:Defect)
WHERE ($date_from IS NULL OR i.date >= date($date_from))
  AND ($date_to IS NULL OR i.date <= date($date_to))
RETURN m.id AS machine_id, m.name AS machine, d.id AS defect_id, d.name AS defect, count(*) AS findings
ORDER BY findings DESC, machine_id, defect_id;

// name: plant_defect_totals
// Aggregation over the whole plant: findings per defect type.
MATCH (i:Inspection)-[:FOUND]->(d:Defect)
WHERE ($date_from IS NULL OR i.date >= date($date_from))
  AND ($date_to IS NULL OR i.date <= date($date_to))
RETURN d.id AS defect_id, d.name AS defect, count(*) AS findings
ORDER BY findings DESC, defect_id;

// name: plant_machine_totals
// Aggregation over the whole plant: findings per machine.
MATCH (m:Machine)<-[:CAST_ON]-(:Casting)<-[:INSPECTED]-(i:Inspection)-[:FOUND]->(:Defect)
WHERE ($date_from IS NULL OR i.date >= date($date_from))
  AND ($date_to IS NULL OR i.date <= date($date_to))
RETURN m.id AS machine_id, m.name AS machine, count(*) AS findings
ORDER BY findings DESC, machine_id;

// name: plant_inspection_results
MATCH (m:Machine)<-[:CAST_ON]-(:Casting)<-[:INSPECTED]-(i:Inspection)
WHERE ($date_from IS NULL OR i.date >= date($date_from))
  AND ($date_to IS NULL OR i.date <= date($date_to))
RETURN m.id AS machine_id, m.name AS machine, i.result AS result, count(*) AS inspections
ORDER BY machine_id, result;

// name: parts_below_reorder
MATCH (p:Part)-[s:STOCKED_IN]->(b:Bin)
WHERE s.qty_on_hand < s.reorder_level
RETURN p.id AS s_id, 'Part' AS s_label, p.name AS s_name,
       'STOCKED_IN' AS rel, properties(s) AS props,
       b.id AS o_id, 'Bin' AS o_label, b.id AS o_name, 1 AS hop
ORDER BY s_id;

// =====================================================================
// TEXT LAYER (Vector RAG and GraphRAG)
// =====================================================================

// name: vector_chunks
// Approximate nearest-neighbour search in the HNSW vector index (cosine similarity).
CALL db.index.vector.queryNodes('chunk_embedding', $k, $embedding)
YIELD node, score
MATCH (d:Document)-[:HAS_CHUNK]->(node)
RETURN node.id AS id, node.text AS text, d.id AS doc_id, d.title AS doc_title,
       d.kind AS doc_kind, score
ORDER BY score DESC;

// name: chunk_entities
// GraphRAG bridge: which graph entities do the retrieved chunks mention / describe?
MATCH (c:Chunk)-[m:MENTIONS]->(e)
WHERE c.id IN $ids
RETURN c.id AS chunk_id, e.id AS id, labels(e)[0] AS label, coalesce(e.name, e.id) AS name,
       m.count AS count
UNION ALL
MATCH (d:Document)-[:HAS_CHUNK]->(c:Chunk)
WHERE c.id IN $ids
MATCH (d)-[:ABOUT|DESCRIBES]->(e)
RETURN c.id AS chunk_id, e.id AS id, labels(e)[0] AS label, coalesce(e.name, e.id) AS name,
       100 AS count;

// name: text_entities_near_question
// GraphRAG relevance check: of the entities found through the retrieved text, keep the ones
// within 3 knowledge relationships of a defect named in the question. A paragraph about the
// vacuum system may be similar in wording, but if its entities are far from "cold shut" in the
// graph, they are left out. (Graph structure used to filter text search results.)
MATCH (d:Defect)
WHERE d.id IN $defect_ids
MATCH (d)-[:CAUSED_BY|VARIANT_OF|CORRECTED_BY|REPAIRED_BY|DETECTED_BY|INVOLVES|ORIGINATES_IN|ACTS_ON|REQUIRES|PART_OF*1..3]-(e)
WHERE e.id IN $ids
RETURN DISTINCT e.id AS id;

// name: keyword_chunks
// Lucene keyword search over chunk text (for comparison / debugging).
CALL db.index.fulltext.queryNodes('chunk_text', $search, {limit: $limit})
YIELD node, score
MATCH (d:Document)-[:HAS_CHUNK]->(node)
RETURN node.id AS id, node.text AS text, d.id AS doc_id, d.title AS doc_title,
       d.kind AS doc_kind, score
ORDER BY score DESC;

// =====================================================================
// PROVENANCE AND QUERY LOG
// =====================================================================

// name: source_lookup
MATCH (s:Source)
WHERE s.id IN $ids
RETURN s.id AS id, s.title AS title, s.publisher AS publisher, s.url AS url, s.licence AS licence
ORDER BY id;

// name: save_run
// Store a question/answer run and link it to its evidence, so the evidence
// subgraph can be shown later in Neo4j Browser.
CREATE (q:QARun {id: $id, name: $id, question: $question, mode: $mode, answer: $answer, created: $created})
WITH q
UNWIND $evidence_ids AS eid
MATCH (n {id: eid})
WHERE NOT n:QARun
MERGE (q)-[:EVIDENCE]->(n)
RETURN count(n) AS linked;

// name: stock_of_all_parts
// Every spare part with its stock and bins: used to check the stock and bin claims in an LLM answer.
MATCH (pt:Part)
OPTIONAL MATCH (pt)-[s:STOCKED_IN]->(b:Bin)
RETURN pt.id AS id, pt.name AS name, sum(coalesce(s.qty_on_hand, 0)) AS qty_on_hand,
       min(s.reorder_level) AS reorder_level, collect(b.id) AS bins
ORDER BY id;

// name: repair_card
// The worker's answer to "machine M shows defect D", in ONE query across the three layers:
//   plant      which component of this machine is not ok (degraded / worn / needs attention), and why
//   knowledge  the cause behind the defect that comes from that component, the fix and its SOP
//   inventory  every spare part the fix needs, how many are on the shelf, and which bin
// The CLI prints these rows as the repair card at the top of `ask`.
MATCH (m:Machine)
WHERE m.id IN $machine_ids
MATCH (d:Defect)
WHERE d.id IN $defect_ids
MATCH (d)-[:CAUSED_BY]->(c:Cause)-[:ORIGINATES_IN]->(k:Component)<-[e:EQUIPPED_WITH]-(m)
WHERE e.status <> 'ok'
MATCH (c)-[:CORRECTED_BY]->(p:Procedure)-[:ACTS_ON]->(k)
OPTIONAL MATCH (sop:Document)-[:DESCRIBES]->(p)
OPTIONAL MATCH (p)-[rq:REQUIRES]->(pt:Part)
OPTIONAL MATCH (pt)-[s:STOCKED_IN]->(b:Bin)
RETURN m.id AS machine, d.id AS defect_id, d.name AS defect, k.name AS component, e.status AS status,
       e.note AS note, c.name AS cause, p.name AS fix, sop.title AS sop, pt.id AS part, pt.name AS part_name,
       rq.qty AS need, rq.note AS when_needed, s.qty_on_hand AS on_hand, s.reorder_level AS reorder_level,
       b.id AS bin, pt.lead_time_days AS lead_time_days
ORDER BY machine, defect, component, cause, fix, part;

// name: rework_card
// The defect's own repair (rework) of the damaged part, in ONE query:
//   Defect -REPAIRED_BY-> Procedure (its steps) -REQUIRES-> Part -STOCKED_IN-> Bin
// This is the PanelCheck answer (repair steps, parts, stock) on the CastKG schema. The CLI prints it
// under the repair card when the defect has a rework procedure.
MATCH (d:Defect)-[:REPAIRED_BY]->(p:Procedure)
WHERE d.id IN $defect_ids
OPTIONAL MATCH (sop:Document)-[:DESCRIBES]->(p)
OPTIONAL MATCH (p)-[rq:REQUIRES]->(pt:Part)
OPTIONAL MATCH (pt)-[s:STOCKED_IN]->(b:Bin)
RETURN d.id AS defect_id, d.name AS defect, p.id AS procedure_id, p.name AS fix, p.steps AS steps,
       sop.title AS sop, pt.id AS part, pt.name AS part_name, rq.qty AS need, rq.note AS when_needed,
       s.qty_on_hand AS on_hand, s.reorder_level AS reorder_level, b.id AS bin, pt.lead_time_days AS lead_time_days
ORDER BY defect_id, procedure_id, part;
