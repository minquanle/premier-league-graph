import pytest
from unittest.mock import Mock
from player_graph.chatbot import conversation
from player_graph.chatbot.memory import ConversationStore


def test_clarifying_two_clubs_keeps_comparison_metric(tmp_path,monkeypatch):
    names={'club':'Liverpool','other':'Manchester United'}
    monkeypatch.setattr(conversation,'link',lambda g,q:names)
    monkeypatch.setattr(conversation.agent,'param_types',lambda g,p:{k:'Club' for k in p})
    captured=[]
    def ask(c,g,q,params=None):
        captured.append(q)
        return {'ok':True,'route':'analytics','tool':'compare_counts','params':names,'args':{'metric':'players_at_club','prefer_fewer':False},'rows':[{'name':'Liverpool','count':5},{'name':'Manchester United','count':6}]}
    monkeypatch.setattr(conversation.pipeline,'ask',ask)
    s=conversation.ConversationService(ConversationStore(tmp_path/'chat.db'))
    ident=s.store.create()['id']
    s.store.append(ident,'liver và quỷ đỏ đội nào có nhiều cầu thủ hơn',{'ok':False,'stage':'comparison'}, {'pending_comparison':'liver và quỷ đỏ đội nào có nhiều cầu thủ hơn'})
    r=s.respond('liver và mu',ident,graph=object(),client=Mock())
    assert 'nhiều cầu thủ hơn' in captured[0]
    assert 'Liverpool và Manchester United' in captured[0]
    assert r['tool']=='compare_counts'
