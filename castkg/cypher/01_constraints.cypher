// 01_constraints.cypher - schema rules the database enforces.
//
// A uniqueness constraint (a) rejects a second node with the same id and
// (b) automatically creates a range index on that property, so
// MATCH (d:Defect {id: 'DEF-COLD-SHUT'}) is an index seek, not a label scan.
//
// Note: property-existence and property-type constraints (IS NOT NULL, IS :: STRING)
// are Neo4j Enterprise features. On Community Edition we check "required fields"
// in Python before loading (castkg csv-check) and with cypher/06_checks.cypher.

// ---- knowledge layer
CREATE CONSTRAINT defect_id IF NOT EXISTS FOR (n:Defect) REQUIRE n.id IS UNIQUE;
CREATE CONSTRAINT cause_id IF NOT EXISTS FOR (n:Cause) REQUIRE n.id IS UNIQUE;
CREATE CONSTRAINT parameter_id IF NOT EXISTS FOR (n:ProcessParameter) REQUIRE n.id IS UNIQUE;
CREATE CONSTRAINT procedure_id IF NOT EXISTS FOR (n:Procedure) REQUIRE n.id IS UNIQUE;
CREATE CONSTRAINT method_id IF NOT EXISTS FOR (n:InspectionMethod) REQUIRE n.id IS UNIQUE;
CREATE CONSTRAINT component_id IF NOT EXISTS FOR (n:Component) REQUIRE n.id IS UNIQUE;
CREATE CONSTRAINT part_id IF NOT EXISTS FOR (n:Part) REQUIRE n.id IS UNIQUE;
CREATE CONSTRAINT source_id IF NOT EXISTS FOR (n:Source) REQUIRE n.id IS UNIQUE;

// ---- plant layer (simulated data)
CREATE CONSTRAINT machine_id IF NOT EXISTS FOR (n:Machine) REQUIRE n.id IS UNIQUE;
CREATE CONSTRAINT die_id IF NOT EXISTS FOR (n:Die) REQUIRE n.id IS UNIQUE;
CREATE CONSTRAINT bin_id IF NOT EXISTS FOR (n:Bin) REQUIRE n.id IS UNIQUE;
CREATE CONSTRAINT casting_id IF NOT EXISTS FOR (n:Casting) REQUIRE n.id IS UNIQUE;
CREATE CONSTRAINT inspection_id IF NOT EXISTS FOR (n:Inspection) REQUIRE n.id IS UNIQUE;
CREATE CONSTRAINT image_id IF NOT EXISTS FOR (n:Image) REQUIRE n.id IS UNIQUE;

// ---- text layer and query log
CREATE CONSTRAINT document_id IF NOT EXISTS FOR (n:Document) REQUIRE n.id IS UNIQUE;
CREATE CONSTRAINT chunk_id IF NOT EXISTS FOR (n:Chunk) REQUIRE n.id IS UNIQUE;
CREATE CONSTRAINT qarun_id IF NOT EXISTS FOR (n:QARun) REQUIRE n.id IS UNIQUE;
