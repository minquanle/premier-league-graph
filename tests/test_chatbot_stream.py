"""Stage streaming for the web page, and "why" questions answered from the graph without the model."""
import json
from unittest.mock import Mock

from player_graph.chatbot import conversation, pipeline, progress
from player_graph.chatbot.memory import ConversationStore


def test_report_is_silent_without_a_reporter_and_forwards_with_one():
    progress.report('planning')                       # no reporter set: nothing happens
    seen = []
    token = progress.CURRENT.set(seen.append)
    try:
        progress.report('planning')
    finally:
        progress.CURRENT.reset(token)
    assert seen == ['planning']


def test_stream_sends_each_stage_then_the_answer(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from app.web import server
    service = conversation.ConversationService(ConversationStore(tmp_path / 'web.db'))
    monkeypatch.setattr(server.STATE, '_conversations', service)
    monkeypatch.setattr(server.STATE, 'client', None)
    monkeypatch.setattr(server.STATE, 'graph', Mock(side_effect=AssertionError('a greeting needs no graph')))
    res = TestClient(server.app).post('/api/ask/stream', json={'question': 'Xin chào'})
    assert res.status_code == 200 and res.headers['content-type'].startswith('application/x-ndjson')
    events = [json.loads(line) for line in res.text.splitlines() if line]
    assert events[0]['stage'] == 'context' and events[0]['label'] == progress.STAGES['context']
    final = events[-1]
    assert final['status'] == 200 and final['result']['answer'].startswith('Chào')
    assert final['result']['timings'][0]['stage'] == 'context'


def test_stream_reports_request_errors_in_the_final_event(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from app.web import server
    monkeypatch.setattr(server.STATE, '_conversations', conversation.ConversationService(ConversationStore(tmp_path / 'w.db')))
    res = TestClient(server.app).post('/api/ask/stream', json={'question': 'Xin chào', 'conversation_id': 'not-a-session'})
    final = [json.loads(line) for line in res.text.splitlines() if line][-1]
    assert final['status'] == 404 and 'detail' in final['result']


class WhyGraph:
    """Type lookups, one DISMISSED_MANAGER relation between Chelsea and Mourinho, and its articles."""
    def __init__(self):
        self.queries = []

    def run(self, cypher, params=None):
        self.queries.append(cypher)
        if 'labels(n)' in cypher:
            return [{'labels': ['FootballEntity', 'Club' if params['name'] == 'Chelsea' else 'Person']}]
        if 'type(r) IN $relations' in cypher:
            if 'DISMISSED_MANAGER' not in params['relations']:
                return []
            return [{'subject': 'Chelsea', 'relation': 'DISMISSED_MANAGER', 'object': 'José Mourinho', 'articles': 17,
                     'first': '2015-12-18', 'last': '2024-01-02', 'assertions': ['a1']}]
        if 'UNWIND $ids' in cypher:
            return [{'title': 'Courtois ủng hộ quyết định sa thải Mourinho', 'url': 'https://example.test/1', 'published': '2016-03-24'}]
        raise AssertionError(cypher)


def test_why_is_answered_with_the_relation_and_its_articles_not_a_guess():
    client = Mock()
    client.complete.side_effect = AssertionError('the model must not explain reasons the graph does not hold')
    result = pipeline.ask(client, WhyGraph(), 'Vì sao Chelsea sa thải Mourinho?',
                          params={'club': 'Chelsea', 'person': 'José Mourinho'})
    assert result['ok'] and result['route'] == 'why'
    assert '**Chelsea** sa thải **José Mourinho** (17 bài báo, 2015–2024)' in result['answer']
    assert 'không lưu nội dung giải thích lý do' in result['answer']
    assert result['sources'] == [{'id': 1, 'url': 'https://example.test/1', 'quote': 'Courtois ủng hộ quyết định sa thải Mourinho'}]


def test_why_without_a_matching_relation_says_so():
    graph = WhyGraph()
    result = pipeline.ask(Mock(), graph, 'Vì sao Mourinho chỉ trích Chelsea?', params={'person': 'José Mourinho', 'club': 'Chelsea'})
    # the cued relation (criticism) is absent, so any reported relation between the two is shown instead
    assert result['route'] == 'why' and 'sa thải' in result['answer']


def test_answers_that_need_no_model_work_while_the_model_is_offline(tmp_path, monkeypatch):
    service = conversation.ConversationService(ConversationStore(tmp_path / 'c.db'))
    monkeypatch.setattr(conversation, 'link', lambda graph, q: {'club': 'Chelsea', 'person': 'José Mourinho'})
    monkeypatch.setattr(pipeline, 'link', lambda graph, q, corrections=None: {'club': 'Chelsea', 'person': 'José Mourinho'})
    result = service.respond('Vì sao Chelsea sa thải Mourinho?', client=None, graph=WhyGraph())
    assert result['route'] == 'why' and 'sa thải' in result['answer']
    # a question that does need the model still says the model is not connected
    monkeypatch.setattr(conversation, 'link', lambda graph, q: {'club': 'Chelsea'})
    monkeypatch.setattr(pipeline, 'link', lambda graph, q, corrections=None: {'club': 'Chelsea'})
    result = service.respond('Những ai từng dẫn dắt Chelsea?', client=None, graph=WhyGraph())
    assert result['route'] == 'unavailable' and 'chưa kết nối' in result['answer'] and not result.get('model_unavailable')
