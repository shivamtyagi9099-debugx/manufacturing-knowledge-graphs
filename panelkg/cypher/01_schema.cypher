// Run each statement separately in Neo4j Browser.
CALL db.schema.visualization();
MATCH (n) UNWIND labels(n) AS label RETURN label,count(*) AS records ORDER BY label;
MATCH ()-[r]->() RETURN type(r) AS relationship,count(*) AS connections ORDER BY relationship;
SHOW CONSTRAINTS;
SHOW INDEXES;
