"""Nicknames, misspelt names and three-entity questions."""
import pytest

from player_graph.chatbot import agent
from player_graph.chatbot.linking import link


class FakeGraph:
    def __init__(self, rows):
        self.rows = rows

    def run(self, *args, **kwargs):
        return self.rows


def club(name, *aliases):
    return {'name': name, 'aliases': list(aliases), 'labels': ['FootballEntity', 'Club'], 'degree': 50}


def person(name, *aliases, degree=20):
    return {'name': name, 'aliases': list(aliases), 'labels': ['FootballEntity', 'Person'], 'degree': degree}


ROWS = [club('Manchester United'), club('Arsenal'), club('Chelsea'), club('Manchester City'), club('Leicester City'),
        person('Harry Kane', 'Kane'), person('Harry Maguire', 'Maguire'), person('Mohamed Salah', 'Salah'),
        person('Cristiano Ronaldo', 'Ronaldo')]
G = FakeGraph(ROWS)


@pytest.mark.parametrize('text, expected', [
    ('Quỷ đỏ từng có những HLV nào?', {'club': 'Manchester United'}),
    ('quỷ đỏ và Pháo thủ', {'club': 'Manchester United', 'other': 'Arsenal'}),
    ('Bầy cáo vô địch năm nào?', {'club': 'Leicester City'}),
    ('Man City có những ai?', {'club': 'Manchester City'}),
    ('CR7 từng chơi cho đâu?', {'person': 'Cristiano Ronaldo'}),
])
def test_nicknames_resolve_to_canonical_names(text, expected):
    assert link(G, text) == expected


def test_vietnamese_nicknames_need_their_accents():
    # "bay cao" (fly high) is not "bầy cáo" (Leicester City)
    assert link(G, 'Cầu thủ nào bay cao nhất?') == {}


def test_a_misspelt_name_with_one_clear_match_is_accepted_and_reported():
    corrections = []
    assert link(G, 'Hary Kane từng chơi cho CLB nào?', corrections=corrections) == {'person': 'Harry Kane'}
    assert corrections == [('Hary Kane', 'Harry Kane')]
    assert link(G, 'Cầu thủ của Arsenl?') == {'club': 'Arsenal'}


def test_a_misspelt_name_close_to_several_people_asks_which_one():
    rows = ROWS + [person('Barry Kane')]
    with pytest.raises(ValueError, match=r'Tên chưa rõ: Larry Kane \(có thể là: (Harry Kane, Barry Kane|Barry Kane, Harry Kane)\)'):
        link(FakeGraph(rows), 'Larry Kane từng chơi cho CLB nào?')
    # ...while a typo clearly closer to one of them is still accepted
    assert link(FakeGraph(rows), 'Hary Kane từng chơi cho CLB nào?') == {'person': 'Harry Kane'}


def test_a_one_word_alias_is_not_taken_from_a_longer_misspelt_name():
    rows = ROWS + [person('Thomas Frank', 'Frank'), person('Frank Lampard', 'Lampard')]
    corrections = []
    assert link(FakeGraph(rows), 'Frank Lampart từng chơi cho đâu?', corrections=corrections) == {'person': 'Frank Lampard'}
    assert corrections == [('Frank Lampart', 'Frank Lampard')]
    # a name followed by another known entity is still linked
    assert link(FakeGraph(rows), 'Frank Chelsea') == {'person': 'Thomas Frank', 'club': 'Chelsea'}


def test_a_club_named_by_its_first_word_alone():
    rows = ROWS + [club('Tottenham Hotspur')]
    assert link(FakeGraph(rows), 'Kane Tottenham') == {'person': 'Harry Kane', 'club': 'Tottenham Hotspur'}
    assert link(FakeGraph(rows), 'Manchester có những ai?') == {}      # United or City: not guessed


@pytest.mark.parametrize('text', ['Thời tiết Hà Nội hôm nay thế nào?', 'Những ai từng dẫn dắt Chelsea?',
                                  'Which clubs did Arsenal sign?'])
def test_vietnamese_and_ordinary_words_are_never_fuzzy_matched(text):
    corrections = []
    link(G, text, corrections=corrections)
    assert corrections == []


def test_three_clubs_get_three_parameters_and_four_are_refused():
    assert link(G, 'Ai từng chơi cho cả Arsenal, Chelsea và Manchester United?') == \
        {'club': 'Arsenal', 'other': 'Chelsea', 'third': 'Manchester United'}
    with pytest.raises(ValueError, match='tối đa 3'):
        link(G, 'Arsenal, Chelsea, Manchester United và Manchester City')


def test_planner_accepts_a_three_way_intersection():
    types = {'club': 'Club', 'other': 'Club', 'third': 'Club'}
    plan = {'chains': [{'from': k, 'hops': ['players_of_club']} for k in types], 'output': 'list'}
    cypher, answer = agent.compile_plan(plan, types)
    assert answer == 'Person' and cypher.count('PLAYS_FOR') == 3 and '$third' in cypher
    with pytest.raises(ValueError, match='different parameters'):
        agent.check({'chains': [{'from': 'club', 'hops': ['players_of_club']}] * 3, 'output': 'list'}, types)
