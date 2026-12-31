// 02_nodes.cypher - create every node from the CSV files in kg/.
//
// Each statement reads one CSV with LOAD CSV and uses MERGE on the business key
// `id`, so the script is idempotent: running it twice does not create duplicates.
// LOAD CSV returns every field as a STRING, so numbers, dates and lists are
// converted here (toInteger, date(), split()).
//
// Paths are relative to Neo4j's import folder. docker-compose.yml mounts kg/
// there. The Python loader (python -m castkg build) runs exactly these statements,
// but streams the CSV rows itself (UNWIND $rows AS row), so it also works with
// Neo4j Desktop without copying files.

// ============================================================ sources
LOAD CSV WITH HEADERS FROM 'file:///sources.csv' AS row
MERGE (s:Source {id: row.id})
SET s.name = row.title,
    s.title = row.title,
    s.author = row.author,
    s.publisher = row.publisher,
    s.year = row.year,
    s.url = row.url,
    s.licence = row.licence,
    s.kind = row.kind,
    s.accessed = row.accessed;

// ============================================================ knowledge layer
LOAD CSV WITH HEADERS FROM 'file:///knowledge/defects.csv' AS row
WITH row, CASE WHEN coalesce(row.aliases, '') = '' THEN [] ELSE [a IN split(row.aliases, '|') | trim(a)] END AS aliases
MERGE (n:Defect {id: row.id})
SET n.name = row.name,
    n.aliases = aliases,
    n.category = row.category,
    n.location = row.location,
    n.description = row.description,
    n.search_text = reduce(t = row.name, a IN aliases | t + ' | ' + a);

LOAD CSV WITH HEADERS FROM 'file:///knowledge/causes.csv' AS row
WITH row, CASE WHEN coalesce(row.aliases, '') = '' THEN [] ELSE [a IN split(row.aliases, '|') | trim(a)] END AS aliases
MERGE (n:Cause {id: row.id})
SET n.name = row.name,
    n.aliases = aliases,
    n.description = row.description,
    n.search_text = reduce(t = row.name, a IN aliases | t + ' | ' + a);

LOAD CSV WITH HEADERS FROM 'file:///knowledge/parameters.csv' AS row
WITH row, CASE WHEN coalesce(row.aliases, '') = '' THEN [] ELSE [a IN split(row.aliases, '|') | trim(a)] END AS aliases
MERGE (n:ProcessParameter {id: row.id})
SET n.name = row.name,
    n.aliases = aliases,
    n.unit = row.unit,
    n.description = row.description,
    n.search_text = reduce(t = row.name, a IN aliases | t + ' | ' + a);

LOAD CSV WITH HEADERS FROM 'file:///knowledge/procedures.csv' AS row
WITH row, CASE WHEN coalesce(row.aliases, '') = '' THEN [] ELSE [a IN split(row.aliases, '|') | trim(a)] END AS aliases
MERGE (n:Procedure {id: row.id})
SET n.name = row.name,
    n.aliases = aliases,
    n.kind = row.kind,
    n.steps = row.steps,
    n.search_text = reduce(t = row.name, a IN aliases | t + ' | ' + a);

LOAD CSV WITH HEADERS FROM 'file:///knowledge/inspection_methods.csv' AS row
WITH row, CASE WHEN coalesce(row.aliases, '') = '' THEN [] ELSE [a IN split(row.aliases, '|') | trim(a)] END AS aliases
MERGE (n:InspectionMethod {id: row.id})
SET n.name = row.name,
    n.aliases = aliases,
    n.finds = row.finds,
    n.description = row.description,
    n.search_text = reduce(t = row.name, a IN aliases | t + ' | ' + a);

LOAD CSV WITH HEADERS FROM 'file:///knowledge/components.csv' AS row
WITH row, CASE WHEN coalesce(row.aliases, '') = '' THEN [] ELSE [a IN split(row.aliases, '|') | trim(a)] END AS aliases
MERGE (n:Component {id: row.id})
SET n.name = row.name,
    n.aliases = aliases,
    n.description = row.description,
    n.process = row.process,
    n.search_text = reduce(t = row.name, a IN aliases | t + ' | ' + a);

LOAD CSV WITH HEADERS FROM 'file:///knowledge/parts.csv' AS row
WITH row, CASE WHEN coalesce(row.aliases, '') = '' THEN [] ELSE [a IN split(row.aliases, '|') | trim(a)] END AS aliases
MERGE (n:Part {id: row.id})
SET n.name = row.name,
    n.aliases = aliases,
    n.unit_cost_inr = toInteger(row.unit_cost_inr),
    n.lead_time_days = toInteger(row.lead_time_days),
    n.simulated = (row.simulated = 'true'),
    n.search_text = reduce(t = row.id + ' | ' + row.name, a IN aliases | t + ' | ' + a);

// ============================================================ plant layer (simulated)
LOAD CSV WITH HEADERS FROM 'file:///plant/machines.csv' AS row
MERGE (m:Machine {id: row.id})
SET m.name = row.name,
    m.line = row.line,
    m.model = row.model,
    m.tonnage_t = toInteger(row.tonnage_t),
    m.product = row.product,
    m.commissioned = toInteger(row.commissioned),
    m.process = row.process,
    m.simulated = true,
    m.search_text = row.id + ' | ' + row.name + ' | ' + row.line;

LOAD CSV WITH HEADERS FROM 'file:///plant/dies.csv' AS row
MERGE (d:Die {id: row.id})
SET d.name = row.id,
    d.product = row.product,
    d.product_name = row.product_name,
    d.rated_life_shots = toInteger(row.rated_life_shots),
    d.shots_to_date = toInteger(row.shots_to_date),
    d.last_maintenance = date(row.last_maintenance),
    d.simulated = true,
    d.search_text = row.id + ' | ' + row.product_name;

LOAD CSV WITH HEADERS FROM 'file:///plant/bins.csv' AS row
MERGE (b:Bin {id: row.id})
SET b.name = row.id,
    b.warehouse = row.warehouse,
    b.aisle = row.aisle,
    b.rack = row.rack,
    b.level = row.level,
    b.search_text = row.id + ' | ' + row.warehouse;

LOAD CSV WITH HEADERS FROM 'file:///plant/castings.csv' AS row
MERGE (c:Casting {id: row.id})
SET c.name = row.id,
    c.product = row.product,
    c.cast_date = date(row.cast_date),
    c.shift = row.shift,
    c.simulated = true;

LOAD CSV WITH HEADERS FROM 'file:///plant/inspections.csv' AS row
MERGE (i:Inspection {id: row.id})
SET i.name = row.id,
    i.date = date(row.date),
    i.shift = row.shift,
    i.inspector = row.inspector,
    i.result = row.result,
    i.notes = row.notes,
    i.simulated = true;

LOAD CSV WITH HEADERS FROM 'file:///plant/inspection_images.csv' AS row
MERGE (img:Image {id: row.id})
SET img.name = row.id,
    img.kind = row.kind,
    img.file = row.file,
    img.caption = row.caption,
    img.width = toInteger(row.width),
    img.height = toInteger(row.height),
    img.synthetic = (row.synthetic = 'true'),
    img.licence = row.licence;

LOAD CSV WITH HEADERS FROM 'file:///plant/sop_diagrams.csv' AS row
MERGE (img:Image {id: row.id})
SET img.name = row.id,
    img.kind = 'sop_diagram',
    img.file = row.file,
    img.caption = row.caption,
    img.width = toInteger(row.width),
    img.height = toInteger(row.height),
    img.synthetic = false,
    img.licence = row.licence;

// Photos registered by the team with: python -m castkg register-image ...
LOAD CSV WITH HEADERS FROM 'file:///plant/uploads.csv' AS row
MERGE (img:Image {id: row.id})
SET img.name = row.id,
    img.kind = 'uploaded_photo',
    img.file = row.file,
    img.caption = row.caption,
    img.width = toInteger(row.width),
    img.height = toInteger(row.height),
    img.synthetic = false,
    img.licence = row.licence;

// ============================================================ text layer (documents; chunks are added by Python)
LOAD CSV WITH HEADERS FROM 'file:///documents/documents.csv' AS row
MERGE (d:Document {id: row.id})
SET d.name = row.title,
    d.title = row.title,
    d.kind = row.kind,
    d.file = row.file;
