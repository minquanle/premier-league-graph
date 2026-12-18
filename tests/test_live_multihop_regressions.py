from unittest.mock import Mock
import json
from player_graph.chatbot import agent, linking, selections, verify, pipeline


def test_under_coach_name_remains_an_explicit_anchor():
    graph = Mock(run=Mock(return_value=[
        {'name':'Chelsea','aliases':[],'labels':['Club'],'degree':100},
        {'name':'José Mourinho','aliases':['Mourinho'],'labels':['Person'],'degree':100}]))
    params = linking.link(graph, 'Trong số các cầu thủ từng được Chelsea cho mượn đến, ai từng chơi dưới quyền Mourinho?')
    assert set(params.values()) == {'Chelsea', 'José Mourinho'}


def test_agent_clause_is_not_a_reference_to_a_previous_group():
    graph = Mock()
    question = 'Các CLB mà đồng đội của những cầu thủ do Mino Raiola đại diện từng thi đấu là những CLB nào?'
    assert selections.followup(question, {}, [], graph) is None
    graph.run.assert_not_called()


def test_actual_previous_group_reference_still_requests_clarification_without_context():
    result = selections.followup('Những cầu thủ đó từng thi đấu cho những CLB nào?', {}, [], Mock())
    assert result['route'] == 'clarification'


def test_unaccented_agent_clause_is_self_contained():
    question = 'cac clb ma dong doi cua nhung cau thu do mino raiola dai dien tung thi dau la nhung clb nao'
    assert selections.followup(question, {}, [], Mock()) is None


def test_missing_named_anchor_can_be_repaired_without_long_thinking(monkeypatch):
    monkeypatch.setattr(agent, 'param_types', lambda *a: {'club':'Club','person':'Person'})
    monkeypatch.setattr('player_graph.chatbot.verify.effective_roles', lambda *a: {})
    wrong = {'chains':[{'from':'club','hops':['players_loaned_in','coaches_of_player']}],'output':'list'}
    right = {'chains':[{'from':'club','hops':['players_loaned_in']},
                       {'from':'person','hops':['players_coached']}],'output':'list'}
    client = Mock(complete=Mock(side_effect=[{'content':json.dumps(p)} for p in (wrong,right)]))
    result = agent.generate_v3(client, Mock(run=Mock(return_value=[{'name':'A'}])),
        'Ai từng được cho mượn tới Chelsea và chơi dưới quyền Mourinho?',
        {'club':'Chelsea','person':'José Mourinho'})
    assert result['plan'] == right and result['checks'] == []
    assert not result['escalated'] and client.complete.call_count == 2
    assert not client.complete.call_args.kwargs.get('thinking')


def test_intersection_must_not_mix_coaches_with_requested_players():
    plan = {'chains':[{'from':'club','hops':['players_loaned_in','coaches_of_player']},
                      {'from':'person','hops':['players_coached']}],'output':'list'}
    problems = verify.check_plan(plan,
        'Trong số các cầu thủ từng được Chelsea cho mượn đến, ai từng chơi dưới quyền Mourinho?',
        {'club':'Chelsea','person':'José Mourinho'}, {'club':'Club','person':'Person'}, {}, agent.HOPS)
    assert any(p.startswith('V6:') for p in problems)


def test_ambiguous_loan_direction_offers_complete_clarified_question(monkeypatch):
    def linked(graph, q, corrections=None, mentions=None):
        if mentions is not None:
            mentions.extend([('Chelsea','Chelsea','Club'),('Mourinho','José Mourinho','Person')])
        return {'club':'Chelsea','person':'José Mourinho'}
    monkeypatch.setattr(pipeline, 'link', linked)
    client = Mock()
    r = pipeline.ask(client, Mock(), 'Trong số các cầu thủ từng được Chelsea cho mượn đến, ai từng chơi dưới quyền Mourinho?')
    assert r['stage'] == 'loan_direction' and r['route'] == 'clarification'
    assert 'được cho mượn tới Chelsea' in r['followups'][0]
    assert 'Mourinho' in r['followups'][0]
    client.complete.assert_not_called()
