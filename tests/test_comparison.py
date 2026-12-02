from unittest.mock import Mock
import pytest
from player_graph.chatbot import comparison, narrative, pipeline

@pytest.mark.parametrize('q', ['giữa salah và hary kane ai có nhiều đồng đội hơn','So sánh số đồng đội của Salah và Kane'])
def test_more_than_comparisons_count_each_side_in_pipeline_compare(monkeypatch,q):
    # pipeline.compare() is the main comparison path; comparison.py answers the "ít … hơn" questions.
    monkeypatch.setattr(comparison.agent,'param_types',lambda g,p:{k:'Person' for k in p})
    counts={'Mohamed Salah':143,'Harry Kane':113}
    g=Mock(run=Mock(side_effect=lambda cypher,params=None:[{'count':counts[params['other' if '$other' in cypher else 'person']]}]))
    monkeypatch.setattr(pipeline,'link',lambda g,q, **_:{'person':'Mohamed Salah','other':'Harry Kane'})
    r=pipeline.ask(None,g,q)
    assert r['ok'] and r['route']=='compare'
    assert r['rows']==[{'name':'Mohamed Salah','count':143},{'name':'Harry Kane','count':113}]
    assert '**Mohamed Salah** nhiều hơn 30' in r['answer']


@pytest.mark.parametrize('q', ['Salah hay Kane có ít đồng đội hơn?'])
def test_independent_counts_replace_common_teammate_intersection(monkeypatch,q):
    monkeypatch.setattr(comparison.agent,'param_types',lambda g,p:{k:'Person' for k in p})
    g=Mock(run=Mock(return_value=[{'name':'Harry Kane','count':113},{'name':'Mohamed Salah','count':143}]))
    monkeypatch.setattr(pipeline,'link',lambda g,q, **_:{'person':'Mohamed Salah','other':'Harry Kane'})
    r=pipeline.ask(None,g,q)
    assert r['tool']=='compare_counts'
    assert r['rows']==[{'name':'Mohamed Salah','count':143},{'name':'Harry Kane','count':113}]
    assert '30' in r['answer']
    assert 'count(DISTINCT related.canonical_name)' in r['query']
    writer=Mock(side_effect=AssertionError('Comparison must preserve exact computed counts'))
    assert narrative.compose(writer,q,r,{},[])['answer']==r['answer']
    winner='Harry Kane' if 'ít' in q else 'Mohamed Salah'
    assert f'**{winner}** có' in r['answer']


def test_equal_counts_do_not_invent_a_winner():
    r={'args':{'metric':'teammates','prefer_fewer':False},'rows':[{'name':'A','count':5},{'name':'B','count':5}]}
    assert 'bằng nhau' in comparison.answer(r)


def test_common_teammates_question_keeps_existing_intersection_route():
    assert not comparison.detect('Salah và Kane có bao nhiêu đồng đội chung?')


def test_ambiguous_comparison_never_runs_a_count(monkeypatch):
    g=Mock();monkeypatch.setattr(comparison.agent,'param_types',lambda g,p:{'person':'Person'})
    r=comparison.execute(g,'Salah có nhiều đồng đội hơn ai?',{'person':'Mohamed Salah'})
    assert not r['ok']
    g.run.assert_not_called()
