from unittest.mock import Mock

import pytest

from player_graph.chatbot import pipeline, narrative


PARAMS = {'person': 'Declan Rice', 'other': 'Victor Moses'}


@pytest.fixture
def graph(monkeypatch):
    monkeypatch.setattr(pipeline.agent, 'param_types', lambda g, p: {k: 'Person' for k in p})
    g = Mock()
    def run(query, params):
        if 'TEAMMATE_OF' in query:
            assert 'ans' not in query and params == PARAMS
            return [{'clubs': ['Q18747'], 'years_together': .67}]
        if 'c:Club' in query:
            return [{'name': 'West Ham United'}]
        raise AssertionError(query)
    g.run.side_effect = run
    return g


@pytest.mark.parametrize('question', [
    'Declan Rice và Victor Moses có là đồng đội của nhau không',
    'Declan Rice và Victor Moses có là đồng đội không?',
    'Declan Rice có từng là đồng đội với Victor Moses chưa?',
    'Declan Rice và Victor Moses có phải đồng đội ko?',
    'Xác nhận Declan Rice và Victor Moses là đồng đội',
    'Declan Rice và Victor Moses có chơi cùng đội không?',
    'Declan Rice và Victor Moses có đá cùng nhau không?',
    'Declan Rice và Victor Moses từng thi đấu chung một đội chưa?',
    'Declan Rice và Victor Moses chưa từng là đồng đội, đúng không?',
])
def test_yes_no_teammate_question_checks_direct_edge_without_model(graph, question):
    writer = Mock(complete=Mock(side_effect=AssertionError('No model needed')))
    result = pipeline.ask(writer, graph, question, params=PARAMS)
    assert result['route'] == 'confirm' and result['rows'] == []
    assert result['graph_recorded'] is True
    assert result['confirmed'] is None
    assert 'West Ham United' in result['answer']
    assert 'chưa thể xác nhận chắc chắn' in result['answer']
    assert 'đồng đội chung' not in result['answer']
    assert result['edges'] == [('Declan Rice', 'TEAMMATE_OF', 'Victor Moses')]
    writer.complete.assert_not_called()
    # The compound/refinement verbaliser must also preserve the yes/no answer.
    prose = narrative.compose(writer, question, result, {}, [])
    assert prose['answer'] == result['answer']
    writer.complete.assert_not_called()


def test_absent_edge_does_not_mean_they_never_were_teammates(graph):
    graph.run.side_effect = None
    graph.run.return_value = []
    result = pipeline.ask(None, graph, 'Rice và Moses là đồng đội phải không?', params=PARAMS)
    assert result['graph_recorded'] is False
    assert result['edges'] == []
    assert 'không đủ để kết luận' in result['answer']


@pytest.mark.parametrize('q', ['Salah và Ronaldo có những đồng đội chung nào?',
                             'Salah và Ronaldo có đồng đội chung không?',
                             'Ai từng là đồng đội của cả Salah và Ronaldo?'])
def test_shared_neighbour_questions_are_not_direct_confirmations(graph, q):
    assert pipeline.confirm(graph, q, PARAMS, {}) is None
    graph.run.assert_not_called()


def test_confirmation_for_a_specific_year_does_not_ignore_time(graph):
    result = pipeline.ask(None, graph, 'Rice và Moses có là đồng đội năm 2016 không?', params=PARAMS)
    assert not result['ok'] and result['stage'] == 'unsupported'
    graph.run.assert_not_called()
