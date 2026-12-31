# Manufacturing knowledge graphs

**Which parts for a rust repair are out of stock?** A document can explain the repair. A graph can follow the connections from the defect to a part number and its inventory record. These two Python projects compare what each source contributes to an answer.

| Project | Question | Evidence |
| --- | --- | --- |
| [PanelKG](panelkg) | Which repair step needs a particular part? | 44 nodes, 67 relationships, four example photos and a small text collection |
| [CastKG](castkg) | Which machine, process settings and possible causes are linked to a defect? | Two simulated production lines, 360 castings, 420 inspections and 94 findings |

Both projects use Neo4j and Cypher. Ollama supplies local embeddings and optional answer generation. The examples use simulated plant and inventory data for teaching.

## Run the offline checks

Use Python 3.11 or newer. Run these commands from the repository root in a POSIX shell. The checks work without a running database or language model.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r castkg/requirements.txt
(cd panelkg && python -m pytest)
(cd castkg && python -m castkg csv-check && python -m pytest)
```

The tests cover broken graph links, inventory consistency, ambiguous defect names, photo attribution, evidence citations and numeric stock answers. The live integration tests require a populated database.

## Query a graph

Start a separate, empty Neo4j 5.26 database for each project. In the chosen project folder create a local `.env` file with `NEO4J_URI`, `NEO4J_USER`, `NEO4J_PASSWORD` and `OLLAMA_URL` for your services. The scripts read these settings from the environment as well. Keep that file private.

For PanelKG, run Ollama with the models below, then build the graph. The last command returns supporting facts directly.

```sh
cd panelkg
ollama pull nomic-embed-text
ollama pull llama3.2:3b
python -m panelkg build
python -m panelkg ask "Which rust repair parts are out of stock?" --mode kg --no-llm
```

To compare text, graph and hybrid retrieval, use `--mode all`. For CastKG, run the following from the repository root with its own database configured.

```sh
cd castkg
python -m castkg build --no-embed
python -m castkg ask "What causes gas porosity?" --mode kg --no-llm
```

## Data and credits

See the [CastKG source catalog](castkg/kg/sources.csv), [plant image records](castkg/kg/plant/uploads.csv) and [PanelKG image credits](panelkg/CREDITS.md). The three uploaded body-panel examples in CastKG come from the PanelCheck collection. The inspection fixtures are synthetic.
