import json
from unittest.mock import Mock

import pytest

from player_graph.chatbot import conversation, preferences
from player_graph.chatbot.memory import ConversationStore


@pytest.fixture
def chat(tmp_path, monkeypatch):
    def linker(graph, text):
        q = text.lower()
        if 'liver' in q: return {'club':'Liverpool'}
        if 'arsenal' in q: return {'club':'Arsenal'}
        return {}
    monkeypatch.setattr(conversation,'link',linker)
    monkeypatch.setattr(conversation.agent,'param_types',lambda graph,params:{k:'Club' for k in params})
    planner = Mock(side_effect=AssertionError('Personal memory must not query football facts'))
    monkeypatch.setattr(conversation.pipeline,'ask',planner)
    store = ConversationStore(tmp_path/'memory.db')
    return conversation.ConversationService(store), object(), planner


@pytest.mark.parametrize('text', [
    'mình là fan của liver', 'tôi rất thích liver', 'Tôi thích Liverpool',
    'Mình hâm mộ Liverpool', 'tôi cổ vũ liver', 'Đội bóng yêu thích của tôi là Liverpool',
])
def test_declarations_store_canonical_club_without_model_or_fact_query(chat, text):
    service,graph,planner = chat
    result = service.respond(text,graph=graph)
    assert result['route']=='chat' and 'Liverpool' in result['answer']
    assert service.store.get(result['conversation_id'])['memory']['favourite_club']=='Liverpool'
    planner.assert_not_called()


@pytest.mark.parametrize('text', [
    'tôi thích đội bóng naoif', 'tôi thích đội bóng nào', 'dội tôi thích', 'đội tôi thích là đội nào',
    'đội bóng yêu thích của tôi là đội bóng nào', 'đội bóng yêu thích của tôi là gì',
    'Tôi hâm mộ đội nào?', 'Mình là fan của đội nào?', 'CLB yêu thích của tôi',
    'đội bóng nào tôi thích', 'đội tôi thích',
])
def test_recall_paraphrases_and_typing_errors_use_same_memory(chat, text):
    service,graph,planner = chat
    first=service.respond('mình là fan của liver',graph=graph)
    restored=conversation.ConversationService(ConversationStore(service.store.path))
    result=restored.respond(text,first['conversation_id'],graph=graph)
    assert result['route']=='chat' and 'Liverpool' in result['answer']
    assert restored.store.get(first['conversation_id'])['memory']['favourite_club']=='Liverpool'
    planner.assert_not_called()


def test_recall_without_preference_asks_instead_of_saving_question_words(chat):
    service,graph,_=chat
    result=service.respond('tôi thích đội bóng nào',graph=graph)
    assert 'chưa cho mình biết' in result['answer']
    assert 'favourite_club' not in service.store.get(result['conversation_id'])['memory']


def test_recover_missed_declaration_in_existing_conversation(chat):
    service,graph,_=chat
    ident=service.store.create()['id']
    service.store.append(ident,'tôi rất thích liver',{'ok':True,'route':'planner','answer':'Old wrong football answer'},
                         {'favourite_club':'Arsenal'})
    result=service.respond('đội bóng yêu thích của tôi là đội bóng nào',ident,graph=graph)
    assert 'Liverpool' in result['answer'] and 'Arsenal' not in result['answer']


def test_forgotten_preference_is_not_recovered_from_older_history(chat):
    service,graph,_=chat
    first=service.respond('tôi thích Liverpool',graph=graph)
    ident=first['conversation_id']
    service.respond('Quên đội bóng tôi thích',ident,graph=graph)
    result=service.respond('đội tôi thích',ident,graph=graph)
    assert 'chưa cho mình biết' in result['answer']


def test_semantic_classifier_handles_an_unfamiliar_preference_form(chat):
    service,graph,_=chat
    client=Mock(complete=Mock(return_value={'content':json.dumps({'intent':'set_favourite_club','mention':'liver'})}))
    result=service.respond('fan liver từ nhỏ tới lớn là mình đây',graph=graph,client=client)
    assert result['route']=='chat' and 'Liverpool' in result['answer']
    client.complete.assert_called_once()


def test_semantic_classifier_cannot_invent_or_store_a_question_as_preference():
    client=Mock(complete=Mock(return_value={'content':json.dumps({'intent':'set_favourite_club','mention':'Chelsea'})}))
    assert preferences.classify('fan liver từ nhỏ tới lớn là mình đây',client) is None
    client.complete.return_value={'content':json.dumps({'intent':'set_favourite_club','mention':'Arsenal'})}
    assert preferences.classify('mình có thích Arsenal không?',client) is None


def test_semantic_extraction_does_not_save_a_pronoun_as_a_club():
    client=Mock(complete=Mock(return_value={'content':json.dumps({'intent':'set_favourite_club','mention':'mình'})}))
    assert preferences.classify('fan liver từ nhỏ tới lớn là mình đây',client,
                                candidate_provider=lambda text:['Liverpool']) is None
    schema=client.complete.call_args.kwargs['schema']
    assert schema['properties']['mention']['enum']==['','Liverpool']


@pytest.mark.parametrize('text', [
    'Cầu thủ nào từng thi đấu cho đội tôi thích?',
    'Đội tôi thích từng có những HLV nào?',
    'Mình thích trả lời ngắn gọn',
    'Tôi thích xem bóng đá',
])
def test_fact_questions_and_style_preferences_are_not_club_memory_reads(text):
    assert preferences.parse(text) is None


def test_club_preference_is_isolated_between_conversations(chat):
    service,graph,_=chat
    service.respond('tôi rất thích liver',graph=graph)
    other=service.respond('đội tôi thích',graph=graph)
    assert 'chưa cho mình biết' in other['answer']


def test_unclear_personal_preference_never_falls_through_to_random_football_query(chat):
    service,graph,planner=chat
    result=service.respond('fan trong tôi thích ghê',graph=graph)
    assert result['route']=='chat' and 'hiểu đúng' in result['answer']
    planner.assert_not_called()


@pytest.mark.parametrize('question', [
    'Cầu thủ nào từng thi đấu cho đội tôi thích?',
    'Cầu thủ nào từng thi đấu cho đội bóng yêu thích của tôi?',
    'Những HLV từng dẫn dắt CLB yêu thích của mình?',
])
def test_personal_club_references_remain_usable_inside_football_queries(question):
    result=preferences.replace_club_reference(question,{'favourite_club':'Liverpool'})
    assert 'Liverpool' in result and 'thích' not in result

@pytest.mark.parametrize('question', ['đừng quên tôi thích Liverpool','hãy nhớ tôi thích Liverpool','nhớ rằng mình thích Liverpool'])
def test_reminders_do_not_erase_preference(chat, question):
    service,graph,_=chat
    first=service.respond(question,graph=graph)
    assert 'Liverpool' in service.respond('đội tôi thích',first['conversation_id'],graph=graph)['answer']

@pytest.mark.parametrize('question', ['tôi thích nghe nhạc','mình thích đọc sách','tôi thích xem phim','tôi thích du lịch','mình thích chơi game'])
def test_nonfootball_hobbies_do_not_become_club_names(chat, question):
    service,graph,planner=chat
    first=service.respond('mình thích Liverpool',graph=graph)
    result=service.respond(question,first['conversation_id'],graph=graph)
    assert result['route']=='chat'
    assert service.store.get(first['conversation_id'])['memory']['favourite_club']=='Liverpool'
    planner.assert_not_called()


def test_deictic_preference_uses_only_unambiguous_club_focus(chat):
    service,graph,_=chat
    ident=service.store.create()['id']
    service.store.append(ident,'Giới thiệu Liverpool',{'ok':True,'route':'profile'}, {'focus':[{'name':'Liverpool','kind':'Club'}]})
    assert 'Liverpool' in service.respond('tôi thích đội đó',ident,graph=graph)['answer']
    assert 'Liverpool' in service.respond('đội tôi thích',ident,graph=graph)['answer']
    other=service.respond('tôi thích đội đó',graph=graph)
    assert 'CLB nào' in other['answer']
    assert 'favourite_club' not in service.store.get(other['conversation_id'])['memory']


def test_recent_semantic_declaration_is_not_overwritten_by_older_regex_declaration(chat):
    service,graph,_=chat
    first=service.respond('tôi thích Arsenal',graph=graph)
    client=Mock(complete=Mock(return_value={'content':json.dumps({'intent':'set_favourite_club','mention':'Liverpool'})}))
    service.respond('fan liver từ nhỏ tới lớn là mình đây',first['conversation_id'],graph=graph,client=client)
    assert 'Liverpool' in service.respond('đội tôi thích',first['conversation_id'],graph=graph)['answer']


def test_numeric_choice_of_favourite_club_is_remembered(chat):
    service,graph,_=chat
    ident=service.store.create()['id']
    service.store.append(ident,'tôi thích Liverpool và Arsenal',{'ok':True,'route':'chat'}, {'pending_favourite_clubs':['Liverpool','Arsenal']})
    result=service.respond('2',ident,graph=graph)
    assert 'Arsenal' in result['answer']
    assert 'Arsenal' in service.respond('đội tôi thích',ident,graph=graph)['answer']
