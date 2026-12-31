// images.cypher - the multimodal "upload a photo" path (python -m castkg register-image)
// and the bounding-box lookup used by show-image.

// name: register_image
// Store-and-label: the photo becomes an Image node; the human label and bounding box
// become a SHOWS relationship; optional links to the machine and the inspection.
MERGE (img:Image {id: $id})
SET img.name = $id,
    img.kind = 'uploaded_photo',
    img.file = $file,
    img.caption = $caption,
    img.width = $width,
    img.height = $height,
    img.synthetic = false,
    img.licence = $licence
WITH img
MATCH (d:Defect {id: $defect_id})
MERGE (img)-[s:SHOWS]->(d)
SET s.bbox = $bbox,
    s.annotated_by = $annotated_by,
    s.annotated_on = $annotated_on
WITH img
OPTIONAL MATCH (m:Machine {id: $machine_id})
FOREACH (_ IN CASE WHEN m IS NULL THEN [] ELSE [1] END | MERGE (img)-[:TAKEN_AT]->(m))
WITH img
OPTIONAL MATCH (i:Inspection {id: $inspection_id})
FOREACH (_ IN CASE WHEN i IS NULL THEN [] ELSE [1] END | MERGE (i)-[:CAPTURED]->(img))
RETURN img.id AS id;

// name: image_boxes
MATCH (img:Image {id: $id})
OPTIONAL MATCH (img)-[s:SHOWS]->(d:Defect)
RETURN img.file AS file, img.caption AS caption, collect({defect: d.name, bbox: s.bbox}) AS boxes;

// name: defect_exists
MATCH (d:Defect {id: $id})
RETURN d.name AS name;

// name: machine_exists
MATCH (m:Machine {id: $id})
RETURN m.id AS id;

// name: inspection_exists
MATCH (i:Inspection {id: $id})
RETURN i.id AS id;
