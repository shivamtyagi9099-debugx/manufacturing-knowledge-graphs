// Core graph: the same five node types as the original PanelCheck project.
MATCH p=(:ObjectType)-[:CAN_HAVE]->(:Defect) RETURN p;
MATCH p=(:Defect)-[:HAS_REPAIR_STEP|MAY_REQUIRE|HAS_INVENTORY*1..2]->() RETURN p;

// Read-only: scratch repair steps in order.
MATCH (:Defect {class_name:'scratch'})-[r:HAS_REPAIR_STEP]->(s:RepairStep)
RETURN r.position AS step,s.instruction AS instruction ORDER BY step;

// Read-only: rust parts and simulated inventory.
MATCH (:Defect {class_name:'rust'})-[:MAY_REQUIRE]->(p:Part)-[:HAS_INVENTORY]->(i:InventoryRecord)
RETURN p.part_id AS part,p.part_name AS name,i.fake_stock_quantity AS quantity,
       i.availability_status AS status,i.mock_price AS mock_price ORDER BY part;

// Read-only: zero-stock items.
MATCH (p:Part)-[:HAS_INVENTORY]->(i:InventoryRecord)
WHERE i.fake_stock_quantity=0
RETURN p.part_id AS part,p.part_name AS name,i.availability_status AS status;

// Read-only: normal should return zero repair steps and zero parts.
MATCH (d:Defect {class_name:'normal'})
OPTIONAL MATCH (d)-[:HAS_REPAIR_STEP]->(s:RepairStep)
OPTIONAL MATCH (d)-[:MAY_REQUIRE]->(p:Part)
RETURN count(DISTINCT s) AS repair_steps,count(DISTINCT p) AS parts;

// Read-only: one recorded image label (not image classification).
MATCH p=(i:Image {id:'IMG-SCRATCH'})-[:SHOWS]->(d:Defect) RETURN p;

// Read-only: documents, chunks, and their linked defect.
MATCH p=(:Document)-[:HAS_CHUNK]->(:Chunk)-[:MENTIONS]->(:Defect) RETURN p;
