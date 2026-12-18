from app.web.server import path_diagram
import pytest


@pytest.mark.parametrize('tool', ['path_between', 'constrained_path'])
def test_path_diagram_preserves_the_computed_path_order_and_constraints(tool):
    r = {'ok': True, 'tool': tool, 'rows': [{'name': n} for n in ['Kane', 'Moura', 'Luiz', 'Saka']],
         'edges': [('Moura', 'TEAMMATE_OF', 'Kane'), ('Moura', 'TEAMMATE_OF', 'Luiz'),
                   ('Luiz', 'TEAMMATE_OF', 'Saka')],
         'args': {'exact_edges': 3, 'required': ['Luiz'], 'avoided': ['Salah']}}
    d = path_diagram(r)
    assert d['paths'][0]['nodes'] == ['Kane', 'Moura', 'Luiz', 'Saka']
    assert d['endpoints'] == ['Kane', 'Saka']
    assert len(d['paths'][0]['steps']) == 3
    assert d['constraints']['avoided'] == ['Salah']


def test_common_teammates_are_separate_witness_paths_not_a_direct_edge():
    r = {'ok': True, 'plan': {'chains': [{'from': 'person', 'hops': ['teammates']},
                                       {'from': 'other', 'hops': ['teammates']}]},
         'params': {'person': 'Salah', 'other': 'Ronaldo'},
         'rows': [{'name': 'Mane'}, {'name': 'Can'}, {'name': 'Unsupported'}],
         'edges': [('Salah', 'TEAMMATE_OF', 'Mane'), ('Ronaldo', 'TEAMMATE_OF', 'Mane'),
                   ('Salah', 'TEAMMATE_OF', 'Can'), ('Can', 'TEAMMATE_OF', 'Ronaldo')]}
    d = path_diagram(r)
    assert [p['nodes'] for p in d['paths']] == [['Salah', 'Mane', 'Ronaldo'], ['Salah', 'Can', 'Ronaldo']]
    assert d['kind'] == 'shared_teammates'
    assert all(len(p['steps']) == 2 for p in d['paths'])


@pytest.mark.parametrize('rows,edges', [([], []), ([{'name': 'A'}], []),
                                      ([{'name': 'A'}, {'name': 'B'}], []),
                                      ([{'name': 'A'}, {'name': 'B'}, {'name': 'A'}], [('A','TEAMMATE_OF','B')])])
def test_missing_or_incomplete_or_repeated_paths_have_no_diagram(rows, edges):
    assert path_diagram({'ok': True, 'tool': 'path_between', 'rows': rows, 'edges': edges}) is None


def test_non_path_result_and_failed_search_do_not_show_a_path():
    assert path_diagram({'ok': True, 'rows': [{'name': 'A'}]}) is None
    assert path_diagram({'ok': False, 'tool': 'constrained_path'}) is None
