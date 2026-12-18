"""Question shapes the planner cannot answer faithfully are refused or split, never answered with a wrong plan."""
import json
from unittest.mock import Mock

import pytest

from player_graph.chatbot import agent, narrative, pipeline


def no_model():
    client = Mock()
    client.complete.side_effect = AssertionError('the model must not be called')
    return client


@pytest.mark.parametrize('text, parts', [
    ('Có bao nhiêu cầu thủ từng chơi cho cả Arsenal lẫn Chelsea? Mạng đồng đội chia thành những cộng đồng nào?', 2),
    ('Ai từng dẫn dắt Chelsea?', None),
    ('Ai từng dẫn dắt Chelsea? Ok?', None),
])
def test_several_questions_in_one_message_are_split(text, parts):
    found = pipeline.split_questions(text)
    assert (len(found) if found else None) == parts


@pytest.mark.parametrize('text, params, expected', [
    ('Wayne Rooney hay Steven Gerrard có nhiều đồng đội hơn?', {'person': 'Wayne Rooney', 'other': 'Steven Gerrard'}, True),
    ('So sánh Arsenal và Chelsea', {'club': 'Arsenal', 'other': 'Chelsea'}, True),
    ('Ai từng chơi cho cả Arsenal và Chelsea?', {'club': 'Arsenal', 'other': 'Chelsea'}, False),
    ('Ai có nhiều đồng đội hơn?', {}, False),
])
def test_comparison_needs_two_entities_and_a_comparative(text, params, expected):
    assert pipeline.is_comparison(text, params) is expected


@pytest.mark.parametrize('text, years', [
    ('Những ai được Chelsea bổ nhiệm làm HLV sau năm 2020?', (2021, None)),
    ('HLV của Arsenal trước 2015', (None, 2014)),
    ('Ai dẫn dắt Chelsea năm 2019?', (2019, 2019)),
    ('Cầu thủ của Arsenal giai đoạn 2016-2020', (2016, 2020)),
    ('Liệt kê 15 cầu thủ của Arsenal', None),
    ('Ai từng dẫn dắt Chelsea?', None),
])
def test_year_conditions_are_recognised(text, years):
    assert pipeline.year_filter(text) == years


class CountGraph:
    """Answers entity-type lookups and count queries; records every query it runs."""
    TYPES = {'Wayne Rooney': 'Person', 'Steven Gerrard': 'Person', 'Arsenal': 'Club', 'Chelsea': 'Club'}
    COUNTS = {'Wayne Rooney': 132, 'Steven Gerrard': 62, 'Arsenal': 300, 'Chelsea': 280}

    def __init__(self):
        self.queries = []

    def run(self, cypher, params=None):
        self.queries.append((cypher, params))
        if 'labels(n)' in cypher:
            return [{'labels': ['FootballEntity', self.TYPES[params['name']]]}]
        key = 'other' if '$other' in cypher else 'club' if '$club' in cypher else 'person'
        return [{'count': self.COUNTS[params[key]]}]


def test_a_comparison_is_counted_for_both_sides_without_the_model():
    graph = CountGraph()
    params = {'person': 'Wayne Rooney', 'other': 'Steven Gerrard'}
    result = pipeline.ask(no_model(), graph, 'Wayne Rooney hay Steven Gerrard có nhiều đồng đội hơn?', params=params)
    assert result['ok'] and result['route'] == 'compare'
    assert result['rows'] == [{'name': 'Wayne Rooney', 'count': 132}, {'name': 'Steven Gerrard', 'count': 62}]
    assert '**132** đồng đội' in result['answer'] and '**Wayne Rooney** nhiều hơn 70' in result['answer']
    assert all('TEAMMATE_OF' in q for q, _ in graph.queries if 'count' in q)


def test_clubs_are_compared_on_club_criteria():
    result = pipeline.ask(no_model(), CountGraph(), 'So sánh Arsenal và Chelsea, đội nào có nhiều cầu thủ hơn?',
                          params={'club': 'Arsenal', 'other': 'Chelsea'})
    assert result['route'] == 'compare' and result['compare']['hop'] == 'players_of_club'


@pytest.mark.parametrize('text, params, reason', [
    ('Wayne Rooney hay Steven Gerrard ai giỏi hơn?', {'person': 'Wayne Rooney', 'other': 'Steven Gerrard'}, 'compare'),
    ('So sánh Wayne Rooney và Arsenal', {'person': 'Wayne Rooney', 'club': 'Arsenal'}, 'compare'),
    ('Sau năm 2020, Wayne Rooney hay Steven Gerrard có nhiều đồng đội hơn?', {'person': 'Wayne Rooney', 'other': 'Steven Gerrard'}, 'year'),
])
def test_comparisons_without_a_countable_criterion_are_refused(text, params, reason):
    result = pipeline.ask(no_model(), CountGraph(), text, params=params)
    assert result['ok'] is False and result['stage'] == 'unsupported' and result['reason'] == reason and result['message']


def test_a_year_on_a_whole_network_question_is_refused_before_any_model_call():
    result = pipeline.ask(no_model(), object(), 'Ai có PageRank cao nhất năm 2020?', params={})
    assert result['ok'] is False and result['reason'] == 'year'


def test_year_filter_applies_only_to_relations_with_article_dates():
    types = {'club': 'Club'}
    plan = {'chains': [{'from': 'club', 'hops': ['managers_appointed']}], 'output': 'list'}
    cypher, _ = agent.compile_plan(plan, types, years=(2021, None))
    assert 'WHERE r0_0.last_publication >= $year_from AND r0_0.first_publication <= $year_to' in cypher
    assert agent.year_params((2021, None)) == {'year_from': '2021-01-01', 'year_to': '9999-12-31'}
    assert agent.year_params((None, 2014)) == {'year_from': '0000-01-01', 'year_to': '2014-12-31'}
    derived = {'chains': [{'from': 'club', 'hops': ['players_of_club', 'teammates']}], 'output': 'list'}
    cypher, _ = agent.compile_plan(derived, types, years=(2021, None))
    assert cypher.count('last_publication') == 1        # PLAYS_FOR is dated, TEAMMATE_OF is not
    assert agent.dated(derived) and not agent.dated({'chains': [{'from': 'club', 'hops': ['transfer_flow_to']}], 'output': 'list'})
    assert 'WHERE' not in agent.compile_plan(plan, types)[0]   # no years, unchanged query


def test_a_message_with_two_questions_is_answered_part_by_part(monkeypatch):
    monkeypatch.setattr(pipeline, 'link', Mock(side_effect=ValueError('Tên chưa rõ')))
    result = pipeline.ask(no_model(), object(), 'Ai từng dẫn dắt Chelsea? Ai từng dẫn dắt Arsenal?')
    assert result['route'] == 'compound'
    assert [q for q, _ in result['parts']] == ['Ai từng dẫn dắt Chelsea?', 'Ai từng dẫn dắt Arsenal?']


def test_present_tense_answer_is_rewritten_and_carries_the_caveat():
    claims = {'answer': 'Mohamed Salah hiện đang chơi cho Liverpool [R1].', 'followups': []}
    client = Mock()
    client.complete.return_value = {'content': json.dumps(claims, ensure_ascii=False), 'finish_reason': 'stop'}
    result = {'present': True, 'question': 'Salah hiện đang chơi cho đội nào?', 'rows': [{'name': 'Liverpool'}],
              'packets': [{'row_id': 'R1', 'data': {'name': 'Liverpool'}, 'sources': [], 'provenance_kind': 'direct'}]}
    out = narrative.compose(client, result['question'], result, {}, [])
    assert client.complete.call_count == 2            # one rewrite request, then the grounded fallback
    assert 'hiện đang' not in out['answer'] and 'Liverpool' in out['answer']
    assert out['answer'].endswith(f'_{narrative.PRESENT_NOTE}_')


def test_ordinary_answers_get_no_present_caveat():
    client = Mock()
    client.complete.return_value = {'content': json.dumps({'answer': 'Liverpool [R1].', 'followups': []}), 'finish_reason': 'stop'}
    result = {'rows': [{'name': 'Liverpool'}],
              'packets': [{'row_id': 'R1', 'data': {'name': 'Liverpool'}, 'sources': [], 'provenance_kind': 'direct'}]}
    assert narrative.PRESENT_NOTE not in narrative.compose(client, 'Salah từng chơi cho đâu?', result, {}, [])['answer']


class TypeGraph:
    def run(self, cypher, params=None):
        assert 'labels(n)' in cypher, cypher
        return [{'labels': ['FootballEntity', 'Club' if params['name'] == 'Chelsea' else 'Person']}]


@pytest.mark.parametrize('text, params, needle', [
    ('Thời tiết Hà Nội hôm nay thế nào?', {}, 'nằm ngoài phạm vi'),
    ('Cristiano Ronaldo sinh năm bao nhiêu và chơi ở vị trí nào?', {'person': 'Cristiano Ronaldo'}, 'tiểu sử'),
    ('Harry Kane ghi bao nhiêu bàn?', {'person': 'Harry Kane'}, 'thống kê'),
    ('Kết quả trận Chelsea gặp Arsenal thế nào?', {'club': 'Chelsea'}, 'kết quả trận đấu'),
    ('Chelsea mua Enzo Fernández bao nhiêu tiền?', {'club': 'Chelsea'}, 'số tiền'),
])
def test_questions_outside_the_graph_get_an_immediate_answer_with_suggestions(text, params, needle):
    result = pipeline.ask(no_model(), TypeGraph(), text, params=params)
    assert result['ok'] is False and result['stage'] == 'out_of_scope' and needle in result['message']
    assert len(result['followups']) == 2
    if params.get('person'):
        assert params['person'] in result['followups'][0]
    if params.get('club'):
        assert result['followups'][0] == 'Những ai từng dẫn dắt Chelsea?'


@pytest.mark.parametrize('text', ['Ai có vị trí trung tâm nhất trong mạng đồng đội?', 'Mạng đồng đội chia thành những cộng đồng nào?'])
def test_network_questions_are_not_mistaken_for_missing_data(text):
    assert pipeline.out_of_scope(TypeGraph(), text, {}, {}) is None


def test_removed_row_codes_leave_no_stray_commas():
    """The live model wrote "Jack Robinson [R4], [R5], [R6], [R7]" for inferred rows (no article link)."""
    names = ['Kenny Dalglish', 'Graeme Souness', 'Jack Robinson', 'Arne Slot', 'Roy Hodgson']
    facts = [{'row_id': f'R{i + 1}', 'data': {'name': n}, 'sources': []} for i, n in enumerate(names)]
    prose = ('Steven Gerrard từng làm việc với Kenny Dalglish [R1], Graeme Souness [R2] và Jack Robinson [R3], [R4], [R5], .\n\n'
             'Trong dữ liệu còn ghi nhận Carlo Ancelotti,, [R4], [R5],.')
    text, _ = narrative._citations(prose, facts)
    assert ',,' not in text and ', ,' not in text and ',.' not in text and ', .' not in text
    assert all(n in text for n in names)
    assert text.splitlines()[0].endswith('.')


def test_decimal_commas_are_untouched():
    facts = [{'row_id': 'R1', 'data': {'name': 'Wayne Rooney', 'score': 0.00123}, 'sources': []}]
    text, _ = narrative._citations('Wayne Rooney có PageRank 0,00123 [R1].', facts)
    assert '0,00123' in text


@pytest.mark.parametrize('text, expected', [
    ('nhung ai tung dan dat Chelsea', 'những ai từng dẫn dắt Chelsea'),
    ('ai la nguoi dai dien cua Erling Haaland', 'ai la người đại diện của Erling Haaland'),
    ('Những ai từng dẫn dắt Chelsea?', 'Những ai từng dẫn dắt Chelsea?'),        # already accented: unchanged
    ('Which clubs did Wayne Rooney play for?', 'Which clubs did Wayne Rooney play for?'),  # not Vietnamese
])
def test_unaccented_questions_get_their_relation_words_back(text, expected):
    assert pipeline.restore_accents(text) == expected


@pytest.mark.parametrize('text', ['Mohamed Salah hiện đang chơi cho đội nào?', 'Bây giờ Kane đá cho ai?', 'Mùa này Arteta dẫn dắt đội nào?'])
def test_present_tense_questions_are_recognised(text):
    assert any(cue in pipeline.fold(text) for cue in pipeline.PRESENT_CUES)


def test_a_relation_question_ending_in_la_ai_is_not_a_portrait():
    from player_graph.chatbot import conversation
    assert conversation.RELATION_WORDS.search(pipeline.fold('Đồng đội của Wayne Rooney năm 2010 là ai?'))
    assert not conversation.RELATION_WORDS.search(pipeline.fold('Wayne Rooney là ai?'))
