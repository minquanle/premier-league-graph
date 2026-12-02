import networkx as nx
import pytest
from player_graph.chatbot.paths import search

def test_exact_intermediates_and_required_avoid_combination():
 g=nx.Graph([('A','B'),('B','D'),('A','C'),('C','E'),('E','D')])
 assert search(g,'A','D',exact=3,required=['E'],avoided=['B'])==['A','C','E','D']
 assert search(g,'A','D',exact=2,required=['E']) is None
 assert search(g,'A','D',avoided=['B'])==['A','C','E','D']
 assert search(g,'A','D')==['A','B','D']

def test_simple_path_cannot_repeat_a_node_to_pad_length():
 g=nx.path_graph(['A','B','C'])
 assert search(g,'A','C',exact=4) is None

@pytest.mark.parametrize('required,avoided',[(['B'],['B']),([],['A']),([],['D'])])
def test_conflicting_conditions_are_rejected(required,avoided):
 with pytest.raises(ValueError):search(nx.path_graph(['A','B','D']),'A','D',required=required,avoided=avoided)

def test_search_limit_does_not_claim_absence():
 with pytest.raises(TimeoutError):search(nx.complete_graph(6),0,5,exact=5,budget=1)

def test_parser_passes_all_conditions_to_search(monkeypatch):
 from player_graph.chatbot import paths,agent
 def link(g,text):
  return {str(i):n for i,n in enumerate(['A','D'] if 'den' in text else ['B'] if 'salah' in text else ['C'])}
 monkeypatch.setattr(paths,'link',link)
 monkeypatch.setattr(agent,'param_types',lambda g,p:{k:'Person' for k in p})
 monkeypatch.setattr(paths,'_teammate_network',lambda g:(nx.Graph([('A','B'),('B','D'),('A','C'),('C','D')]),{n:n for n in 'ABCD'}))
 r=paths.execute(None,'Đường đi từ A đến D qua đúng 1 người trung gian bắt buộc qua Salah tránh Kane')
 assert [x['name'] for x in r['rows']]==['A','B','D']
 assert r['args']=={'exact_edges':2,'required':['B'],'avoided':['C']}
