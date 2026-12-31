# CastKG

**Where are the spare parts for a blister defect stored?** A single defect can have several causes. Each cause leads to different procedures, parts and warehouse bins. CastKG uses a Neo4j graph to retrieve those connections alongside the technical notes that explain them.

The demo combines a [source catalog](kg/sources.csv), [domain knowledge](kg/knowledge) and [simulated plant records](kg/plant). Each question in the [evaluation file](eval/questions.yaml) lists expected facts. Comparing those facts with the retrieved evidence and the final answer helps separate retrieval errors from generation errors.

## Explore the graph

- [Trace a defect to possible causes](cypher/showcase/02_knowledge_paths.cypher)
- [Compare findings across machines](cypher/showcase/03_plant_analytics.cypher)
- [Find spare parts and warehouse bins](cypher/showcase/04_inventory.cypher)
- [Inspect the evidence behind a record](cypher/showcase/06_provenance.cypher)

Use the data for demonstration only. Inspections, stock levels and operating procedures describe a simulated plant.

[Run the project](../README.md) · [Data checks](castkg/csv_check.py) · [Explore PanelKG](../panelkg)
