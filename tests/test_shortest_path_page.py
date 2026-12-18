import networkx as nx
import pytest
from fastapi.testclient import TestClient
from unittest.mock import Mock

from app.web import server
from player_graph.chatbot import paths


@pytest.fixture
def client(monkeypatch):
    network = nx.path_graph(8)
    network.add_node(8)
    names = {i: f'Player {i}' for i in network}
    for a, b in network.edges():
        network[a][b]['relation'] = {'a': a, 'b': b, 'rel': 'PLAYS_FOR'}
    monkeypatch.setattr(paths, 'entity_network', lambda graph: (network, names))
    monkeypatch.setattr(paths, 'link', lambda *args: {})
    monkeypatch.setattr(server.STATE, 'graph', lambda: object())
    monkeypatch.setattr(server.STATE, 'client', None)
    monkeypatch.setattr(server.STATE, 'conversations', Mock(side_effect=AssertionError('Path search has its own entry point')))
    monkeypatch.setattr(server, 'graph_payload', lambda graph, edges, focus: {'nodes': [], 'edges': []})
    return TestClient(server.app)


def test_shortest_path_endpoint_handles_more_than_six_edges_without_model(client):
    r = client.post('/api/path', json={'start': ' Player 0 ', 'end': 'Player 7'})
    assert r.status_code == 200
    data = r.json()
    assert data['found'] and data['hops'] == 7
    assert [row['name'] for row in data['rows']] == [f'Player {i}' for i in range(8)]
    assert len(data['path_diagram']['paths'][0]['steps']) == 7


def test_disconnected_players_have_no_invented_path(client):
    data = client.post('/api/path', json={'start': 'Player 0', 'end': 'Player 8'}).json()
    assert data['ok'] and not data['found'] and data['hops'] is None
    assert data['rows'] == [] and data['path_diagram'] is None


@pytest.mark.parametrize('start,end', [('Player 0', 'Player 0'), ('unknown', 'Player 1'), (' ', 'Player 1')])
def test_invalid_path_endpoints_return_actionable_error(client, start, end):
    response = client.post('/api/path', json={'start': start, 'end': end})
    assert response.status_code == 400 and response.json()['detail']


def test_picker_includes_every_entity_including_isolated_nodes(client):
    assert client.get('/api/path/entities').json() == [f'Player {i}' for i in range(9)]


def test_reverse_traversal_preserves_stored_relation_direction(client):
    data = client.post('/api/path', json={'start': 'Player 7', 'end': 'Player 6'}).json()
    assert data['hops'] == 1
    assert data['steps'][0] == {'from': 'Player 6', 'to': 'Player 7', 'rel': 'PLAYS_FOR',
                                 'reverse': True, 'symmetric': False, 'label': 'thi đấu cho'}
    assert data['edges'] == [['Player 6', 'PLAYS_FOR', 'Player 7']]


def test_network_connects_player_coach_agent_and_club_with_real_relations():
    graph = Mock(run=Mock(side_effect=[
        [{'id': i, 'name': name} for i, name in enumerate(['Player', 'Club', 'Agent', 'Coach', 'Isolated'])],
        [{'a': 0, 'b': 1, 'rel': 'PLAYS_FOR'}, {'a': 2, 'b': 0, 'rel': 'REPRESENTS'},
         {'a': 3, 'b': 1, 'rel': 'MANAGES'}]]))
    network, names = paths.entity_network(graph)
    assert len(network) == 5 and names[1] == 'Club'
    assert nx.shortest_path(network, 2, 3) == [2, 0, 1, 3]
    assert network[0][1]['relation']['rel'] == 'PLAYS_FOR'
    assert nx.degree(network, 4) == 0
