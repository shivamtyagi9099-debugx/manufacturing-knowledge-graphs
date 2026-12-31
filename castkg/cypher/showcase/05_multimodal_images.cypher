// Showcase 5 - the multimodal part: images as nodes, bounding boxes on relationships.

// Images that show a defect, with the bounding box [x1, y1, x2, y2] in pixels.
MATCH (img:Image)-[s:SHOWS]->(d:Defect)
RETURN img.id AS image, img.kind AS kind, d.name AS defect, s.bbox AS bbox, img.file AS file
LIMIT 25;

// From one image to the fix and to the SOP diagram:
// Image -> Defect -> Cause -> Procedure -> SOP diagram (another Image)
MATCH p = (:Image {id: 'IMG-V-261015-04B-1'})-[:SHOWS]->(:Defect)-[:CAUSED_BY]->(:Cause)
          -[:CORRECTED_BY]->(:Procedure)-[:ILLUSTRATED_BY]->(:Image)
RETURN p;

// Where did the image come from? Inspection -> Casting -> Machine -> Die
MATCH p = (i:Inspection)-[:CAPTURED]->(:Image {id: 'IMG-V-261015-04B-1'})
MATCH q = (i)-[:INSPECTED]->(:Casting)-[:CAST_ON]->(:Machine)-[:RUNS]->(:Die)
RETURN p, q;

// Average size of the annotated defect area per defect type (list indexing on a property).
MATCH (:Image)-[s:SHOWS]->(d:Defect)
WHERE s.bbox IS NOT NULL
RETURN d.name AS defect, count(*) AS boxes,
       round(avg((s.bbox[2] - s.bbox[0]) * (s.bbox[3] - s.bbox[1]))) AS avg_area_px
ORDER BY avg_area_px DESC;
