from unittest.mock import Mock
import pytest
from player_graph.chatbot import pipeline,narrative
from player_graph.chatbot.linking import link


def test_compact_degea_alias_resolves_to_actual_player():
 g=Mock(run=Mock(return_value=[{'name':'David de Gea','labels':['Person'],'aliases':['De Gea'],'degree':10}]))
 assert link(g,'đến degea')=={'person':'David de Gea'}

@pytest.mark.parametrize('q',['từ salah đến degea phải đi qua những ai','Salah và De Gea nối với nhau qua những ai?','Đường đi giữa Salah và De Gea'])
def test_path_requires_two_endpoints_and_keeps_computed_order(monkeypatch,q):
 monkeypatch.setattr(pipeline,'link',lambda g,q, **_:{'person':'Mohamed Salah','other':'David de Gea'})
 monkeypatch.setattr(pipeline.agent,'param_types',lambda g,p:{k:'Person' for k in p})
 g=Mock(run=Mock(return_value=[{'names':['Mohamed Salah','Edin Džeko','David de Gea']}]))
 r=pipeline.ask(None,g,q)
 assert r['tool']=='path_between'
 assert [row['name'] for row in r['rows']]==['Mohamed Salah','Edin Džeko','David de Gea']
 writer=Mock()
 out=narrative.compose(writer,q,r,{},[])
 writer.complete.assert_not_called()
 assert 'Mohamed Salah → Edin Džeko → David de Gea' in out['answer']


def test_missing_path_endpoint_cannot_become_unrelated_plan(monkeypatch):
 monkeypatch.setattr(pipeline,'link',lambda g,q, **_:{'person':'Mohamed Salah'})
 monkeypatch.setattr(pipeline.agent,'param_types',lambda g,p:{'person':'Person'})
 g=Mock()
 r=pipeline.ask(None,g,'từ salah đến tên chưa biết qua những ai')
 assert not r['ok'] and r['stage']=='path'
 g.run.assert_not_called()
