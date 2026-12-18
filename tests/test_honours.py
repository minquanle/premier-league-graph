"""Honours and tenure answers (chatbot/honours.py) on a small hand-made data set, without Neo4j or the model."""
import pytest

from player_graph.chatbot import honours


COMPETITIONS = {
    'Q9448': {'group': 'ENG1', 'category': 'league', 'name': 'Ngoại hạng Anh'},
    'Q11151': {'group': 'FACUP', 'category': 'cup', 'name': 'FA Cup'},
    'Q18756': {'group': 'UCL', 'category': 'continental', 'name': 'Champions League'},
    'Q324867': {'group': 'ESP1', 'category': 'league', 'name': 'La Liga'},
}


def title(group, name, season, year, end, club, club_name):
    return {'group': group, 'category': 'league' if group in ('ENG1', 'ESP1') else 'cup' if group == 'FACUP' else 'continental',
            'name': name, 'season': season, 'year': year, 'end': end, 'club': club, 'club_name': club_name}


def tenure(person, person_name, club, club_name, start, end):
    return {'person': person, 'person_name': person_name, 'club': club, 'club_name': club_name, 'start': start, 'end': end,
            'roles': [], 'classes': [], 'source': 'P286'}


DATA = {
    'competitions': COMPETITIONS,
    'clubs': {'MU': {'name': 'Manchester United F.C.', 'league': 'ENG1'}, 'CHE': {'name': 'Chelsea F.C.', 'league': 'ENG1'},
              'BAR': {'name': 'FC Barcelona', 'league': 'ESP1'}, 'MOL': {'name': 'Molde FK', 'league': None}},
    'titles': [
        title('ENG1', 'Ngoại hạng Anh', '2012–13', 2013, 2013.37, 'MU', 'Manchester United F.C.'),
        title('ENG1', 'Ngoại hạng Anh', '2014–15', 2015, 2015.37, 'CHE', 'Chelsea F.C.'),
        title('ENG1', 'Ngoại hạng Anh', '2015–16', 2016, 2016.37, 'CHE', 'Chelsea F.C.'),
        # Cup final a week before the next coach started: the outgoing coach won it.
        title('FACUP', 'FA Cup', '2015–16', 2016, 2016.388, 'MU', 'Manchester United F.C.'),
        title('UCL', 'Champions League', '2010–11', 2011, 2011.4, 'BAR', 'FC Barcelona'),
        title('ESP1', 'La Liga', '2010–11', 2011, 2011.37, 'BAR', 'FC Barcelona'),
    ],
    'tenures': [
        tenure('Q1', 'Alex Ferguson', 'MU', 'Manchester United F.C.', 1986.8, 2013.5),
        tenure('Q2', 'Louis van Gaal', 'MU', 'Manchester United F.C.', 2014.5, 2016.39),
        tenure('Q3', 'José Mourinho', 'MU', 'Manchester United F.C.', 2016.4, 2018.96),
        tenure('Q3', 'José Mourinho', 'CHE', 'Chelsea F.C.', 2013.5, 2016.0),
        tenure('Q4', 'Guus Hiddink', 'CHE', 'Chelsea F.C.', 2016.0, 2016.4),
        tenure('Q5', 'Pep Guardiola', 'BAR', 'FC Barcelona', 2008.5, 2012.4),
        tenure('Q6', 'Ole Gunnar Solskjær', 'MOL', 'Molde FK', 2011.0, 2014.0),
        tenure('Q6', 'Ole Gunnar Solskjær', 'MUR', 'Manchester United F.C. Reserves and Academy', 2008.0, 2010.9),
    ],
}
ENTITIES = {'Alex Ferguson': ('Q1', ['Person', 'Coach']), 'Louis van Gaal': ('Q2', ['Person', 'Coach']),
            'José Mourinho': ('Q3', ['Person', 'Coach']), 'Pep Guardiola': ('Q5', ['Person', 'Coach']),
            'Ole Gunnar Solskjær': ('Q6', ['Person', 'Coach']),
            'Manchester United': ('MU', ['Club']), 'Chelsea': ('CHE', ['Club']), 'FC Barcelona': ('BAR', ['Club'])}


class FakeGraph:
    def run(self, cypher, params=None, timeout=12):
        if 'n.qid IS NOT NULL' in cypher:
            return [{'qid': q, 'name': n, 'labels': ['FootballEntity', *labels]} for n, (q, labels) in ENTITIES.items()]
        if 'canonical_name:$n' in cypher:
            q, labels = ENTITIES[params['n']]
            return [{'l': ['FootballEntity', *labels], 'qid': q}]
        raise AssertionError(cypher)


@pytest.fixture(autouse=True)
def data(monkeypatch, tmp_path):
    import copy
    import json
    path = tmp_path / 'honours.json'
    path.write_text(json.dumps(copy.deepcopy(DATA)), encoding='utf-8')
    monkeypatch.setattr(honours, 'DATA_FILE', path)
    monkeypatch.setattr(honours, '_STATE', {})
    yield


def ask(question, params=None, years=None):
    return honours.execute(None, FakeGraph(), question, params or {}, years)


def test_title_goes_to_the_coach_in_charge_on_the_day_of_the_final():
    data = honours.load()
    cup = next(t for t in data['titles'] if t['group'] == 'FACUP')
    assert cup['coach_name'] == 'Louis van Gaal'  # Mourinho arrived a few days after the final


def test_reserve_and_academy_teams_are_not_head_coach_jobs():
    assert all('Reserves' not in t['club_name'] for t in honours.load()['tenures'])


def test_coach_rate_counts_titles_over_seasons_the_club_could_win():
    out = ask('Tỷ lệ vô địch của José Mourinho là bao nhiêu?', {'person': 'José Mourinho'})
    assert out['ok'] and out['tool'] == 'coach_record'
    # Four seasons coached (Chelsea 2014, 2015; United 2017, 2018), but only 2014-15 has a recorded English
    # champion in this data set: a season without a recorded champion is left out of the denominator.
    assert '**4 mùa giải**' in out['answer']
    assert 'Tỷ lệ vô địch quốc gia: 1/1 mùa = 100,0%' in out['answer'] and '3 mùa khác không tính' in out['answer']


def test_competition_rate_uses_only_seasons_in_that_league():
    out = ask('Alex Ferguson vô địch Ngoại hạng Anh bao nhiêu lần?', {'person': 'Alex Ferguson'})
    assert 'Vô địch **Ngoại hạng Anh**: **1 lần**' in out['answer']
    assert '1/1 mùa' in out['answer']  # only 2012-13 has a recorded champion in this small data set


def test_titles_outside_tracked_leagues_are_announced_not_hidden():
    out = ask('Tỷ lệ vô địch của Ole Gunnar Solskjær?', {'person': 'Ole Gunnar Solskjær'})
    assert 'Molde FK' in out['answer'] and 'chưa được tính' in out['answer']


def test_compare_two_coaches():
    out = ask('Guardiola hay Mourinho có tỷ lệ vô địch cao hơn?', {'person': 'Pep Guardiola', 'other': 'José Mourinho'})
    assert out['tool'] == 'compare_coaches'
    assert '1 mùa = **100,0%**' in out['answer'] and 'bằng nhau' in out['answer']


def test_club_titles_with_their_coaches():
    out = ask('Chelsea vô địch Ngoại hạng Anh mấy lần?', {'club': 'Chelsea'})
    assert '**2 lần**' in out['answer'] and '**José Mourinho** (1)' in out['answer'] and '**Guus Hiddink** (1)' in out['answer']


def test_club_titles_under_one_coach():
    out = ask('Mourinho vô địch cùng Chelsea bao nhiêu lần?', {'person': 'José Mourinho', 'club': 'Chelsea'})
    assert out['tool'] == 'coach_at_club' and 'Vô địch quốc gia: **1 lần**' in out['answer']


def test_season_winner_from_a_bare_year():
    out = ask('Ai vô địch Champions League 2011?')
    assert out['tool'] == 'season_winner' and 'FC Barcelona' in out['answer'] and 'Pep Guardiola' in out['answer']


def test_ranking_clubs_and_coaches():
    clubs = ask('CLB nào vô địch Ngoại hạng Anh nhiều nhất?')
    assert clubs['tool'] == 'rank_clubs' and clubs['rows'][0]['name'] == 'Chelsea'
    coaches = ask('HLV nào giành nhiều danh hiệu nhất?')
    assert coaches['tool'] == 'rank_coaches' and coaches['rows'][0]['name'] in ('Pep Guardiola', 'José Mourinho')


def test_longest_tenure_at_a_club():
    out = ask('HLV nào tại vị lâu nhất ở Manchester United?', {'club': 'Manchester United'})
    assert out['tool'] == 'club_tenures' and out['rows'][0]['name'] == 'Alex Ferguson'


@pytest.mark.parametrize('question, expected', [
    ('Tỷ lệ vô địch của Pep Guardiola?', True),
    ('CLB nào giành nhiều Champions League nhất?', True),
    ('Ferguson dẫn dắt Manchester United bao lâu?', True),
    ('Kane chơi ở Ngoại hạng Anh cho CLB nào?', False),
    ('Harry Kane từng thi đấu cho những CLB nào?', False),
    ('Ai từng dẫn dắt Chelsea?', False),
    ('Ai sẽ vô địch Ngoại hạng Anh mùa tới?', False),
])
def test_only_honours_and_tenure_questions_are_taken(question, expected):
    assert honours.requested(question) is expected


def test_season_years():
    assert honours.season_years('ai vo dich mua 2015-16') == (2016, 2016, 'season')
    assert honours.season_years('vo dich mua 1999-2000') == (2000, 2000, 'season')
    assert honours.season_years('champions league 2005') == (2005, 2005)
    assert honours.season_years('tu 2010 den 2015', (2010, 2015)) == (2010, 2015)


def test_bullet_lists_get_their_own_block_for_the_page_renderer():
    text = honours.markdown_lists('Tiêu đề:\n- a\n- b\nKết luận')
    assert text == 'Tiêu đề:\n\n- a\n- b\n\nKết luận'
    numbered = 'Xếp hạng:\n1. a\n2. b'
    assert honours.markdown_lists(numbered) == numbered


# --- club-scoped and overview questions ------------------------------------------------------------------------

TREBLE = [title('ENG1', 'Ngoại hạng Anh', '1998–99', 1999, 1999.37, 'MU', 'Manchester United F.C.'),
          title('FACUP', 'FA Cup', '1998–99', 1999, 1999.38, 'MU', 'Manchester United F.C.'),
          title('UCL', 'Champions League', '1998–99', 1999, 1999.4, 'MU', 'Manchester United F.C.'),
          {'group': 'FCWC', 'category': 'world', 'name': 'FIFA Club World Cup', 'season': '2008', 'year': 2008,
           'end': 2008.97, 'club': 'MU', 'club_name': 'Manchester United F.C.'},
          {'group': 'ENGSC', 'category': 'supercup', 'name': 'Siêu cúp Anh', 'season': '2016', 'year': 2016,
           'end': 2016.61, 'club': 'MU', 'club_name': 'Manchester United F.C.'}]


@pytest.fixture
def more(monkeypatch, tmp_path):
    import copy
    import json
    data = copy.deepcopy(DATA)
    data['titles'] += copy.deepcopy(TREBLE)
    data['tenures'].append({**tenure('Q7', 'Mauricio Pochettino', 'MU', 'Manchester United F.C.', 2018.97, 2026.9), 'open': True})
    data['tenures'].append({**tenure('Q8', 'Michael Carrick', 'MU', 'Manchester United F.C.', 2018.96, 2018.97 + 0.02),
                            'roles': ['caretaker']})
    data['fetched'] = '2026-12-16'
    path = tmp_path / 'more.json'
    path.write_text(json.dumps(data), encoding='utf-8')
    monkeypatch.setattr(honours, 'DATA_FILE', path)
    monkeypatch.setattr(honours, '_STATE', {})
    ENTITIES['Mauricio Pochettino'] = ('Q7', ['Person', 'Coach'])
    yield
    ENTITIES.pop('Mauricio Pochettino')


def test_a_december_club_world_cup_belongs_to_the_next_season(more):
    data = honours.load()
    cwc = next(t for t in data['titles'] if t['group'] == 'FCWC')
    shield = next(t for t in data['titles'] if t['group'] == 'ENGSC')
    assert cwc['sy'] == 2009 and shield['sy'] == 2017
    league = next(t for t in data['titles'] if t['season'] == '2012–13')
    assert league['sy'] == 2013


def test_latest_title_and_seasons_since(more):
    out = ask('Lần gần nhất MU vô địch Ngoại hạng Anh là khi nào?', {'club': 'Manchester United'})
    assert out['tool'] == 'latest_title'
    assert 'mùa **2012–13**' in out['answer'] and '**3 mùa**' in out['answer']  # 2013-14 .. 2015-16 in this data


def test_trebles_flag_the_classic_one(more):
    out = ask('MU giành cú ăn ba vào mùa nào?', {'club': 'Manchester United'})
    assert out['tool'] == 'trebles' and '**1998–99**' in out['answer'] and 'ăn ba lịch sử' in out['answer']


def test_coach_rate_at_one_club(more):
    out = ask('Tỷ lệ vô địch của Ferguson ở MU là bao nhiêu?', {'person': 'Alex Ferguson', 'club': 'Manchester United'})
    assert out['tool'] == 'coach_at_club'
    # 1998-99 (league, FA Cup, C1), the 2008 Club World Cup and 2012-13 (league)
    assert 'Vô địch quốc gia: **2 lần**' in out['answer'] and '**5 danh hiệu lớn**' in out['answer']


def test_club_coaches_ranked_by_titles(more):
    out = ask('HLV nào giúp MU giành nhiều danh hiệu nhất?', {'club': 'Manchester United'})
    assert out['tool'] == 'rank_club_coaches' and out['rows'][0]['name'] == 'Alex Ferguson'


def test_two_clubs_compared(more):
    out = ask('MU hay Chelsea vô địch Ngoại hạng Anh nhiều hơn?', {'club': 'Manchester United', 'other': 'Chelsea'})
    assert out['tool'] == 'compare_clubs' and 'bằng nhau' in out['answer']  # 2 each in this data


def test_current_coach_is_dated(more):
    out = ask('HLV hiện tại của MU là ai?', {'club': 'Manchester United'})
    assert out['tool'] == 'current_coach' and 'Mauricio Pochettino' in out['answer'] and '2026-12-16' in out['answer']


def test_coaches_after_a_coach_count_caretakers_apart(more):
    out = ask('Sau Ferguson, MU đã thay bao nhiêu HLV?', {'person': 'Alex Ferguson', 'club': 'Manchester United'})
    assert out['tool'] == 'coach_count'
    # van Gaal, Mourinho, Carrick (caretaker), Pochettino
    assert '**4 HLV trưởng**' in out['answer'] and '**3 HLV chính thức**' in out['answer']


def test_one_season_of_a_club(more):
    out = ask('MU vô địch mùa 1998-99 những giải gì?', {'club': 'Manchester United'})
    assert out['tool'] == 'club_season'
    assert 'Ngoại hạng Anh' in out['answer'] and 'FA Cup' in out['answer'] and 'Club World Cup' not in out['answer']


def test_year_only_transfer_dates_are_read_as_mid_year():
    assert honours.player_periods([['MU', 2003.0, 2009.0]]) == [('MU', 2003.5, 2009.5)]
    assert honours.player_periods([['MU', 2003.6, 2009.4]]) == [('MU', 2003.6, 2009.4)]


def test_news_coaches_missing_from_the_head_coach_list_are_flagged(more):
    assert honours.head_coach_check(FakeGraph(), 'Manchester United', ['Alex Ferguson', 'Gary Neville']) == ['Gary Neville']
