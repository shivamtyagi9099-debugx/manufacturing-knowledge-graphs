# PanelKG

**Which rust repair part is out of stock?** The [study note](data/documents/rust.md) names three related items. Following the part IDs to the simulated inventory reveals that the coating kit, `SIM-RUS-002`, has a quantity of **zero**.

This small graph makes it possible to inspect each step of retrieval. The same question can run against text passages, structured graph facts, or both. The answer checker flags a common failure where a model prints a status such as `out_of_stock` in a numeric quantity field.

| Start here | What to inspect |
| --- | --- |
| [Cypher examples](cypher/02_body_panel_demo.cypher) | How defects connect to steps, parts and stock |
| [Retrieval code](panelkg/retrieval.py) | How the question becomes a set of facts and passages |
| [Evaluation questions](eval/questions.json) | Which IDs, quantities and statuses the retrieved evidence should contain |
| [Tests](tests/test_panelkg.py) | Checks for broken links, image attribution and unsupported answers |

[Run the project](../README.md) · [Example image credits](CREDITS.md) · [Explore CastKG](../castkg)
