"""Behavioral checks for dialogue, persistent memory, references and grounded prose."""
import json
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock

import pytest

from player_graph.chatbot import conversation, narrative
from player_graph.chatbot.memory import ConversationStore, ConversationNotFound
from player_graph.chatbot.linking import link


NAMES = {'Harry Kane': 'Person', 'Wayne Rooney': 'Person', 'José Mourinho': 'Person',
         'Arsenal': 'Club', 'Chelsea': 'Club', 'Liverpool': 'Club', 'Tottenham Hotspur': 'Club'}


class Writer:
    def __init__(self):
        self.calls = []

    def complete(self, messages, **kwargs):
        self.calls.append((messages, kwargs))
        data = json.loads(messages[-1]['content'])
        if 'CONTEXT' in data:
            facts = data['CONTEXT']['facts']
            names = [p['data']['name'] for p in facts if p['data'].get('name')]
            text = 'Mình tìm được ' + ', '.join(f'**{name}** [R{i+1}]' for i,name in enumerate(names)) + '.'
            return {'content': json.dumps({'answer': text, 'followups': ['Còn Chelsea thì sao?']}, ensure_ascii=False), 'finish_reason': 'stop'}
        return {'content': json.dumps({'question': 'Các HLV từng dẫn dắt Chelsea là ai?', 'clarification': ''}), 'finish_reason': 'stop'}


@pytest.fixture
def setup_chat(tmp_path, monkeypatch):
    def linker(graph, question, pins=None, **_):
        found = {}
        for name, kind in NAMES.items():
            if name in question:
                key = 'club' if kind == 'Club' else 'person'
                found[key if key not in found else 'other'] = name
        return found
    monkeypatch.setattr(conversation, 'link', linker)
    monkeypatch.setattr(conversation.agent, 'param_types', lambda g,p: {k:NAMES[n] for k,n in p.items()})
    def retrieve(client, graph, question, params=None, pins=None):
        p = params or linker(graph, question)
        rows = [{'name': 'Tottenham Hotspur'}] if p.get('person') == 'Harry Kane' else [{'name': 'Wayne Rooney'}, {'name': 'José Mourinho'}]
        return {'ok': True, 'route': 'planner', 'params': p, 'rows': rows, 'notes': [],
                'packets': [{'row_id': f'R{i+1}', 'data': row, 'sources': [{'source_id': f'E{i+1}', 'url': f'https://example.test/article-{i+1}', 'quote': row['name']}], 'provenance_kind': 'direct'} for i,row in enumerate(rows)],
                'edges': [], 'answer': 'old machine result'}
    retrieval = Mock(side_effect=retrieve)
    monkeypatch.setattr(conversation.pipeline, 'ask', retrieval)
    service = conversation.ConversationService(ConversationStore(tmp_path/'memory.sqlite3'))
    return service, Writer(), object(), retrieval


def send(setup, text, ident=None):
    service, client, graph, _ = setup
    return service.respond(text, ident, client=client, graph=graph)


def test_greeting_and_help_work_without_model_or_graph(tmp_path):
    service = conversation.ConversationService(ConversationStore(tmp_path/'memory.db'))
    g = Mock(side_effect=AssertionError('No graph needed for small talk'))
    hello = service.respond('Xin chào', graph=g)
    assert hello['ok'] and 'Chào' in hello['answer']
    help = service.respond('Bạn có thể làm gì?', hello['conversation_id'], graph=g)
    assert 'đồng đội' in help['answer']
    assert g.call_count == 0


def test_preferences_and_name_persist_across_restart(tmp_path):
    path = tmp_path/'memory.db'
    service = conversation.ConversationService(ConversationStore(path))
    r = service.respond('Mình tên Quân')
    ident = r['conversation_id']
    service.respond('Từ giờ trả lời ngắn gọn nhé', ident)
    restarted = conversation.ConversationService(ConversationStore(path))
    assert 'Quân' in restarted.respond('Bạn nhớ tên tôi là gì?', ident)['answer']
    assert restarted.store.get(ident)['memory']['style'] == 'short'


def test_same_question_about_new_club_reuses_intent(setup_chat):
    first = send(setup_chat, 'Những HLV nào từng dẫn dắt Arsenal?')
    second = send(setup_chat, 'Còn Chelsea thì sao?', first['conversation_id'])
    assert second['resolved_question'] == 'Những HLV nào từng dẫn dắt Chelsea?'
    assert second['params'] == {'club':'Chelsea'}
    assert 'Arsenal' not in second['resolved_question']


def test_pronoun_is_resolved_before_graph_retrieval(setup_chat):
    first = send(setup_chat, 'Harry Kane từng thi đấu cho các CLB nào?')
    second = send(setup_chat, 'Ai từng huấn luyện anh ấy?', first['conversation_id'])
    assert second['resolved_question'] == 'Ai từng huấn luyện Harry Kane?'
    assert second['params'] == {'person':'Harry Kane'}


def test_chat_preserves_pipeline_compound_question_routing(setup_chat):
    send(setup_chat,'Harry Kane từng chơi cho CLB nào và ai từng huấn luyện anh ấy?')
    assert setup_chat[3].call_args.kwargs['params'] is None


def test_ordinal_selects_actual_previous_result(setup_chat):
    first = send(setup_chat, 'Những HLV nào từng dẫn dắt Arsenal?')
    second = send(setup_chat, 'Người thứ hai từng dẫn dắt các CLB nào?', first['conversation_id'])
    assert 'José Mourinho' in second['resolved_question']
    assert second['params'] == {'person':'José Mourinho'}


def test_ordinal_follows_the_order_the_user_actually_saw(setup_chat):
    service,writer,g,_=setup_chat
    writer.complete=Mock(return_value={'content':json.dumps({'answer':'Những HLV này gồm José Mourinho [R2], Wayne Rooney [R1].','followups':[]}), 'finish_reason':'stop'})
    first=send(setup_chat,'Những HLV nào từng dẫn dắt Arsenal?')
    assert first['displayed_names']==['José Mourinho','Wayne Rooney']
    second=send(setup_chat,'Người thứ hai từng thi đấu cho CLB nào?',first['conversation_id'])
    assert second['params']=={'person':'Wayne Rooney'}


def test_ambiguous_reference_asks_and_accepts_choice(setup_chat):
    first = send(setup_chat, 'Những HLV nào từng dẫn dắt Arsenal?')
    second = send(setup_chat, 'Anh ấy từng dẫn dắt những CLB nào?', first['conversation_id'])
    assert second['route'] == 'clarification'
    assert second['choices'] == ['Wayne Rooney','José Mourinho']
    third = send(setup_chat, '2', first['conversation_id'])
    assert 'José Mourinho' in third['resolved_question']
    assert third['params'] == {'person':'José Mourinho'}


def test_new_conversation_does_not_inherit_previous_focus(setup_chat):
    send(setup_chat, 'Harry Kane từng thi đấu cho những CLB nào?')
    unrelated = send(setup_chat, 'Ai huấn luyện anh ấy?')
    assert unrelated['route'] == 'clarification'
    assert 'Harry Kane' not in unrelated['answer']


def test_reloaded_conversation_continues_previous_topic(setup_chat):
    service, client, graph, retrieval = setup_chat
    first = send(setup_chat, 'Những HLV nào từng dẫn dắt Arsenal?')
    fresh = conversation.ConversationService(ConversationStore(service.store.path))
    second = fresh.respond('Còn Chelsea thì sao?',first['conversation_id'],client=client,graph=graph)
    assert second['params'] == {'club':'Chelsea'}
    assert len(fresh.store.get(first['conversation_id'])['turns']) == 2


def test_refinement_reuses_evidence_without_new_query(setup_chat):
    first = send(setup_chat, 'Harry Kane từng thi đấu cho các CLB nào?')
    second = send(setup_chat, 'Ngắn gọn hơn', first['conversation_id'])
    assert setup_chat[3].call_count == 1
    assert second['route'] == 'refine'
    assert second['sources'][0]['url'] == first['sources'][0]['url']
    assert second['memory']['style'] == 'short'


def test_explicit_new_topic_replaces_focus(setup_chat):
    first = send(setup_chat, 'Harry Kane từng thi đấu cho những CLB nào?')
    second = send(setup_chat, 'Những ai từng thi đấu cho Liverpool?', first['conversation_id'])
    assert second['params'] == {'club':'Liverpool'}
    assert second['memory']['focus'] == [{'name':'Liverpool','kind':'Club'}]


def test_memory_recall_does_not_query_football_graph(setup_chat):
    first = send(setup_chat, 'Harry Kane từng thi đấu cho những CLB nào?')
    remembered = send(setup_chat, 'Chúng ta đang nói về ai?', first['conversation_id'])
    assert 'Harry Kane' in remembered['answer']
    assert setup_chat[3].call_count == 1


def test_grounded_prose_has_real_source_links_and_no_machine_header(setup_chat):
    result = send(setup_chat, 'Harry Kane từng thi đấu cho những CLB nào?')
    assert result['answer_mode'] == 'grounded_narrative'
    assert '[1](https://example.test/article-1)' in result['answer']
    assert 'old machine' not in result['answer'] and 'Theo dữ liệu trong đồ thị:' not in result['answer']


def test_grouped_citations_keep_both_correct_sources():
    facts=[{'row_id':'R1','data':{'name':'Arsenal'},'sources':[{'url':'https://example.test/a'}]},
           {'row_id':'R2','data':{'name':'Chelsea'},'sources':[{'url':'https://example.test/b'}]}]
    text,sources=narrative._citations('Các CLB gồm Arsenal và Chelsea [R1, R2].',facts)
    assert 'Arsenal và Chelsea' in text and len(sources)==2


def test_inferred_row_codes_used_as_nouns_do_not_leave_blank_answer():
    facts=[{'row_id':'R1','data':{'name':'Alex Ferguson'},'sources':[]},
           {'row_id':'R2','data':{'name':'José Mourinho'},'sources':[]}]
    text,_=narrative._citations('[R1], [R2] là những HLV từng huấn luyện Rooney.',facts)
    assert 'Alex Ferguson' in text and 'José Mourinho' in text
    assert not text.startswith(',')
    assert ' ,' not in text


def test_profile_fallback_explains_roles_and_relation_direction():
    rows = [{'name':'Wayne Rooney', 'roles':['Player','Coach']},
            {'name':'Everton','relation':'PLAYS_FOR','outgoing':True},
            {'name':'Derby County','relation':'MANAGES','outgoing':True},
            {'name':'Birmingham City','relation':'DISMISSED_MANAGER','outgoing':False}]
    answer,_=narrative.fallback({'route':'profile','rows':rows})
    assert 'cầu thủ và huấn luyện viên' in answer
    assert 'thi đấu cho **Everton**' in answer
    assert 'dẫn dắt **Derby County**' in answer
    assert 'Birmingham City' not in answer


def test_unsupported_biography_is_rewritten_using_evidence():
    c=Mock(complete=Mock(side_effect=[
        {'content':json.dumps({'answer':'Wayne Rooney là cựu huấn luyện viên người Anh [R1].','followups':[]})},
        {'content':json.dumps({'answer':'Wayne Rooney có vai trò cầu thủ và huấn luyện viên trong dữ liệu [R1].','followups':[]})}]))
    out=narrative.compose(c,'Giới thiệu về Rooney',{'route':'profile','rows':[{'name':'Wayne Rooney','roles':['Player','Coach']}]},{},[])
    assert out['answer_mode']=='grounded_narrative'
    assert 'người Anh' not in out['answer']
    assert c.complete.call_count==2


def test_favourite_club_can_be_used_as_a_reference(setup_chat):
    first=send(setup_chat,'Mình là fan của Arsenal')
    second=send(setup_chat,'Những ai từng thi đấu cho đội tôi thích?',first['conversation_id'])
    assert second['params']=={'club':'Arsenal'}


def test_asking_favourite_club_does_not_overwrite_it(setup_chat):
    first=send(setup_chat,'Mình là fan của Arsenal')
    reply=send(setup_chat,'Tôi hâm mộ đội nào?',first['conversation_id'])
    assert 'Arsenal' in reply['answer']
    assert setup_chat[0].store.get(first['conversation_id'])['memory']['favourite_club']=='Arsenal'


@pytest.mark.parametrize('text', ['Một tên lạ [R999]', 'Có 98765 cầu thủ [R1]', 'Xem https://evil.test [R1]', '<b>nội dung</b> [R1]'])
def test_invalid_prose_uses_grounded_fallback(text):
    c = Mock(complete=Mock(return_value={'content':json.dumps({'answer':text,'followups':[]}), 'finish_reason':'stop'}))
    r = {'rows':[{'name':'Harry Kane'}], 'packets':[{'row_id':'R1','data':{'name':'Harry Kane'},'sources':[]}]}
    out = narrative.compose(c,'Ai?',r,{},[])
    assert out['answer_mode'] == 'grounded_fallback'
    assert '98765' not in out['answer'] and 'evil.test' not in out['answer']


def test_empty_retrieval_does_not_ask_writer_to_invent_an_answer():
    c = Mock()
    out = narrative.compose(c,'Ai?',{'rows':[]},{},[])
    assert 'chưa tìm thấy' in out['answer']
    c.complete.assert_not_called()


def test_store_deletion_is_scoped_and_invalid_ids_are_rejected(tmp_path):
    store=ConversationStore(tmp_path/'memory.db')
    a,b=store.create(),store.create()
    store.delete(a['id'])
    with pytest.raises(ConversationNotFound):store.get(a['id'])
    with pytest.raises(ConversationNotFound):store.get('../other-file')
    assert store.get(b['id'])['id'] == b['id']


def test_concurrent_turns_do_not_lose_history(tmp_path):
    service=conversation.ConversationService(ConversationStore(tmp_path/'memory.db'))
    ident=service.store.create()['id']
    with ThreadPoolExecutor(max_workers=4) as pool:
        results=list(pool.map(lambda _:service.respond('Xin chào',ident),range(12)))
    turns=service.store.get(ident)['turns']
    assert len(turns)==12 and len({t['id'] for t in turns})==12


def test_raw_model_output_is_not_stored_in_conversation(setup_chat):
    first=send(setup_chat,'Harry Kane từng thi đấu cho những CLB nào?')
    saved=setup_chat[0].store.get(first['conversation_id'])
    assert all('content' not in a for a in saved['turns'][0]['result'].get('attempts',[]))


def test_exact_club_name_is_not_stolen_by_person_alias():
    g=Mock(run=Mock(return_value=[{'name':'Valencia','labels':['Club'],'aliases':[],'degree':4},
                                 {'name':'Antonio Valencia','labels':['Person'],'aliases':['Valencia'],'degree':100}]))
    assert link(g,'Những người chuyển đến Valencia từng chơi cho CLB nào?') == {'club':'Valencia'}


def test_absent_full_name_is_not_replaced_with_other_person_same_surname():
    g=Mock(run=Mock(return_value=[{'name':'Yaya Touré','labels':['Person'],'aliases':['Touré'],'degree':100}]))
    assert link(g,'Kolo Touré đã huấn luyện tổng cộng bao nhiêu cầu thủ?') == {}


def test_conversation_http_api_restores_turns_without_model(tmp_path,monkeypatch):
    from fastapi.testclient import TestClient
    from app.web import server
    service=conversation.ConversationService(ConversationStore(tmp_path/'web.db'))
    monkeypatch.setattr(server.STATE,'_conversations',service)
    monkeypatch.setattr(server.STATE,'client',None)
    with_graph=Mock(side_effect=AssertionError('Greeting/history should work without graph'))
    monkeypatch.setattr(server.STATE,'graph',with_graph)
    client=TestClient(server.app)
    res=client.post('/api/ask',json={'question':'Xin chào'})
    assert res.status_code==200
    data=res.json();ident=data['conversation_id']
    restored=client.get('/api/conversations/'+ident).json()
    assert restored['turns'][0]['result']['answer']==data['answer']
    assert len(client.get('/api/conversations').json()['conversations'])==1
    assert client.post('/api/ask',json={'question':'   '}).status_code==400
    assert client.post('/api/ask',json={'question':'x'*4001}).status_code==422
    assert client.get('/api/conversations/not-a-session').status_code==404
    assert client.delete('/api/conversations/'+ident).status_code==200
    assert client.get('/api/conversations/'+ident).status_code==404


def test_web_api_passes_context_and_restores_grounded_answer(setup_chat,monkeypatch):
    from fastapi.testclient import TestClient
    from app.web import server
    service,writer,g,_=setup_chat
    monkeypatch.setattr(server.STATE,'_conversations',service)
    monkeypatch.setattr(server.STATE,'client',writer)
    monkeypatch.setattr(server.STATE,'graph',lambda:g)
    monkeypatch.setattr(server.portrait,'node_kinds',lambda graph,names:{n:NAMES[n] for n in names})
    client=TestClient(server.app)
    first=client.post('/api/ask',json={'question':'Harry Kane từng thi đấu cho các CLB nào?'}).json()
    second=client.post('/api/ask',json={'question':'Ai huấn luyện anh ấy?','conversation_id':first['conversation_id']}).json()
    assert second['resolved_question']=='Ai huấn luyện Harry Kane?'
    assert second['answer_mode']=='grounded_narrative'
    restored=client.get('/api/conversations/'+first['conversation_id']).json()
    assert len(restored['turns'])==2 and restored['turns'][-1]['result']['params']=={'person':'Harry Kane'}

@pytest.mark.parametrize('question', ['tôi tên là gì','mình tên gì','ten toi la gi','bạn có nhớ tên tôi không'])
def test_name_recall_never_overwrites_user_name(tmp_path, question):
    service=conversation.ConversationService(ConversationStore(tmp_path/'name.db'))
    first=service.respond('Mình tên Quân')
    result=service.respond(question,first['conversation_id'])
    assert 'Quân' in result['answer']
    assert service.store.get(first['conversation_id'])['memory']['user_name']=='Quân'

@pytest.mark.parametrize('question', ['tạm biệt','bye','hẹn gặp lại','ok','oke','bạn là ai','bạn tên là gì'])
def test_smalltalk_does_not_require_model_or_graph(tmp_path, question):
    service=conversation.ConversationService(ConversationStore(tmp_path/'talk.db'))
    graph=Mock(side_effect=AssertionError('Small talk should not load graph'))
    result=service.respond(question,graph=graph)
    assert result['route']=='chat'
    graph.assert_not_called()

@pytest.mark.parametrize('question', ['Nguồn đâu?','Bằng chứng đâu!','Vì sao bạn nói vậy?'])
def test_evidence_followup_accepts_punctuation_without_new_retrieval(setup_chat, question):
    first=send(setup_chat,'Harry Kane từng thi đấu cho các CLB nào?')
    result=send(setup_chat,question,first['conversation_id'])
    assert result['route']=='refine' and result['answer_mode']=='grounded_evidence'
    assert result['sources'][0]['url']==first['sources'][0]['url']
    assert setup_chat[3].call_count==1

@pytest.mark.parametrize('question', ['Liverpool hiện tại có những cầu thủ nào?', 'Đội hình Liverpool hôm nay gồm những ai?'])
def test_current_squad_is_not_inferred_from_historical_graph(tmp_path, question):
    service=conversation.ConversationService(ConversationStore(tmp_path/'current.db'))
    graph=Mock(side_effect=AssertionError('Historical edges cannot establish current squad'))
    result=service.respond(question,graph=graph)
    assert result['route']=='clarification' and 'hiện tại' in result['answer']
    graph.assert_not_called()

@pytest.mark.parametrize('question', ['HLV đang dẫn dắt Liverpool là ai?', 'HLV hiện tại của MU là ai?'])
def test_current_coach_goes_to_the_dated_head_coach_lists(question):
    # Not refused up front: the honours route answers it from head-coach lists that carry their fetch date.
    from player_graph.chatbot import honours
    assert honours.current_coach_question(question)
    assert conversation._control(question, {'turns': []}, {}) is None


@pytest.mark.parametrize('question', ['Nguồn ở đâu?', 'Cho tôi xem bằng chứng', 'Lấy ở đâu?', 'Có nguồn không?'])
def test_evidence_paraphrases_reuse_previous_facts(setup_chat, question):
    first=send(setup_chat,'Harry Kane từng thi đấu cho các CLB nào?')
    result=send(setup_chat,question,first['conversation_id'])
    assert result['route']=='refine'
    assert setup_chat[3].call_count==1


def test_unknown_favourite_reference_asks_before_retrieval(setup_chat):
    result=send(setup_chat,'Những ai từng thi đấu cho đội tôi thích?')
    assert result['route']=='clarification' and 'CLB yêu thích' in result['answer']
    setup_chat[3].assert_not_called()


def test_choosing_a_namesake_answers_the_original_question(tmp_path, monkeypatch):
    """Ronaldo nào? -> the button "Ronaldo" (Nazário) runs the first question for him, and the choice is kept."""
    people = {'Cristiano Ronaldo': 'Person', 'Ronaldo': 'Person'}

    def linker(graph, question, pins=None, **_):
        if 'Cristiano Ronaldo' in question:
            return {'person': 'Cristiano Ronaldo'}
        if 'ronaldo' in question.lower():
            if (pins or {}).get('ronaldo'):
                return {'person': pins['ronaldo']}
            raise ValueError('Tên chưa rõ: ronaldo (có thể là: Cristiano Ronaldo, Ronaldo)')
        return {}
    monkeypatch.setattr(conversation, 'link', linker)
    monkeypatch.setattr(conversation.agent, 'param_types', lambda g, p: {k: people[n] for k, n in p.items()})
    monkeypatch.setattr(conversation.portrait, 'relations', lambda g, n: [
        {'relation': 'PLAYS_FOR', 'other': 'Real Madrid', 'other_is_club': True}])
    seen = []

    def retrieve(client, graph, question, params=None, pins=None):
        p = linker(graph, question, pins=pins)
        seen.append((question, p))
        rows = [{'name': 'Real Madrid'}]
        return {'ok': True, 'route': 'planner', 'params': p, 'rows': rows, 'notes': [], 'edges': [], 'answer': '',
                'packets': [{'row_id': 'R1', 'data': rows[0], 'sources': [], 'provenance_kind': 'direct'}]}
    monkeypatch.setattr(conversation.pipeline, 'ask', Mock(side_effect=retrieve))
    service = conversation.ConversationService(ConversationStore(tmp_path / 'memory.sqlite3'))
    first = service.respond('ronaldo đá cho câu lạc bộ nào', client=Writer(), graph=object())
    assert first['route'] == 'clarification'
    assert first['choices'] == ['Cristiano Ronaldo', 'Ronaldo']
    assert 'Bạn muốn hỏi về ai' in first['answer'] and 'Real Madrid' in first['answer']
    second = service.respond('Ronaldo', first['conversation_id'], client=Writer(), graph=object())
    assert second['route'] != 'clarification'
    assert seen[-1] == ('Ronaldo đá cho câu lạc bộ nào', {'person': 'Ronaldo'})
    # Later in the same conversation "Ronaldo" still means the player chosen.
    service.respond('Ronaldo từng chơi cho những CLB nào?', first['conversation_id'], client=Writer(), graph=object())
    assert seen[-1][1] == {'person': 'Ronaldo'}
