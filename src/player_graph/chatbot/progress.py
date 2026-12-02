"""Stage reports while a question is being answered, so an interface can show what is happening.

The web server sets a reporter for the thread answering one request; the pipeline calls report() at each
stage. Without a reporter (benchmarks, tests, Streamlit) report() does nothing.
"""
import contextvars

CURRENT = contextvars.ContextVar('chatbot_progress', default=None)

STAGES = {
    'context': 'Đang đọc lại ngữ cảnh cuộc trò chuyện…',
    'linking': 'Đang nhận diện cầu thủ, HLV và CLB…',
    'planning': 'Đang lập kế hoạch truy vấn trên đồ thị…',
    'rethinking': 'Kế hoạch đầu bị cảnh báo, đang suy nghĩ lại…',
    'analytics': 'Đang tính toán trên mạng đồng đội…',
    'communities': 'Đang đọc tóm tắt các cộng đồng…',
    'evidence': 'Đang lấy bằng chứng và bài báo nguồn…',
    'writing': 'Đang viết câu trả lời…',
}


def report(stage):
    reporter = CURRENT.get()
    if reporter is not None:
        reporter(stage)
