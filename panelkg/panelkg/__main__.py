"""Run the body-panel study project: python -m panelkg --help."""
import argparse
import json
import sys
from neo4j.exceptions import Neo4jError, DriverError

from .config import PROJECT_ROOT, load_settings
from .db import Graph
from .graph import build, dataset, stats, validate
from .ollama import OllamaClient
from .retrieval import answer, answer_warnings, evidence_query, retrieve

DEMO_QUESTIONS = [
    "What repair steps and parts are recommended for a scratched body panel?",
    "How should a dented body panel be repaired?",
    "Which rust repair parts are out of stock?",
    "Does a normal body panel need repair steps or parts?",
]
MODE_NAMES = {"kg":"KG-RAG: graph facts", "vector":"Vector RAG: text only", "graph":"GraphRAG: text plus graph"}


def ask(graph,settings,question,mode="kg",no_llm=True):
    client = OllamaClient(settings.ollama_url,settings.llm_timeout_s)
    modes = ["vector","kg","graph"] if mode=="all" else [mode]
    print("\nQuestion:",question,flush=True)
    # Fetch all embeddings before loading the answer model to reduce swaps.
    results = [retrieve(graph,question,m,settings,client) for m in modes]
    for evidence in results:
        print(f"\n=== {MODE_NAMES[evidence.mode]} ===",flush=True)
        print(evidence.context() or "No matching evidence. Name scratch, dent, rust, normal, or a catalog part ID.",flush=True)
        if not no_llm:
            print("\nWriting the answer with the local model; this can take several minutes...",flush=True)
            text,metadata = answer(evidence,client,settings)
            print("\nAnswer:\n"+text,flush=True)
            for warning in answer_warnings(text):
                print("  Review: " + warning,flush=True)
        if evidence.ids:
            print("\nPaste into Neo4j Browser to see these repair connections:\n"+evidence_query(evidence),flush=True)
    return results


def evaluate(graph,settings):
    questions=json.loads((PROJECT_ROOT/'eval/questions.json').read_text())
    client=OllamaClient(settings.ollama_url,settings.llm_timeout_s)
    rows=[]
    for item in questions:
        for mode in ["vector","kg","graph"]:
            result=retrieve(graph,item['question'],mode,settings,client)
            found=[token.lower() in result.context().lower() for token in item['expected']]
            row={"question":item['question'],"mode":mode,"evidence_coverage":sum(found)/len(found)}
            rows.append(row)
            print(f"{mode:6} {row['evidence_coverage']:.0%}  {item['question']}",flush=True)
    target=PROJECT_ROOT/'eval/results';target.mkdir(exist_ok=True)
    (target/'latest.json').write_text(json.dumps(rows,indent=2))
    print("\nThis measures expected evidence in retrieved context, not answer correctness.")
    return rows


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest='command',required=True)
    for name in ['doctor','validate','build','demo','schema','evaluate']: sub.add_parser(name)
    a=sub.add_parser('ask');a.add_argument('question');a.add_argument('--mode',choices=['kg','vector','graph','all'],default='kg');a.add_argument('--no-llm',action='store_true')
    args=parser.parse_args();settings=load_settings()
    client=OllamaClient(settings.ollama_url,settings.llm_timeout_s)
    try:
        with Graph(settings) as graph:
            graph.verify()
            if args.command=='doctor':
                source=dataset()
                print(f"Source ready: {len(source['nodes'])} nodes, {len(source['relationships'])} relationships.")
                print('Neo4j:',graph.verify(),settings.neo4j_uri)
                print('Ollama:',client.version(),settings.ollama_url)
                for model in [settings.embed_model,settings.llm_model]:
                    if not client.has_model(model): raise ValueError(f'Model missing: {model}')
                    print('Model ready:',model)
                if validate(graph): return 1
                print('All good.')
            elif args.command=='build': return 0 if build(graph,settings,client) else 1
            elif args.command=='validate': return 1 if validate(graph) else 0
            elif args.command=='schema':
                nodes,edges=stats(graph)
                for row in nodes: print(f"{row['label']:18} {row['count']}")
                print('TOTAL NODES:',sum(r['count'] for r in nodes))
                for row in edges: print(f"{row['type']:18} {row['count']}")
                print('TOTAL RELATIONSHIPS:',sum(r['count'] for r in edges))
            elif args.command=='ask': ask(graph,settings,args.question,args.mode,args.no_llm)
            elif args.command=='demo':
                for question in DEMO_QUESTIONS: ask(graph,settings,question)
            elif args.command=='evaluate': evaluate(graph,settings)
        return 0
    except (OSError,ValueError,RuntimeError,Neo4jError,DriverError) as error:
        print('PanelKG:',error,file=sys.stderr)
        return 1


if __name__=='__main__': sys.exit(main())
