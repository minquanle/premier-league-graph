"""Regression cases from actual failed chats, plus deliberately wrong model outputs."""
import json
import threading
from unittest.mock import Mock

import pytest

from player_graph.chatbot import agent, aggregation, analytics, backend, conversation, linking, narrative, paths, pipeline, selections, verify


def people(*names):
    return Mock(run=Mock(return_value=[{'name': name, 'aliases': [], 'labels': ['Person'], 'degree': 30}
                                      for name in names]))


@pytest.mark.parametrize('question,expected', [
    ('delcan rice và victor moise có từng là đông đội không', ['Declan Rice', 'Victor Moses']),
    ('từ joe hart đến takumi miamino phải đi qua những ai', ['Joe Hart', 'Takumi Minamino']),
    ('hary kane từng chơi cho CLB nào?', ['Harry Kane']),
    ('hary   kane từng chơi cho CLB nào?', ['Harry Kane']),
])
def test_lowercase_typo_does_not_lose_an_endpoint(question, expected):
    g = people('Declan Rice', 'Victor Moses', 'Joe Hart', 'Takumi Minamino', 'Harry Kane')
    corrections = []
    assert list(linking.link(g, question, corrections).values()) == expected
    assert corrections


@pytest.mark.parametrize('question', [
    'Declan Rice và johnny bravoson có những đồng đội chung nào?',
    'johnny bravoson với Declan Rice nối với nhau qua ai?',
    'từ Declan Rice đến johnny bravoson',
])
def test_unrecognized_member_of_pair_cannot_be_silently_dropped(question):
    with pytest.raises(ValueError, match='johnny bravoson'):
        linking.link(people('Declan Rice'), question)


@pytest.mark.parametrize('question,yes', [
    ('từ delcan rice đến james milner', True),
    ('Từ Salah đến De Gea phải đi qua những ai?', True),
    ('Salah chuyển đến Liverpool ngày nào?', False),
    ('Từ Chelsea chuyển đến Liverpool có bao nhiêu cầu thủ?', False),
])
def test_short_path_is_distinguished_from_transfer_question(question, yes):
    assert paths.connection_requested(question) is yes


@pytest.mark.parametrize('question,hop,output', [
    ('Những ai là đồng đội của Salah?', 'teammates', 'count'),
    ('nhung ai la dong doi cua salah', 'teammates', 'count'),
    ('Harry Kane từng thi đấu cho những CLB nào?', 'clubs_played_for', 'count'),
    ('harry kane co bao nhieu dong doi', 'teammates', 'list'),
])
def test_wrong_list_count_contract_is_rejected_even_without_accents(question, hop, output):
    plan = {'chains': [{'from': 'person', 'hops': [hop]}], 'output': output}
    problems = verify.check_plan(plan, question, {'person': 'A'}, {'person': 'Person'}, {}, agent.HOPS)
    assert any(p.startswith('V5') for p in problems)


@pytest.mark.parametrize('question,hop', [
    ('Chelsea từng được cho mượn những cầu thủ nào?', 'players_of_club'),
    ('Những cầu thủ nào chuyển nhượng đến Chelsea?', 'players_of_club'),
    ('Những HLV nào từng dẫn dắt Chelsea?', 'players_of_club'),
])
def test_matching_output_type_is_not_enough_when_relation_is_wrong(question, hop):
    plan = {'chains': [{'from': 'club', 'hops': [hop]}], 'output': 'list'}
    problems = verify.check_plan(plan, question, {'club': 'Chelsea'}, {'club': 'Club'}, {}, agent.HOPS)
    assert any(p.startswith('V3') for p in problems)


@pytest.mark.parametrize('question,name,wanted', [
    ('Những ai từng huấn luyện Salah?', 'Mohamed Salah', 'coaches_of_player'),
    ('Salah từng được những ai huấn luyện?', 'Mohamed Salah', 'coaches_of_player'),
    ('HLV của Salah là ai?', 'Mohamed Salah', 'coaches_of_player'),
    ('Mourinho từng huấn luyện những ai?', 'José Mourinho', 'players_coached'),
    ('Ai được Mourinho huấn luyện?', 'José Mourinho', 'players_coached'),
    ('Các học trò của Mourinho là ai?', 'José Mourinho', 'players_coached'),
])
def test_coaching_direction_comes_from_language_even_if_role_labels_disagree(question, name, wanted):
    wrong = 'players_coached' if wanted == 'coaches_of_player' else 'coaches_of_player'
    plan = {'chains': [{'from': 'person', 'hops': [wrong]}], 'output': 'list'}
    fixed, changed = verify.fix_directions(plan, question, {'person': name})
    assert changed and fixed['chains'][0]['hops'] == [wanted]
    assert plan['chains'][0]['hops'] == [wrong]


@pytest.mark.parametrize('question,metric,pattern', [
    ('CLB nào có nhiều HLV nhất?', 'coaches_at_club', '(entity)<-[:MANAGES]'),
    ('CLB nào có nhiều cầu thủ nhất?', 'players_at_club', '(entity)<-[:PLAYS_FOR]'),
    ('HLV nào từng dẫn dắt nhiều CLB nhất?', 'clubs_managed', '(entity)-[:MANAGES]'),
    ('Cầu thủ nào từng chơi cho nhiều CLB nhất?', 'clubs_played_for', '(entity)-[:PLAYS_FOR]'),
    ('Cầu thủ nào có nhiều HLV nhất?', 'coaches_of_player', '(entity)-[:PLAYED_UNDER]'),
])
def test_ranking_counts_the_requested_side_of_relation(question, metric, pattern):
    args = aggregation.parse(question)
    assert args['metric'] == metric
    graph = Mock(run=Mock(return_value=[{'total': 1, 'rows': [{'name': 'A', 'count': 4}]}]))
    result = aggregation.execute(graph, args)
    assert pattern in result['query']
    assert '4' in aggregation.answer(args, result['rows'], result['total'])


@pytest.mark.parametrize('hops,expected', [
    (['coaches_of_player'], 'HLV từng huấn luyện **Mohamed Salah**'),
    (['clubs_played_for'], 'CLB mà **Mohamed Salah** từng thi đấu cho'),
    (['coaches_of_player', 'clubs_managed'], 'CLB mà các HLV từng huấn luyện **Mohamed Salah** từng dẫn dắt'),
])
def test_writer_cannot_reverse_the_executed_relation_or_invent_a_club(hops, expected):
    client = Mock(complete=Mock(side_effect=AssertionError('No free-form rewriting of graph relations')))
    result = {'params': {'person': 'Mohamed Salah'},
              'plan': {'chains': [{'from': 'person', 'hops': hops}], 'output': 'list'},
              'rows': [{'name': 'Retrieved name'}],
              'packets': [{'row_id': 'R1', 'data': {'name': 'Retrieved name'},
                           'sources': [{'url': 'https://example.test/actual-source'}]}]}
    output = narrative.compose(client, 'Câu hỏi', result, {}, [])
    assert expected in output['answer'] and 'Retrieved name' in output['answer']
    assert output['sources'][0]['url'] == 'https://example.test/actual-source'
    client.complete.assert_not_called()


def test_all_hops_have_relation_wording_so_new_paths_cannot_fall_back_to_guessing():
    assert set(agent.HOPS) == set(narrative.RELATION_TEXT)


def test_past_generated_answers_are_not_writer_evidence():
    client = Mock(complete=Mock(return_value={'content': json.dumps({'answer': 'A [R1]', 'followups': []})}))
    narrative.compose(client, 'Ai?', {'rows': [{'name': 'A'}]}, {},
                      [{'question': 'Câu trước', 'result': {'answer': 'OLD_UNVERIFIED_FOOTBALL_CLAIM'}}])
    payload = json.loads(client.complete.call_args.args[0][-1]['content'])
    assert 'OLD_UNVERIFIED_FOOTBALL_CLAIM' not in json.dumps(payload)


def test_context_rewriter_cannot_turn_count_into_unrelated_list(monkeypatch):
    def link(graph, q):
        return {'person': 'Harry Kane'} if 'Harry Kane' in q else {}
    monkeypatch.setattr(conversation, 'link', link)
    client = Mock(complete=Mock(return_value={'content': json.dumps({
        'question': 'Harry Kane có những đồng đội nào?', 'clarification': ''})}))
    memory = {'last_query': 'Đồng đội của Harry Kane là ai?',
              'focus': [{'name': 'Harry Kane', 'kind': 'Person'}]}
    _, clarification = conversation._resolve('họ có bao nhiêu HLV?', memory, [], object(), client)
    assert clarification['route'] == 'clarification'


def test_community_question_works_without_offline_summary(monkeypatch):
    monkeypatch.setattr(pipeline, 'link', lambda *a, **kw: {})
    monkeypatch.setattr(pipeline.communities, 'load', lambda _: None)
    monkeypatch.setattr(pipeline.communities, 'facts', lambda _: [
        {'id': 'C1', 'size': 10, 'main_clubs': [], 'central_people': ['A'],
         'nucleus': {'k': 3, 'size': 4, 'members': ['A']}}])
    graph = Mock(run=Mock(return_value=[{'run': 'new_graph'}]))
    client = Mock(complete=Mock(side_effect=AssertionError('Network computation needs no model')))
    result = pipeline.ask(client, graph, 'Mạng đồng đội chia thành những cộng đồng nào?')
    assert result['ok'] and result['tool'] == 'network_communities'
    out = narrative.compose(client, result['question'], result, {}, [])
    assert '1 cộng đồng' in out['answer'] and '10 người' in out['answer']
    client.complete.assert_not_called()


def test_count_can_be_followed_by_who_without_losing_original_year(monkeypatch):
    monkeypatch.setattr(selections.agent, 'param_types', lambda *a: {'club': 'Club'})
    monkeypatch.setattr(selections, 'link', lambda *a: {})
    prior = {'ok': True, 'question': 'Có bao nhiêu cầu thủ Chelsea được ghi nhận năm 2020?',
             'params': {'club': 'Chelsea'}, 'years': [2020, 2020],
             'plan': {'chains': [{'from': 'club', 'hops': ['players_of_club']}], 'output': 'count'}}
    graph = Mock(run=Mock(return_value=[{'total': 3, 'rows': [{'name': 'A'}, {'name': 'B'}, {'name': 'C'}]}]))
    result = selections.followup('họ là ai?', {'last_result': prior}, [], graph)
    assert result['ok'] and [r['name'] for r in result['rows']] == ['A', 'B', 'C']
    query, args = graph.run.call_args.args
    assert '$year_from' in query and args['year_from'] == '2020-01-01' and args['year_to'] == '2020-12-31'
    assert result['selection']['plan']['output'] == 'list'


def test_cached_model_is_not_healthy_after_kernel_ends(monkeypatch):
    monkeypatch.setattr(backend, 'fetch', Mock(side_effect=OSError('tunnel closed')))
    assert backend.KaggleClient('https://test.invalid', 'test-only').healthy() is False


@pytest.mark.parametrize('question,params,tool,args', [
    ('Những cầu thủ nào từng thi đấu cho Arsenal?', {'club': 'Arsenal'}, 'count_players', {'club': 'Arsenal'}),
    ('Những cầu thủ nào đổi đội nhiều?', {}, 'top_clubs', {}),
    ('Những cầu thủ nào đổi đội nhiều?', {}, 'filter_by_count',
     {'metric': 'players_at_club', 'min_count': 1, 'max_count': None, 'limit': 20, 'count_only': False}),
])
def test_valid_json_tool_selection_still_has_to_match_question(question, params, tool, args):
    client = Mock(complete=Mock(return_value={'content': json.dumps({'tool': tool, 'args': args})}))
    with pytest.raises(ValueError, match='answer type'):
        analytics.choose_tool(client, question, params)


def test_background_health_check_clears_dead_cached_model():
    from app.web.server import State
    state = State()
    done = threading.Event()
    state.client = Mock(healthy=Mock(side_effect=lambda: done.set() or False))
    state.model = 'ready'
    state.check_model()
    assert done.wait(1)
    # Acquiring the state lock synchronizes with completion of the health update.
    for _ in range(100):
        with state.lock:
            if not state.discovering:
                assert state.model == 'offline' and state.client is None
                return
        threading.Event().wait(.01)
    pytest.fail('Health status did not update')
