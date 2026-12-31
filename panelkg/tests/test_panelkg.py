import copy
import hashlib
import json
from collections import Counter

import pytest

from panelkg.config import load_settings
from panelkg.graph import DATA, build, dataset, validate
from panelkg.retrieval import ALIASES, Evidence, analyse, answer_warnings, evidence_query, retrieve


def test_original_core_catalog_and_normal_rule():
    source=dataset()
    core=Counter(n['label'] for n in source['nodes'] if n['label'] in {'ObjectType','Defect','RepairStep','Part','InventoryRecord'})
    assert core == {'ObjectType':1,'Defect':4,'RepairStep':9,'Part':7,'InventoryRecord':7}
    assert not any(r['start']=='DEF-NORMAL' and r['type'] in {'HAS_REPAIR_STEP','MAY_REQUIRE'} for r in source['relationships'])
    catalog=json.loads((DATA/'panel_catalog.json').read_text())
    by_id={n['id']:n['properties'] for n in source['nodes']}
    for defect in catalog['defects']:
        for p in defect['parts']:
            assert by_id['INV-'+p['part_id']]['fake_stock_quantity']==p['fake_stock_quantity']
            assert by_id['INV-'+p['part_id']]['mock_price']==p['mock_price']


@pytest.mark.parametrize('question,classes,parts',[
    ('How do I repair scratches?',['scratch'],[]),
    ('Compare a dented and rusty panel.',['dent','rust'],[]),
    ('Does an undamaged panel need repairs?',['normal'],[]),
    ('Is sim-rus-002 available?',[],['SIM-RUS-002']),
    ('What does IMG-SCRATCH show?',['scratch'],[]),
])
def test_question_linking(question,classes,parts):
    assert analyse(question)==(classes,parts)


def test_source_rejects_dangling_relationship(monkeypatch,tmp_path):
    import panelkg.graph as module
    bad=copy.deepcopy(dataset());bad['relationships'][0]['end']='NOT-A-NODE'
    (tmp_path/'graph.json').write_text(json.dumps(bad))
    monkeypatch.setattr(module,'DATA',tmp_path)
    with pytest.raises(ValueError,match='invalid relationship'): module.dataset()


def test_photo_attribution_and_checksums_are_retained():
    photos=json.loads((DATA/'image_attribution.json').read_text())
    assert len(photos)==4
    for photo in photos:
        assert photo['licence'] and photo['source_url'] and photo['attribution']
        assert hashlib.sha256((DATA/photo['copied_file']).read_bytes()).hexdigest()==photo['checksum']


def test_evidence_query_never_includes_arbitrary_ids():
    e=Evidence('kg','question',ids=['DEF-RUST',"x') DETACH DELETE (n)"])
    query=evidence_query(e)
    assert 'DEF-RUST' in query and 'DELETE' not in query


def test_observed_model_status_quantity_mixup_is_flagged():
    text='The stock quantity and price of SIM-RUS-002 are:\n* Quantity: out_of_stock\n* Price: INR 1399'
    warnings=answer_warnings(text)
    assert len(warnings)==2
    assert 'numeric quantity' in warnings[0]
    assert 'citations' in warnings[1]


def test_cited_numeric_quantity_does_not_raise_those_warnings():
    assert answer_warnings('SIM-RUS-002 has quantity: 0 and mock price INR 1399 [F2].')==[]


def test_pure_missing_evidence_refusal_needs_no_fact_citation():
    assert answer_warnings('I cannot answer the question as the evidence does not provide this information.')==[]


@pytest.fixture
def live_graph():
    from panelkg.db import Graph
    with Graph(load_settings()) as graph:
        graph.verify()
        yield graph


@pytest.mark.live
def test_live_source_and_embeddings_match(live_graph):
    assert validate(live_graph,log=lambda *a:None)==[]


@pytest.mark.live
def test_live_stock_quantity_price_and_normal_no_parts(live_graph):
    s=load_settings()
    stock=retrieve(live_graph,'What is the stock and price of SIM-RUS-002?','kg',s)
    assert 'out_of_stock' in stock.context() and 'quantity=0' in stock.context() and '1399' in stock.context()
    assert 'SIM-RUS-001' not in stock.context()
    normal=retrieve(live_graph,'Does a normal panel need repairs or parts?','kg',s)
    assert 'no repair steps or parts' in normal.context()
    assert 'SIM-' not in normal.context()
    assert live_graph.read(evidence_query(normal))


@pytest.mark.live
def test_live_ordered_steps_and_photo_label(live_graph):
    e=retrieve(live_graph,'What repair steps apply to a scratch?','kg',load_settings())
    text=e.context()
    assert text.index('scratch-step-01')<text.index('scratch-step-02')<text.index('scratch-step-03')
    image=retrieve(live_graph,'What does image IMG-DENT show?','kg',load_settings())
    assert 'IMG-DENT' in image.context() and 'Human-reviewed' in image.context()


@pytest.mark.live
def test_live_unknown_question_does_not_guess(live_graph):
    assert not retrieve(live_graph,'What is the battery capacity?','kg',load_settings()).facts


@pytest.mark.live
def test_live_vector_and_hybrid_retrieve_evidence(live_graph):
    from panelkg.ollama import OllamaClient
    s=load_settings();client=OllamaClient(s.ollama_url,s.llm_timeout_s)
    vector=retrieve(live_graph,'Which rust repair part is out of stock?','vector',s,client)
    assert vector.chunks and not vector.facts
    assert 'quantity=0' not in vector.context() and '1399' not in vector.context()
    hybrid=retrieve(live_graph,'Which rust repair part is out of stock?','graph',s,client)
    assert hybrid.chunks and 'SIM-RUS-002' in hybrid.context() and 'quantity=0' in hybrid.context()


@pytest.mark.live
def test_live_second_build_preserves_embeddings_and_counts(live_graph):
    before=live_graph.read('MATCH (c:Chunk) RETURN c.id AS id,c.embedding AS embedding ORDER BY id')
    assert build(live_graph,load_settings(),log=lambda *a:None)
    after=live_graph.read('MATCH (c:Chunk) RETURN c.id AS id,c.embedding AS embedding ORDER BY id')
    assert before==after
    assert validate(live_graph,log=lambda *a:None)==[]
