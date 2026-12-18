import pytest
from player_graph.chatbot import lookups, narrative


@pytest.mark.parametrize('question,hop', [
    ('AI từng huấn luyện salah?', 'coaches_of_player'),
    ('Salah từng huấn luyện những ai?', 'players_coached'),
    ('Salah từng chơi cho các CLB nào?', 'clubs_played_for'),
    ('Salah từng chơi cho những CLB nào trước năm 2020?', None),
    ('Salah có bao nhiêu đồng đội ở Liverpool?', None),
    ('Salah có bao nhiêu đồng đội?', 'teammates'),
    ('Salah chưa từng thi đấu cho CLB nào?', None),
])
def test_only_fully_understood_questions_bypass_the_model(question, hop):
    result = lookups.match(question, {'person':'Mohamed Salah'}, [('Salah', 'Mohamed Salah', 'Person')])
    if hop is None:
        assert result is None
    else:
        assert result[0]['chains'] == [{'from':'person', 'hops':[hop]}]
        assert result[0]['output'] == ('count' if 'bao nhiêu' in question else 'list')


def test_unverified_news_edges_are_separate_and_followup_order_matches_visible_names():
    rows = [{'name':'A'}, {'name':'B'}]
    result = {'params':{'club':'Liverpool'}, 'rows':rows, 'plan':{'output':'list',
              'chains':[{'from':'club','hops':['managers_of_club']}]},
              'packets':[{'row_id':f'R{i+1}', 'data':row, 'career_match':row['name']=='B',
                          'sources':[]} for i,row in enumerate(rows)]}
    answer = narrative.compose(None, '', result, {}, [])
    assert answer['displayed_names'] == ['B', 'A']
    checked, pending = answer['answer'].split('còn cần kiểm chứng')
    assert '**B**' in checked and '**A**' not in checked and '**A**' in pending
