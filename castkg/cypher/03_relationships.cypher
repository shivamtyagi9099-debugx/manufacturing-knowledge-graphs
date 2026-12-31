// 03_relationships.cypher - connect the nodes.
//
// Pattern used everywhere:
//   MATCH both end nodes by their unique id (index seek thanks to 01_constraints)
//   MERGE the relationship (idempotent)
//   SET its properties.
// Provenance: every knowledge relationship stores `src` (list of Source ids) and
// `ref` (where in the source the fact is stated). A relationship cannot point to
// a node, so the source is stored as an id property (see VIVA_GUIDE.md).

// ============================================================ node-level citations
LOAD CSV WITH HEADERS FROM 'file:///knowledge/defects.csv' AS row
MATCH (n:Defect {id: row.id})
UNWIND [s IN split(coalesce(row.source_ids, ''), '|') WHERE trim(s) <> '' | trim(s)] AS sid
MATCH (src:Source {id: sid})
MERGE (n)-[:CITED_IN]->(src);

LOAD CSV WITH HEADERS FROM 'file:///knowledge/causes.csv' AS row
MATCH (n:Cause {id: row.id})
UNWIND [s IN split(coalesce(row.source_ids, ''), '|') WHERE trim(s) <> '' | trim(s)] AS sid
MATCH (src:Source {id: sid})
MERGE (n)-[:CITED_IN]->(src);

LOAD CSV WITH HEADERS FROM 'file:///knowledge/parameters.csv' AS row
MATCH (n:ProcessParameter {id: row.id})
UNWIND [s IN split(coalesce(row.source_ids, ''), '|') WHERE trim(s) <> '' | trim(s)] AS sid
MATCH (src:Source {id: sid})
MERGE (n)-[:CITED_IN]->(src);

LOAD CSV WITH HEADERS FROM 'file:///knowledge/procedures.csv' AS row
MATCH (n:Procedure {id: row.id})
UNWIND [s IN split(coalesce(row.source_ids, ''), '|') WHERE trim(s) <> '' | trim(s)] AS sid
MATCH (src:Source {id: sid})
MERGE (n)-[:CITED_IN]->(src);

LOAD CSV WITH HEADERS FROM 'file:///knowledge/inspection_methods.csv' AS row
MATCH (n:InspectionMethod {id: row.id})
UNWIND [s IN split(coalesce(row.source_ids, ''), '|') WHERE trim(s) <> '' | trim(s)] AS sid
MATCH (src:Source {id: sid})
MERGE (n)-[:CITED_IN]->(src);

LOAD CSV WITH HEADERS FROM 'file:///knowledge/components.csv' AS row
MATCH (n:Component {id: row.id})
UNWIND [s IN split(coalesce(row.source_ids, ''), '|') WHERE trim(s) <> '' | trim(s)] AS sid
MATCH (src:Source {id: sid})
MERGE (n)-[:CITED_IN]->(src);

// ============================================================ knowledge relationships
LOAD CSV WITH HEADERS FROM 'file:///knowledge/defect_causes.csv' AS row
MATCH (d:Defect {id: row.defect_id})
MATCH (c:Cause {id: row.cause_id})
MERGE (d)-[r:CAUSED_BY]->(c)
SET r.src = [s IN split(coalesce(row.source_ids, ''), '|') WHERE trim(s) <> '' | trim(s)],
    r.ref = row.ref;

LOAD CSV WITH HEADERS FROM 'file:///knowledge/defect_relations.csv' AS row
WITH row WHERE row.type = 'VARIANT_OF'
MATCH (a:Defect {id: row.defect_id})
MATCH (b:Defect {id: row.related_defect_id})
MERGE (a)-[r:VARIANT_OF]->(b)
SET r.src = [s IN split(coalesce(row.source_ids, ''), '|') WHERE trim(s) <> '' | trim(s)],
    r.ref = row.ref;

LOAD CSV WITH HEADERS FROM 'file:///knowledge/cause_parameters.csv' AS row
MATCH (c:Cause {id: row.cause_id})
MATCH (p:ProcessParameter {id: row.parameter_id})
MERGE (c)-[r:INVOLVES]->(p)
SET r.direction = row.direction,
    r.src = [s IN split(coalesce(row.source_ids, ''), '|') WHERE trim(s) <> '' | trim(s)],
    r.ref = row.ref;

LOAD CSV WITH HEADERS FROM 'file:///knowledge/cause_components.csv' AS row
MATCH (c:Cause {id: row.cause_id})
MATCH (k:Component {id: row.component_id})
MERGE (c)-[r:ORIGINATES_IN]->(k)
SET r.src = [s IN split(coalesce(row.source_ids, ''), '|') WHERE trim(s) <> '' | trim(s)],
    r.ref = row.ref;

LOAD CSV WITH HEADERS FROM 'file:///knowledge/cause_procedures.csv' AS row
MATCH (c:Cause {id: row.cause_id})
MATCH (p:Procedure {id: row.procedure_id})
MERGE (c)-[r:CORRECTED_BY]->(p)
SET r.src = [s IN split(coalesce(row.source_ids, ''), '|') WHERE trim(s) <> '' | trim(s)],
    r.ref = row.ref;

LOAD CSV WITH HEADERS FROM 'file:///knowledge/defect_repairs.csv' AS row
MATCH (d:Defect {id: row.defect_id})
MATCH (p:Procedure {id: row.procedure_id})
MERGE (d)-[r:REPAIRED_BY]->(p)
SET r.src = [s IN split(coalesce(row.source_ids, ''), '|') WHERE trim(s) <> '' | trim(s)],
    r.ref = row.ref;

LOAD CSV WITH HEADERS FROM 'file:///knowledge/defect_detection.csv' AS row
MATCH (d:Defect {id: row.defect_id})
MATCH (m:InspectionMethod {id: row.method_id})
MERGE (d)-[r:DETECTED_BY]->(m)
SET r.src = [s IN split(coalesce(row.source_ids, ''), '|') WHERE trim(s) <> '' | trim(s)],
    r.ref = row.ref;

LOAD CSV WITH HEADERS FROM 'file:///knowledge/procedure_components.csv' AS row
MATCH (p:Procedure {id: row.procedure_id})
MATCH (k:Component {id: row.component_id})
MERGE (p)-[r:ACTS_ON]->(k)
SET r.src = [s IN split(coalesce(row.source_ids, ''), '|') WHERE trim(s) <> '' | trim(s)];

LOAD CSV WITH HEADERS FROM 'file:///knowledge/procedure_parts.csv' AS row
MATCH (p:Procedure {id: row.procedure_id})
MATCH (pt:Part {id: row.part_id})
MERGE (p)-[r:REQUIRES]->(pt)
SET r.qty = toInteger(row.qty),
    r.note = row.note,
    r.src = [s IN split(coalesce(row.source_ids, ''), '|') WHERE trim(s) <> '' | trim(s)];

LOAD CSV WITH HEADERS FROM 'file:///knowledge/parts.csv' AS row
MATCH (pt:Part {id: row.id})
MATCH (k:Component {id: row.component_id})
MERGE (pt)-[:PART_OF]->(k);

// ============================================================ plant relationships (simulated)
LOAD CSV WITH HEADERS FROM 'file:///plant/dies.csv' AS row
MATCH (m:Machine {id: row.machine_id})
MATCH (d:Die {id: row.id})
MERGE (m)-[:RUNS]->(d);

LOAD CSV WITH HEADERS FROM 'file:///plant/machine_components.csv' AS row
MATCH (m:Machine {id: row.machine_id})
MATCH (k:Component {id: row.component_id})
MERGE (m)-[r:EQUIPPED_WITH]->(k)
SET r.status = row.status,
    r.note = row.note;

LOAD CSV WITH HEADERS FROM 'file:///plant/stock.csv' AS row
MATCH (pt:Part {id: row.part_id})
MATCH (b:Bin {id: row.bin_id})
MERGE (pt)-[r:STOCKED_IN]->(b)
SET r.qty_on_hand = toInteger(row.qty_on_hand),
    r.reorder_level = toInteger(row.reorder_level),
    r.last_counted = date(CASE WHEN coalesce(row.last_counted, '') = '' THEN null ELSE row.last_counted END),
    r.simulated = true;

LOAD CSV WITH HEADERS FROM 'file:///plant/castings.csv' AS row
MATCH (c:Casting {id: row.id})
MATCH (m:Machine {id: row.machine_id})
MATCH (d:Die {id: row.die_id})
MERGE (c)-[:CAST_ON]->(m)
MERGE (c)-[:CAST_IN]->(d);

LOAD CSV WITH HEADERS FROM 'file:///plant/inspections.csv' AS row
MATCH (i:Inspection {id: row.id})
MATCH (c:Casting {id: row.casting_id})
MATCH (m:InspectionMethod {id: row.method_id})
MERGE (i)-[:INSPECTED]->(c)
MERGE (i)-[:USED_METHOD]->(m);

LOAD CSV WITH HEADERS FROM 'file:///plant/findings.csv' AS row
MATCH (i:Inspection {id: row.inspection_id})
MATCH (d:Defect {id: row.defect_id})
MERGE (i)-[f:FOUND]->(d)
SET f.severity = row.severity,
    f.zone = row.zone;

LOAD CSV WITH HEADERS FROM 'file:///plant/inspection_images.csv' AS row
MATCH (i:Inspection {id: row.inspection_id})
MATCH (img:Image {id: row.id})
MERGE (i)-[:CAPTURED]->(img);

// Bounding box of the defect inside the image, stored on the relationship
// (multimodal annotation): bbox = [x1, y1, x2, y2] in pixels.
LOAD CSV WITH HEADERS FROM 'file:///plant/image_annotations.csv' AS row
MATCH (img:Image {id: row.image_id})
MATCH (d:Defect {id: row.defect_id})
MERGE (img)-[s:SHOWS]->(d)
SET s.bbox = CASE WHEN coalesce(row.x1, '') = '' THEN null
                  ELSE [toInteger(row.x1), toInteger(row.y1), toInteger(row.x2), toInteger(row.y2)] END,
    s.annotated_by = row.annotated_by,
    s.annotated_on = row.annotated_on;

LOAD CSV WITH HEADERS FROM 'file:///plant/sop_diagrams.csv' AS row
MATCH (p:Procedure {id: row.procedure_id})
MATCH (img:Image {id: row.id})
MERGE (p)-[:ILLUSTRATED_BY]->(img);

LOAD CSV WITH HEADERS FROM 'file:///plant/uploads.csv' AS row
MATCH (img:Image {id: row.id})
MATCH (d:Defect {id: row.defect_id})
MERGE (img)-[s:SHOWS]->(d)
SET s.bbox = CASE WHEN coalesce(row.x1, '') = '' THEN null
                  ELSE [toInteger(row.x1), toInteger(row.y1), toInteger(row.x2), toInteger(row.y2)] END,
    s.annotated_by = row.annotated_by,
    s.annotated_on = row.annotated_on;

LOAD CSV WITH HEADERS FROM 'file:///plant/uploads.csv' AS row
WITH row WHERE coalesce(row.machine_id, '') <> ''
MATCH (img:Image {id: row.id})
MATCH (m:Machine {id: row.machine_id})
MERGE (img)-[:TAKEN_AT]->(m);

LOAD CSV WITH HEADERS FROM 'file:///plant/uploads.csv' AS row
WITH row WHERE coalesce(row.inspection_id, '') <> ''
MATCH (img:Image {id: row.id})
MATCH (i:Inspection {id: row.inspection_id})
MERGE (i)-[:CAPTURED]->(img);

// ============================================================ documents
LOAD CSV WITH HEADERS FROM 'file:///documents/documents.csv' AS row
MATCH (d:Document {id: row.id})
UNWIND [s IN split(coalesce(row.source_ids, ''), '|') WHERE trim(s) <> '' | trim(s)] AS sid
MATCH (src:Source {id: sid})
MERGE (d)-[:CITES]->(src);

LOAD CSV WITH HEADERS FROM 'file:///documents/documents.csv' AS row
MATCH (d:Document {id: row.id})
UNWIND [x IN split(coalesce(row.defect_ids, ''), '|') WHERE trim(x) <> '' | trim(x)] AS did
MATCH (df:Defect {id: did})
MERGE (d)-[:ABOUT]->(df);

LOAD CSV WITH HEADERS FROM 'file:///documents/documents.csv' AS row
MATCH (d:Document {id: row.id})
UNWIND [x IN split(coalesce(row.procedure_ids, ''), '|') WHERE trim(x) <> '' | trim(x)] AS pid
MATCH (p:Procedure {id: pid})
MERGE (d)-[:DESCRIBES]->(p);
