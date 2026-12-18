"""Regressions found by the v4 chatbot benchmark (reports/chatbot_benchmark_v4_20261203_0019.json)."""
import json
from unittest.mock import Mock

import pytest

from player_graph.chatbot import aggregation, analytics, pipeline, selections, verify
from player_graph.chatbot.linking import link


# 1. An unknown name must not turn into a whole-graph count filter.
@pytest.mark.parametrize('question', ['Johnny Bravoson từng chơi cho những CLB nào?',
                                      'Nguyễn Quang Hải từng thi đấu cho CLB nào ở Ngoại hạng Anh?',
                                      'HLV nào bị sa thải nhiều lần nhất?'])
def test_model_count_filter_is_refused_for_lookups_and_uncounted_relations(question):
    args = {'metric': 'clubs_played_for', 'min_count': 1, 'max_count': 100, 'limit': 100, 'count_only': False}
    client = Mock(complete=Mock(return_value={'content': json.dumps({'tool': 'filter_by_count', 'args': args})}))
    with pytest.raises(ValueError):
        analytics.choose_tool(client, question, {})


@pytest.mark.parametrize('question', ['Cầu thủ nào có nhiều đồng đội nhất?', 'Có bao nhiêu HLV dẫn dắt 3 CLB trở lên?'])
def test_count_questions_still_fit(question):
    assert aggregation.fits(question)


def test_unknown_person_is_named_in_the_answer(monkeypatch):
    monkeypatch.setattr(pipeline, 'link', lambda g, q, **_: {})
    monkeypatch.setattr(pipeline, 'suggestions', lambda g, p: [])
    args = {'metric': 'clubs_played_for', 'min_count': 1, 'max_count': 100, 'limit': 100, 'count_only': False}
    client = Mock(complete=Mock(return_value={'content': json.dumps({'tool': 'filter_by_count', 'args': args})}))
    graph = Mock()
    r = pipeline.ask(client, graph, 'Johnny Bravoson từng chơi cho những CLB nào?')
    assert not r['ok'] and r['stage'] == 'linking' and '**Johnny Bravoson**' in r['message']
    graph.run.assert_not_called()


@pytest.mark.parametrize('question,name', [('Johnny Bravoson từng chơi cho những CLB nào?', 'Johnny Bravoson'),
                                           ('Nguyễn Quang Hải từng thi đấu cho CLB nào ở Ngoại hạng Anh?', 'Nguyễn Quang Hải'),
                                           ('Cầu thủ nào chơi cho nhiều CLB nhất?', None),
                                           ('Viết cho tôi một đoạn code Python', None)])
def test_unlinked_name(question, name):
    assert pipeline.unlinked_name(question) == name


# 2. "Còn X?" after a plain answer is an ellipsis, not a filter of the previous set.
def test_parallel_followup_after_unfiltered_list_is_left_to_ellipsis(monkeypatch):
    monkeypatch.setattr(selections, 'capture', lambda result, graph: {'kind': 'hop_plan', 'constraints': []})
    assert selections.followup('Còn Tottenham thì sao?', {'last_result': {}}, [], Mock()) is None


def test_group_named_in_the_same_question_is_not_a_previous_set():
    assert selections.followup('Mohamed Salah thuộc cộng đồng nào, ai là cốt lõi của nhóm đó?', {}, [], Mock()) is None


# 3. Passive criticism keeps the named person as the target.
@pytest.mark.parametrize('question,given,wanted', [
    ('Bruno Fernandes bị những ai chỉ trích?', ['criticized_targets'], ['critics_of']),
    ('Những người từng chỉ trích Bruno Fernandes đã từng thi đấu cho những CLB nào?',
     ['criticized_targets', 'clubs_played_for'], ['critics_of', 'clubs_played_for']),
    ('Bruno Fernandes đã chỉ trích những ai?', ['critics_of'], ['criticized_targets']),
    ('Những người bị Bruno Fernandes chỉ trích là ai?', ['criticized_targets'], ['criticized_targets']),
])
def test_criticism_direction(question, given, wanted):
    plan = {'chains': [{'from': 'person', 'hops': given}], 'output': 'list'}
    fixed, _ = verify.fix_directions(plan, question, {'person': 'Bruno Fernandes'})
    assert fixed['chains'][0]['hops'] == wanted


# 4. Incomplete answers.
def test_people_and_clubs_are_asked_separately():
    assert pipeline.split_mixed('Gary Neville đã từng chỉ trích những ai và những đội nào?') == [
        'Gary Neville đã từng chỉ trích những ai?', 'Gary Neville đã từng chỉ trích những đội nào?']


def test_transfer_flow_covers_players_of_club_wording():
    plan = {'chains': [{'from': 'club', 'hops': ['transfer_flow_to']}], 'output': 'list'}
    problems = verify.check_plan(plan, 'Cầu thủ của Southampton thường chuyển sang những CLB nào?',
                                 {'club': 'Southampton'}, {'club': 'Club'}, {}, verify_hops())
    assert not [p for p in problems if p.startswith('V3')]


def verify_hops():
    from player_graph.chatbot.agent import HOPS
    return HOPS


# 5. Smaller issues.
def test_confirmation_answers_no_without_the_edge(monkeypatch):
    monkeypatch.setattr(pipeline.agent, 'param_types', lambda g, p: {'person': 'Person', 'club': 'Club'})
    graph = Mock(run=Mock(return_value=[{'count': 0}]))
    r = pipeline.confirm(graph, 'Xác nhận giúp tôi là Steven Gerrard từng chơi cho Manchester United nhé',
                         {'person': 'Steven Gerrard', 'club': 'Manchester United'}, {})
    assert r['route'] == 'confirm' and 'chưa tìm thấy bằng chứng' in r['answer'] and r['confirmed'] is None
    assert ':PLAYS_FOR' in graph.run.call_args.args[0]


def test_one_word_name_shared_with_a_better_known_person_is_asked():
    g = Mock(run=Mock(return_value=[{'name': 'Cristiano Ronaldo', 'aliases': [], 'labels': ['Person'], 'degree': 210},
                                    {'name': 'Ronaldo', 'aliases': [], 'labels': ['Person'], 'degree': 60}]))
    with pytest.raises(ValueError, match='Cristiano Ronaldo'):
        link(g, 'Ronaldo từng chơi cho những CLB nào?')


@pytest.mark.parametrize('question', ['Viết cho tôi một đoạn code Python sắp xếp một mảng số nguyên', '???'])
def test_non_football_requests_are_out_of_scope(monkeypatch, question):
    monkeypatch.setattr(pipeline, 'suggestions', lambda g, p: [])
    r = pipeline.out_of_scope(Mock(), question, {}, {})
    assert r and r['stage'] == 'out_of_scope'
