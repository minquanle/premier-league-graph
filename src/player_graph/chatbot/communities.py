"""Community summaries for questions about the whole network (the global search of GraphRAG).

Each Leiden community of the teammate network is described by facts computed on the graph (its main
clubs, its nucleus, its most central people, the coaches most of its members played under). Qwen3-4B
turns each fact sheet into a short summary once, offline. A global question is then answered from the
summaries of the relevant communities, and the answer cites them as [C1], [C2], ...
"""
import json
from pathlib import Path

from . import portrait
from .query import fold

ROOT = Path(__file__).resolve().parents[3]
GLOBAL_CUES = ('cac cong dong', 'nhung cong dong', 'bao nhieu cong dong', 'cac nhom', 'nhung nhom', 'bao nhieu nhom',
               'cac cum', 'nhung cum', 'chia thanh', 'tong quan mang', 'cau truc mang', 'cau truc cua mang',
               'nhom cau thu nao', 'cong dong nao', 'cum nao')

SUMMARY_SYSTEM = (
    'Bạn tóm tắt một cộng đồng trong mạng đồng đội bóng đá (hai cầu thủ nối nhau khi từng chơi cùng CLB trong cùng '
    'giai đoạn). Chỉ dùng dữ kiện được cho, không thêm hiểu biết bên ngoài, không bịa số liệu. Trả về JSON gồm '
    '"title" (tối đa 8 từ) và "summary" (3-4 câu tiếng Việt): cộng đồng xoay quanh CLB nào, hạt nhân gồm những ai '
    'và độ gắn kết (k của hạt nhân), những người trung tâm, HLV mà nhiều thành viên từng chơi dưới quyền.')
SUMMARY_SCHEMA = {'type': 'object', 'properties': {'title': {'type': 'string'}, 'summary': {'type': 'string'}},
                  'required': ['title', 'summary'], 'additionalProperties': False}
ANSWER_SYSTEM = (
    'Bạn trả lời câu hỏi về cấu trúc mạng đồng đội bóng đá, CHỈ dựa trên các tóm tắt cộng đồng được cho. '
    'Trích dẫn cộng đồng bằng mã như [C1], [C2]. Nếu tóm tắt không đủ để trả lời, hãy nói rõ. Trả lời ngắn gọn '
    'bằng tiếng Việt, tối đa 6 câu.')


def facts(graph):
    """One fact sheet per Leiden community, largest first; every number is computed, not generated."""
    m = portrait.network_measures(graph)
    sheets = []
    for i, group in enumerate(m['groups']):
        ids = sorted(group)
        clubs = graph.run('''MATCH (p:Person)-[:PLAYS_FOR]->(c:Club) WHERE p.entity_id IN $ids
            RETURN c.canonical_name AS name, count(DISTINCT p) AS n ORDER BY n DESC, name LIMIT 5''', {'ids': ids})
        coaches = graph.run('''MATCH (p:Person)-[:PLAYED_UNDER]->(c:Person) WHERE p.entity_id IN $ids
            RETURN c.canonical_name AS name, count(DISTINCT p) AS n ORDER BY n DESC, name LIMIT 5''', {'ids': ids})
        central = sorted(ids, key=lambda n: (-m['pagerank'][n], m['names'].get(n, n)))[:6]
        nuc = portrait.nucleus(m, i, top=6)
        sheets.append({'id': f'C{i + 1}', 'size': len(ids),
                       'main_clubs': [[r['name'], r['n']] for r in clubs],
                       'coaches_played_under': [[r['name'], r['n']] for r in coaches],
                       'central_people': [m['names'].get(n, n) for n in central],
                       'nucleus': {'k': nuc['k'], 'size': nuc['size'], 'members': nuc['members']}})
    return sheets


def summarize(client, sheet):
    messages = [{'role': 'system', 'content': SUMMARY_SYSTEM},
                {'role': 'user', 'content': json.dumps(sheet, ensure_ascii=False)}]
    out = json.loads(client.complete(messages, schema=SUMMARY_SCHEMA, temperature=0, max_tokens=600)['content'])
    return {**sheet, 'title': out['title'].strip(), 'summary': out['summary'].strip()}


def path(run):
    return ROOT / 'reports' / f'community_summaries_{run}.json'


def load(run):
    p = path(run)
    return json.loads(p.read_text(encoding='utf-8'))['communities'] if p.exists() else None


def is_global(question, params):
    """A question about the network as a whole, with no person to anchor it."""
    q = fold(question)
    return 'person' not in (params or {}) and any(cue in q for cue in GLOBAL_CUES)


def relevant(question, summaries):
    """Communities whose clubs or people the question names; all of them when it names none."""
    q = fold(question)
    names = lambda s: [c for c, _ in s['main_clubs'][:3]] + s['central_people'] + s['nucleus']['members']
    hits = [s for s in summaries if any(fold(n) in q for n in names(s) if len(n) > 3)]
    return hits or summaries


def answer(client, question, summaries):
    chosen = relevant(question, summaries)
    # Stored prose can confuse the six example members with the actual nucleus size.
    # Build global-answer context from computed facts, never from unverified generated summaries.
    context = json.dumps([{'id': s['id'], 'title': s['title'], 'community_size': s['size'],
                          'nucleus_size': s['nucleus']['size'], 'nucleus_k': s['nucleus']['k'],
                          'example_members_only': s['nucleus']['members'],
                          'central_people': s['central_people'], 'main_clubs': s['main_clubs'],
                          'coaches_played_under': s['coaches_played_under']} for s in chosen], ensure_ascii=False)
    messages = [{'role': 'system', 'content': ANSWER_SYSTEM},
                {'role': 'user', 'content': f'Dữ kiện tính từ đồ thị:\n{context}\nDanh sách example_members_only chỉ là ví dụ, không phải toàn bộ hạt nhân. '
                 'Số người của cộng đồng là community_size; số người của hạt nhân là nucleus_size.\n\nCâu hỏi: ' + question}]
    text = client.complete(messages, temperature=0, max_tokens=700)['content'].strip()
    return text, [s['id'] for s in chosen]
