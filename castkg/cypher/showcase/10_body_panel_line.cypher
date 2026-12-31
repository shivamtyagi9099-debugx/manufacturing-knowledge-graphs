// Showcase 10 - the body panel line PL-01: Shivam's PanelCheck catalog inside CastKG.
// PanelCheck answered "defect -> repair steps, parts, stock". CastKG stores the same facts in its own
// schema and adds the "why" (causes) and the "where" (which component of PL-01 is not OK).

// 1. The PanelCheck part of the graph: Defect -REPAIRED_BY-> Procedure -REQUIRES-> Part -STOCKED_IN-> Bin
MATCH p = (d:Defect)-[:REPAIRED_BY]->(:Procedure)-[:REQUIRES]->(:Part)-[:STOCKED_IN]->(:Bin)
WHERE d.id IN ['DEF-SCRATCH', 'DEF-DENT', 'DEF-RUST']
RETURN p;

// 2. The same as a table, with the stock status worked out from the quantity (not stored).
MATCH (d:Defect)-[:REPAIRED_BY]->(pr:Procedure)-[rq:REQUIRES]->(pt:Part)-[s:STOCKED_IN]->(b:Bin)
WHERE d.id IN ['DEF-SCRATCH', 'DEF-DENT', 'DEF-RUST']
RETURN d.name AS defect, pr.name AS rework, pt.id AS part, pt.name AS name, rq.qty AS need,
       s.qty_on_hand AS on_hand,
       CASE WHEN s.qty_on_hand = 0 THEN 'OUT OF STOCK'
            WHEN s.qty_on_hand < s.reorder_level THEN 'below reorder level'
            ELSE 'in stock' END AS stock_status,
       b.id AS bin
ORDER BY defect, part;

// 3. What CastKG adds: the cause, and the component of PL-01 that is not OK (same join as DCM-02).
MATCH p = (d:Defect)-[:CAUSED_BY]->(:Cause)-[:ORIGINATES_IN]->(k:Component)<-[e:EQUIPPED_WITH]-(:Machine {id: 'PL-01'})
WHERE d.id IN ['DEF-SCRATCH', 'DEF-DENT', 'DEF-RUST'] AND e.status <> 'ok'
RETURN p;

// 4. Provenance: which facts came from the PanelCheck catalog, and which from public sources.
MATCH (d:Defect)-[r]->()
WHERE d.id IN ['DEF-SCRATCH', 'DEF-DENT', 'DEF-RUST'] AND r.src IS NOT NULL
UNWIND r.src AS source
RETURN source, type(r) AS fact, count(*) AS facts
ORDER BY source, fact;

// 5. Shivam's example photos (whole-image class labels, so no bounding box).
MATCH (img:Image)-[s:SHOWS]->(d:Defect)
WHERE img.id STARTS WITH 'IMG-PC-'
RETURN img.id AS image, d.name AS defect, s.annotated_by AS labelled_by, img.licence AS licence, img.file AS file
ORDER BY image;
