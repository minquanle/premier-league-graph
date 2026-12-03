from unittest.mock import Mock
import pytest
from player_graph.chatbot import pipeline

@pytest.mark.parametrize('question', ['Adama Traoré chuyển đến westham ngày nào','salah chuyển đến liverpool ngày nào','Salah gia nhập Liverpool khi nào?','Mourinho bị sa thải lúc nào?','Kane ký hợp đồng tháng nào?'])
def test_event_date_question_never_becomes_count_or_invented_publication_date(monkeypatch,question):
 monkeypatch.setattr(pipeline,'link',lambda *a,**kw:{'person':'Mohamed Salah'})
 monkeypatch.setattr(pipeline,'suggestions',lambda *a:[])
 planner=Mock(side_effect=AssertionError('No event-date field exists'))
 monkeypatch.setattr(pipeline.agent,'generate_v3',planner)
 result=pipeline.ask(Mock(),Mock(),question)
 assert not result['ok'] and result['reason']=='event_date'
 assert 'ngày đăng bài báo' in result['message']
 planner.assert_not_called()


def test_article_year_filter_still_allowed():
 assert pipeline.year_filter('Cầu thủ nào chuyển đến Liverpool năm 2017?')
