// Showcase 9 - integrity rules in action. Run these ONE AT A TIME.
// Statements marked "EXPECTED TO FAIL" are supposed to be rejected by the database.

// EXPECTED TO FAIL: the uniqueness constraint rejects a second Defect with the same id.
CREATE (:Defect {id: 'DEF-COLD-SHUT', name: 'Duplicate cold shut'});

// MERGE is idempotent: run this twice and there is still only one node.
MERGE (d:Defect {id: 'DEF-DEMO'})
SET d.name = 'Demo defect'
RETURN d.id, d.name;

MATCH (d:Defect {id: 'DEF-DEMO'})
RETURN count(d) AS how_many;

// EXPECTED TO FAIL: a node that still has relationships cannot be deleted without DETACH
// (no dangling relationships = referential integrity).
MATCH (d:Defect {id: 'DEF-COLD-SHUT'})
DELETE d;

// Clean up the demo node (it has no relationships, so DETACH is not even needed).
MATCH (d:Defect {id: 'DEF-DEMO'})
DETACH DELETE d;
