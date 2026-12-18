"""A shared teammate is a witness to two edges, never proof the anchors played together."""
from unittest.mock import Mock

import pytest

from player_graph.chatbot import narrative


def shared_result(names=('Arthur Melo', 'Emre Can'), output='list', total=2):
    return {'plan': {'chains': [{'from': 'person', 'hops': ['teammates']},
                                {'from': 'other', 'hops': ['teammates']}], 'output': output},
            'params': {'person': 'Mohamed Salah', 'other': 'Cristiano Ronaldo'},
            'rows': [{'name': n} for n in names] if output == 'list' else [{'count': total}],
            'total': total}


def test_shared_teammates_do_not_become_a_direct_relationship_from_conversation():
    writer = Mock()
    result = shared_result()
    out = narrative.compose(writer, 'salah và ronaldo có mỗi quan hệ gì', result, {},
                            [{'question': 'Liverpool?', 'result': {'answer': 'Liverpool'}}])
    assert '2 đồng đội chung' in out['answer']
    assert 'Arthur Melo' in out['answer'] and 'Emre Can' in out['answer']
    assert 'Mohamed Salah' in out['answer'] and 'Cristiano Ronaldo' in out['answer']
    assert 'Liverpool' not in out['answer']
    assert 'không khẳng định' in out['answer']
    assert out['displayed_names'] == ['Arthur Melo', 'Emre Can']
    assert out['sources'] == []
    writer.complete.assert_not_called()


def test_shared_teammate_count_is_not_a_count_of_shared_clubs():
    out = narrative.compose(None, 'Có bao nhiêu đồng đội chung?', shared_result(output='count', total=7), {}, [])
    assert '7 đồng đội chung' in out['answer']
    assert out['displayed_names'] == []


def test_paginated_shared_teammates_preserve_total_and_shown():
    out = narrative.compose(None, 'Ai?', shared_result(total=27), {}, [])
    assert '27 đồng đội chung' in out['answer'] and 'hiển thị 2 người' in out['answer']


def test_empty_shared_teammates_do_not_claim_the_people_never_played_together():
    out = narrative.compose(None, 'Ai?', shared_result(names=(), total=0), {}, [])
    assert 'chưa tìm thấy' in out['answer'] and 'không đủ để kết luận' in out['answer']


def test_unknown_total_does_not_use_shown_rows_as_the_full_count():
    out = narrative.compose(None, 'Ai?', shared_result(total=None), {}, [])
    assert '2 đồng đội chung' not in out['answer']
    assert 'Arthur Melo' in out['answer']


def test_three_anchors_share_witnesses_not_a_single_squad():
    result = shared_result()
    result['params']['third'] = 'Harry Kane'
    result['plan']['chains'].append({'from': 'third', 'hops': ['teammates']})
    out = narrative.compose(None, 'Ai là đồng đội chung?', result, {}, [])
    assert all(n in out['answer'] for n in result['params'].values())


@pytest.mark.parametrize('second_hops', [['coaches_of_player'], ['teammates', 'coaches_of_player']])
def test_different_or_longer_chains_are_not_mislabelled_as_shared_teammates(second_hops):
    result = shared_result()
    result['plan']['chains'][1]['hops'] = second_hops
    assert narrative._shared_teammates(result) is None


def test_single_teammate_list_is_not_an_intersection():
    result = shared_result()
    result['plan']['chains'].pop()
    assert narrative._shared_teammates(result) is None


def test_offline_fallback_has_the_same_relation_semantics():
    answer, sources = narrative.fallback(shared_result())
    assert 'đồng đội chung' in answer and 'không khẳng định' in answer
    assert sources == []
