import json
from unittest.mock import Mock

import pytest
from neo4j.exceptions import ServiceUnavailable

from player_graph.chatbot import aggregation, analytics, conversation, narrative, pipeline
from player_graph.chatbot.memory import ConversationStore


@pytest.mark.parametrize('question,metric,lo,hi,count_only', [
    ('những ai từng chơi cho 4 câu lạc bộ trở lên', 'clubs_played_for', 4, None, False),
    ('Cầu thủ nào từng khoác áo ít nhất 4 CLB?', 'clubs_played_for', 4, None, False),
    ('Có bao nhiêu cầu thủ thi đấu cho trên 4 CLB?', 'clubs_played_for', 5, None, True),
    ('Những ai từng thi đấu cho đúng 4 CLB?', 'clubs_played_for', 4, 4, False),
    ('Ai từng chơi cho không quá 3 CLB?', 'clubs_played_for', 0, 3, False),
    ('Ai từng chơi cho dưới 3 CLB?', 'clubs_played_for', 0, 2, False),
    ('Ai từng chơi cho từ 2 đến 4 CLB?', 'clubs_played_for', 2, 4, False),
    ('HLV nào từng dẫn dắt 4 CLB trở lên?', 'clubs_managed', 4, None, False),
    ('CLB nào có trên 20 cầu thủ từng thi đấu?', 'players_at_club', 21, None, False),
    ('HLV nào từng huấn luyện ít nhất 30 cầu thủ?', 'players_coached', 30, None, False),
    ('Ai có hơn 50 đồng đội?', 'teammates', 51, None, False),
])
def test_quantifiers_select_distinct_relation_counts(question, metric, lo, hi, count_only):
    result = aggregation.parse(question)
    assert (result['metric'], result['min_count'], result['max_count'], result['count_only']) == (metric, lo, hi, count_only)


def test_display_limit_is_separate_from_count_threshold():
    args = aggregation.parse('Liệt kê 10 cầu thủ từng chơi cho ít nhất 4 CLB')
    assert args['min_count'] == 4 and args['limit'] == 10
    assert aggregation.parse('những ai từng chơi cho 4 câu lạc bộ trở lên')['limit'] == 20


@pytest.mark.parametrize('override', [
    {'min_count': True}, {'min_count': -1}, {'min_count': '4'}, {'max_count': 2},
    {'limit': 1000}, {'count_only': 'false'}, {'metric': 'PLAYS_FOR]->() DELETE entity'}, {'metric': []},
])
def test_count_filter_rejects_invalid_or_injected_arguments(override):
    args = {**aggregation.parse('Ai từng chơi cho ít nhất 4 CLB?'), **override}
    graph = Mock()
    with pytest.raises(ValueError): aggregation.execute(graph, args)
    graph.run.assert_not_called()


def test_global_filter_needs_no_named_entity_or_model_tool_call():
    client = Mock()
    name, args, _ = analytics.choose_tool(client, 'những ai từng chơi cho 4 câu lạc bộ trở lên', {})
    assert name == 'filter_by_count' and args['min_count'] == 4
    client.complete.assert_not_called()


def test_model_can_select_count_filter_for_other_paraphrases():
    args = aggregation.parse('Ai từng chơi cho ít nhất 4 CLB?')
    client = Mock(complete=Mock(return_value={'content':json.dumps({'tool':'filter_by_count','args':args})}))
    assert analytics.choose_tool(client, 'Tìm những cầu thủ đổi đội nhiều, lấy mốc bốn đội', {})[:2] == ('filter_by_count', args)
    with pytest.raises(ValueError):
        analytics.choose_tool(client, 'Cầu thủ ở Arsenal có nhiều CLB không?', {'club':'Arsenal'})


def test_pipeline_filters_before_display_limit_and_preserves_total(monkeypatch):
    monkeypatch.setattr(pipeline, 'link', lambda g,q, **_: {})
    graph = Mock(run=Mock(return_value=[{'total':31,'rows':[{'name':'A','count':6,'related_names':['X','Y']}]}]))
    result = pipeline.ask(Mock(), graph, 'những ai từng chơi cho 4 câu lạc bộ trở lên')
    assert result['ok'] and result['total'] == 31 and result['rows'][0]['count'] == 6
    assert result['args']['limit'] == 20
    query, params = graph.run.call_args.args
    assert 'collect(DISTINCT related.canonical_name)' in query
    assert query.index('WHERE count >=') < query.index('matches[..$limit]')
    assert params == {'min_count':4,'max_count':None,'limit':20}
    text = narrative.compose(None, result['question'], result, {}, [])['answer']
    assert '31 cầu thủ' in text and '**A**: 6 CLB' in text


def test_count_output_uses_all_matches_before_pagination():
    graph = Mock(run=Mock(return_value=[{'total':31,'rows':[{'name':'A','count':6}]}]))
    result = aggregation.execute(graph, aggregation.parse('Có bao nhiêu cầu thủ từng chơi cho ít nhất 4 CLB?'))
    assert result['rows'] == [{'count':31}]


def test_database_failure_is_not_reported_as_missing_entity(monkeypatch):
    monkeypatch.setattr(pipeline, 'link', lambda g,q, **_: {})
    graph = Mock(run=Mock(side_effect=ServiceUnavailable('database offline')))
    with pytest.raises(ServiceUnavailable):
        pipeline.ask(Mock(), graph, 'Ai từng chơi cho ít nhất 4 CLB?')


def test_unsupported_analytics_does_not_blame_missing_name(monkeypatch):
    monkeypatch.setattr(pipeline, 'link', lambda g,q, **_: {})
    client = Mock(complete=Mock(return_value={'content':'{"tool":"unsupported","args":{}}'}))
    result = pipeline.ask(client, Mock(), 'Ai có số bàn thắng nhiều nhất?')
    assert not result['ok'] and 'Không nhận ra cầu thủ' not in result['message']


def test_global_count_replaces_previous_person_focus(tmp_path, monkeypatch):
    monkeypatch.setattr(pipeline, 'link', lambda g,q, **_: {})
    monkeypatch.setattr(conversation, 'link', lambda g,q, **_: {})
    store = ConversationStore(tmp_path/'conversation.db')
    ident = store.create()['id']
    store.append(ident, 'Giới thiệu Harry Kane', {'ok':True,'answer':'Harry Kane'},
                 {'focus':[{'name':'Harry Kane','kind':'Person'}]})
    graph = Mock(run=Mock(return_value=[{'total':0,'rows':[]}]))
    result = conversation.ConversationService(store).respond('Ai từng chơi cho ít nhất 99 CLB?', ident,
                                                            client=Mock(), graph=lambda:graph)
    assert result['ok'] and result['memory']['focus'] == []
    assert '0 cầu thủ' in result['answer']


def test_narrative_discloses_full_count_and_display_limit():
    args = aggregation.parse('Ai từng chơi cho ít nhất 4 CLB?')
    rows = [{'name':'A','count':7,'related_names':['X']}, {'name':'B','count':6,'related_names':['Y']}]
    client = Mock(complete=Mock(return_value={'content':json.dumps({'answer':'Các cầu thủ gồm A [R1] và B [R2].','followups':[]})}))
    result = narrative.compose(client,'Ai?',{'tool':'filter_by_count','args':args,'rows':rows,'total':81},{},[])
    assert result['answer_mode'] == 'grounded_aggregation'
    client.complete.assert_not_called()
    assert '81 cầu thủ' in result['answer'] and '2 trong tổng số 81' in result['answer']
    assert 'chưa bao phủ toàn bộ sự nghiệp' in result['answer']
