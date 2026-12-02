from unittest.mock import Mock
import pytest
from player_graph.chatbot import pipeline

@pytest.mark.parametrize('check',['V1: unused other','V3: missing coaching relation','V5: wrong answer type'])
def test_incomplete_multihop_plan_never_becomes_answer(monkeypatch,check):
 monkeypatch.setattr(pipeline,'link',lambda g,q, **_:{'person':'Harry Kane'})
 monkeypatch.setattr(pipeline.agent,'generate_v3',lambda *a,**kw:{'ok':True,'checks':[check]})
 out=pipeline.ask(Mock(),Mock(),'Các đồng đội của Harry Kane từng được ai huấn luyện?')
 assert not out['ok'] and out['stage']=='verification'
 assert not out.get('rows')


def test_from_prefix_does_not_hide_player_surname():
 from player_graph.chatbot.linking import link
 g=Mock(run=Mock(return_value=[{'name':'Harry Kane','aliases':[],'labels':['Person'],'degree':20}]))
 assert link(g,'Từ Kane đến Saka')=={'person':'Harry Kane'}


def test_other_clubs_excludes_anchor_before_counting_and_pagination(monkeypatch):
 monkeypatch.setattr(pipeline,'link',lambda g,q, **_:{'club':'Liverpool'})
 monkeypatch.setattr(pipeline.agent,'param_types',lambda g,p:{'club':'Club'})
 plan={'chains':[{'from':'club','hops':['managers_of_club','clubs_managed']}],'output':'list'}
 query,_=pipeline.agent.compile_plan(plan,{'club':'Club'},20)
 monkeypatch.setattr(pipeline.agent,'generate_v3',lambda *a,**kw:{'ok':True,'plan':plan,'query':query,'rows':[{'name':'Liverpool'}],'checks':[],'provenance':{'kind':'aggregate'}})
 monkeypatch.setattr(pipeline.agent,'trace',lambda *a:[{'count':3}])
 monkeypatch.setattr(pipeline.portrait,'plan_edges',lambda *a:[])
 g=Mock(run=Mock(side_effect=[[{'name':'Chelsea'}],[{'count':2}]]))
 r=pipeline.ask(None,g,'HLV Liverpool từng dẫn dắt những CLB nào khác?')
 assert r['total']==2 and r['rows']==[{'name':'Chelsea'}]
 assert 'WHERE NOT ans.canonical_name IN $excluded_anchors' in r['query']
 assert g.run.call_args_list[0].args[1]['excluded_anchors']==['Liverpool']
