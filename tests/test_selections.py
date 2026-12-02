from copy import deepcopy
from unittest.mock import Mock

import pytest

from player_graph.chatbot import aggregation, conversation, pipeline, selections
from player_graph.chatbot.memory import ConversationStore


@pytest.fixture
def context(monkeypatch):
    def linker(graph, q):
        names = [n for n in ('Liverpool', 'Chelsea') if n.lower() in q.lower()]
        if 'liver' in q.lower() and not names: names = ['Liverpool']
        return {('club' if i == 0 else 'other'):n for i,n in enumerate(names)}
    monkeypatch.setattr(selections, 'link', linker)
    monkeypatch.setattr(selections.agent, 'param_types', lambda graph,params:{k:'Club' for k in params})
    args = aggregation.parse('những ai từng chơi cho 4 câu lạc bộ trở lên')
    result = {'ok':True, 'question':'những ai từng chơi cho 4 câu lạc bộ trở lên', 'route':'analytics',
              'tool':'filter_by_count', 'args':args, 'total':81, 'params':{},
              'rows':[{'name':'Displayed A','count':7}]}
    graph = Mock(run=Mock(return_value=[{'total':17,'rows':[{'name':'Hidden B','count':4,'related_names':['Liverpool','X','Y','Z']}]}]))
    return graph, {'last_result':result}


@pytest.mark.parametrize('question', [
    'vậy trong số đó những ai từng chơi cho liver',
    'Trong nhóm này ai từng khoác áo Liverpool?',
    'Những người đó ai từng thi đấu cho Liverpool?',
    'Họ có ai từng chơi cho Liverpool không?',
])
def test_set_reference_preserves_threshold_and_full_unpaginated_set(context, question):
    graph, memory = context
    result = selections.followup(question, memory, [], graph)
    assert result['ok'] and result['args']['min_count'] == 4 and result['total'] == 17
    assert result['rows'][0]['name'] == 'Hidden B'
    assert result['selection']['constraints'] == [{'hop':'clubs_played_for','target':'Liverpool'}]
    query, params = graph.run.call_args.args
    assert params['min_count'] == 4 and params['set_target_0'] == 'Liverpool'
    assert query.index('EXISTS') < query.index('matches[..$limit]')
    assert 'Displayed A' not in query and 'Displayed A' not in params.values()
    assert 'Liverpool' not in query  # canonical values are parameters, not interpolated SQL


def test_parallel_club_replaces_last_filter_while_subset_adds_it(context):
    graph, memory = context
    first = selections.followup('Trong số đó ai từng chơi cho Liverpool?',memory,[],graph)
    memory = {'last_result':first}
    parallel = selections.followup('Còn Chelsea thì sao?',memory,[],graph)
    assert parallel['selection']['constraints'] == [{'hop':'clubs_played_for','target':'Chelsea'}]
    subset = selections.followup('Trong số đó ai từng chơi cho Chelsea?',memory,[],graph)
    assert [c['target'] for c in subset['selection']['constraints']] == ['Liverpool','Chelsea']
    assert subset['args']['min_count'] == 4


def test_count_followup_counts_the_subset_and_keeps_constraints(context):
    graph, memory = context
    first = selections.followup('Trong số đó ai từng chơi cho Liverpool?',memory,[],graph)
    result = selections.followup('Có bao nhiêu người trong số đó?',{'last_result':first},[],graph)
    assert result['args']['count_only'] and result['rows'] == [{'count':17}]
    assert result['selection']['constraints'] == first['selection']['constraints']


def test_new_topic_does_not_inherit_previous_threshold(context):
    graph, memory = context
    assert selections.followup('Ai từng chơi cho Chelsea?',memory,[],graph) is None
    graph.run.assert_not_called()


def test_unclear_predicate_asks_instead_of_dropping_previous_condition(context):
    graph, memory = context
    result = selections.followup('Trong số đó ai giỏi nhất?',memory,[],graph)
    assert result['route'] == 'clarification'
    graph.run.assert_not_called()


def test_recover_old_session_where_wrong_entity_type_was_displayed(context):
    graph, memory = context
    good = memory['last_result']
    bad = {'ok':True,'route':'planner','checks':['V5: wants Person, returns Club'],'rows':[{'name':'AC Milan'}]}
    memory = {'last_result':bad}
    recent = [{'result':good},{'result':bad},{'result':{'ok':True,'route':'chat','answer':'Chào bạn'}}]
    result = selections.followup('vậy trong số đó những ai từng chơi cho liver',memory,recent,graph)
    assert result['args']['min_count'] == 4 and result['total'] == 17


def test_context_survives_store_restart_and_never_calls_a_fresh_planner(context, tmp_path, monkeypatch):
    graph, memory = context
    path = tmp_path/'memory.db'
    store = ConversationStore(path); ident = store.create()['id']
    base = deepcopy(memory['last_result'])
    store.append(ident,base['question'],base,memory)
    planner = Mock(side_effect=AssertionError('Follow-up must use stored set conditions'))
    monkeypatch.setattr(conversation.pipeline,'ask',planner)
    service = conversation.ConversationService(ConversationStore(path))
    result = service.respond('vậy trong số đó những ai từng chơi cho liver',ident,graph=lambda:graph)
    assert result['ok'] and result['total'] == 17 and 'Liverpool' in result['answer']
    restored = ConversationStore(path).get(ident)
    assert restored['memory']['last_result']['selection']['args']['min_count'] == 4
    planner.assert_not_called()


def test_regular_hop_result_is_filtered_before_pagination(context):
    graph,_ = context
    base = {'ok':True,'question':'Ai chơi cho Liverpool?', 'params':{'club':'Liverpool'},
            'plan':{'chains':[{'from':'club','hops':['players_of_club']}],'output':'list'}}
    result = selections.followup('Trong số đó ai từng chơi cho Chelsea?',{'last_result':base},[],graph)
    assert result['tool'] == 'filter_previous_set'
    query, params = graph.run.call_args.args
    assert 'PLAYS_FOR' in query and params['club'] == 'Liverpool' and params['set_target_0'] == 'Chelsea'
    assert result['total'] == 17


@pytest.mark.parametrize('constraints,kind', [
    ([{'hop':'clubs_played_for','target':'Liverpool'}],'Club'),
    ([{'hop':'DELETE entity','target':'Liverpool'}],'Person'),
    ([{'hop':[],'target':'Liverpool'}],'Person'),
])
def test_invalid_set_constraints_are_rejected(constraints, kind):
    with pytest.raises(ValueError): aggregation.constraint_query(constraints,kind)


def test_wrong_answer_type_is_rejected_before_answer_generation(monkeypatch):
    monkeypatch.setattr(pipeline,'link',lambda graph,q, **_:{'club':'Liverpool'})
    monkeypatch.setattr(pipeline.agent,'generate_v3',lambda *a,**kw:{'ok':True,'checks':['V5: asks Person but returns Club']})
    answer = Mock(side_effect=AssertionError('Wrong entity type must not become an answer'))
    monkeypatch.setattr(pipeline,'_answer',answer)
    result = pipeline.ask(Mock(),Mock(),'Những ai từng chơi cho Liverpool?')
    assert not result['ok'] and result['stage'] == 'verification'
    assert not result.get('rows')
    answer.assert_not_called()

@pytest.mark.parametrize('question', ['Trong số đó ai chưa từng chơi cho Liverpool?', 'Trong số đó ai không thi đấu cho Liverpool?'])
def test_negative_subset_does_not_become_positive(context, question):
    graph,memory=context
    result=selections.followup(question,memory,[],graph)
    assert result['selection']['constraints'][0]['exclude'] is True
    assert 'NOT EXISTS' in graph.run.call_args.args[0]
    assert 'chưa được ghi nhận từng thi đấu' in result['answer']


def test_subset_alternatives_are_not_silently_intersected(context):
    graph,memory=context
    result=selections.followup('Trong số đó ai từng chơi cho Liverpool hoặc Chelsea?',memory,[],graph)
    assert result['route']=='clarification'
    graph.run.assert_not_called()


def test_positive_multi_club_subset_remains_an_intersection(context):
    graph,memory=context
    result=selections.followup('Trong số đó những ai từng chơi cho Liverpool và Chelsea?',memory,[],graph)
    assert len(result['selection']['constraints'])==2
    assert all(not c.get('exclude') for c in result['selection']['constraints'])

@pytest.mark.parametrize('question', ['Ai chưa từng chơi cho Liverpool?', 'Ai từng chơi cho Liverpool hoặc Chelsea?'])
def test_fresh_negation_or_union_is_not_sent_to_intersection_only_planner(monkeypatch, question):
    monkeypatch.setattr(pipeline,'link',lambda graph,q, **_:{'club':'Liverpool'})
    planner=Mock(side_effect=AssertionError('Planner only supports positive intersections'))
    monkeypatch.setattr(pipeline.agent,'generate_v3',planner)
    result=pipeline.ask(Mock(),Mock(),question)
    assert not result['ok'] and result['stage']=='scope'
    planner.assert_not_called()
