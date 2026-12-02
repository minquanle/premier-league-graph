"""One question, end to end: link entities, route, plan or pick an analytics tool, answer with evidence.

Every step is returned so the interface can show the reasoning: linked entities, the chosen route,
the plan with the number of entities reached after each hop, the automatic checks, the Cypher query,
the answer rows bound to their news evidence, and the edges to draw.
"""
import re

from . import agent, aggregation, communities, portrait, comparison, paths
from .analytics import choose_tool, tools
from .answer import evidence_packets, render
from .linking import link
from .query import fold

ANALYTICS_CUES = ('pagerank', 'xep hang', 'trung tam', 'anh huong', 'quan trong nhat', 'hat nhan', 'loi cua mang',
                  'loi mang', 'cot loi', 'cong dong', 'thuoc nhom', 'nhom nao', 'noi voi nhau', 'ket noi voi',
                  'duong di', 'qua nhung ai', 'nhieu cau thu nhat', 'k-core', 'k core')
PRESENT_CUES = ('hien tai', 'dang thi dau', 'dang dan dat', 'bay gio')


DEFAULT_LIMIT, MAX_LIMIT = 20, 100


def requested_limit(question):
    """How many results the question asks for: "15 cầu thủ", "liệt kê 30", "tất cả"; else the default."""
    q = fold(question)
    if re.search(r'\b(tat ca|toan bo|day du)\b', q):
        return MAX_LIMIT
    m = (re.search(r'\b(\d{1,3})\s*(cau thu|nguoi|clb|cau lac bo|hlv|doi|ten|ket qua|thanh vien|cai)', q)
         or re.search(r'\b(?:liet ke|ke ten|neu|top|cho toi)\s*(\d{1,3})\b', q))
    return max(1, min(int(m.group(1)), MAX_LIMIT)) if m else DEFAULT_LIMIT


COUNT_NOUN = r'(\d{1,3})\s+(cau thu|huan luyen vien|hlv|nguoi dai dien|cau lac bo|clb)'


def split_compound(question):
    """'15 cầu thủ và 5 HLV của Liverpool' -> ['… 15 cầu thủ của Liverpool', '… 5 HLV của Liverpool'], else None."""
    import unicodedata
    question = unicodedata.normalize('NFC', question)
    q = fold(question)  # same length as the NFC text, so offsets carry over
    found = list(re.finditer(COUNT_NOUN, q))
    if len(found) < 2:
        return None
    for left, right in zip(found, found[1:]):
        if not re.fullmatch(r'\s*(,|va|,\s*va|cung)\s*', q[left.end():right.start()]):
            return None
    head = question[:found[0].start()].strip() or 'Kể tên'
    tail = question[found[-1].end():].strip()
    return [' '.join(x for x in (head, question[m.start():m.end()], tail) if x) for m in found]


def route(question, params):
    q = fold(question)
    if communities.is_global(question, params):
        return 'global'
    if not params or any(cue in q for cue in ANALYTICS_CUES):
        return 'analytics'
    return 'planner'


def _answer(graph, rows, provenance, params):
    packets = evidence_packets(graph, rows, provenance, params)
    # Rows come from the query and names are rendered by code; each row cites its first own source.
    selection = {'items': [{'row_id': p['row_id'], 'source_ids': [s['source_id'] for s in p['sources'][:1]]}
                           for p in packets]}
    return packets, render(selection, packets)


def _tool_answer(name, args, rows):
    """Readable text for each analytics tool; numbers come straight from the computed rows."""
    if not rows:
        return 'Không tìm thấy kết quả trong đồ thị (có thể hai người không nối với nhau trong 6 bước đồng đội).'
    names = [r.get('name') for r in rows]
    if name == 'path_between':
        return (f'Chuỗi đồng đội ngắn nhất ({len(rows) - 1} bước): ' + ' → '.join(f'**{n}**' for n in names)
                + '\n\nMỗi mũi tên là một cặp từng thi đấu cùng CLB trong cùng giai đoạn (suy ra từ Wikidata).')
    if name == 'network_core':
        return (f'Lõi trong cùng của mạng đồng đội là **{rows[0]["count"]}-core**: mỗi người trong đó có ít nhất '
                f'{rows[0]["count"]} đồng đội cũng thuộc lõi. Tiêu biểu (theo số đồng đội): ' + ', '.join(names) + '.')
    if name == 'community_nucleus':
        return (f'{args.get("person")} thuộc một cộng đồng Leiden; hạt nhân (lõi k trong cộng đồng) gồm: '
                + ', '.join(f'{r["name"]} ({r["count"]} đồng đội trong nhóm)' for r in rows) + '.')
    if name == 'pagerank_teammates':
        return 'Xếp hạng PageRank trên mạng đồng đội (α = 0,85):\n' + '\n'.join(
            f'{i + 1}. {r["name"]}: {r["score"]:.5f}' for i, r in enumerate(rows))
    if name == 'top_clubs':
        return 'CLB có nhiều người từng thi đấu nhất trong đồ thị:\n' + '\n'.join(
            f'{i + 1}. {r["name"]}: {r["count"]} người' for i, r in enumerate(rows))
    if name == 'count_players':
        return f'{args.get("club")} có **{rows[0]["count"]}** người từng thi đấu được ghi nhận trong đồ thị.'
    return '\n'.join(str(r) for r in rows)


def _tool_edges(graph, name, rows):
    names = [r['name'] for r in rows if r.get('name')]
    if name == 'path_between':
        return [(a, 'TEAMMATE_OF', b) for a, b in zip(names, names[1:])]
    if name in ('network_core', 'community_nucleus', 'pagerank_teammates'):
        m = portrait.network_measures(graph)
        ids = [m['ids'][n] for n in names if n in m['ids']]
        sub = m['network'].subgraph(ids)
        return [(m['names'][a], 'TEAMMATE_OF', m['names'][b]) for a, b in sub.edges()]
    return []


def ask(client, graph, question, params=None):
    if paths.requested(question):
        return {'question':question,'notes':[],**paths.execute(graph,question)}
    parts = split_compound(question) if params is None else None
    if parts:
        # One plan returns one kind of answer: ask each part on its own and show them together.
        results = [(part, ask(client, graph, part)) for part in parts]
        merged = {}
        for _, r in results:
            merged.update(r.get('params') or {})
        return {'question': question, 'notes': [], 'ok': any(r['ok'] for _, r in results), 'route': 'compound',
                'params': merged, 'parts': results,
                'message': next((r.get('message') for _, r in results if not r['ok']), '')}
    out = {'question': question, 'notes': []}
    if any(cue in fold(question) for cue in PRESENT_CUES):
        out['notes'].append('Đồ thị lưu quan hệ đã được báo chí ghi nhận theo thời gian, không phải trạng thái hiện tại.')
    try:
        params = params if params is not None else link(graph, question)
    except ValueError as error:
        return {**out, 'ok': False, 'stage': 'linking', 'message': str(error)}
    out['params'] = params
    out['route'] = route(question, params)
    path_request = bool(re.search(r'qua nhung ai|di qua ai|phai qua ai|duong di|duong noi|noi voi nhau|noi voi .* qua|ket noi .* qua', fold(question)))
    if path_request:
        if re.search(r'(?:qua|dung)\s+\d+\s+(?:nguoi|cau thu|buoc)|tranh|khong qua|bat buoc', fold(question)):
            return {**out,'ok':False,'stage':'path', 'message':'Công cụ hiện tìm đường đồng đội ngắn nhất. Yêu cầu số người trung gian chính xác hoặc bắt buộc/tránh một người cần điều kiện riêng; mình chưa thể khẳng định đường ngắn nhất đáp ứng điều kiện đó.'}
        types = agent.param_types(graph, params) if params else {}
        if len(params)!=2 or any(t!='Person' for t in types.values()) or len(types)!=2:
            return {**out,'ok':False,'stage':'path',
                    'message':'Bạn muốn tìm đường đồng đội giữa hai cầu thủ nào? Mình cần nhận diện đủ hai tên để tìm đúng điểm đầu và điểm cuối.'}
        names = list(params.values())
        args = {'person':names[0], 'other':names[1]}
        rows = tools(graph,'path_between',args)
        return {**out,'ok':True,'route':'analytics','tool':'path_between','args':args,'rows':rows,
                'answer':_tool_answer('path_between',args,rows),'edges':_tool_edges(graph,'path_between',rows)}
    compared = comparison.execute(graph, question, params)
    if compared is not None:
        return {**out, **compared}
    if params and re.search(r'\b(?:chua|khong)\s+(?:tung\s+)?(?:choi|thi dau|khoac ao|dan dat)|\b(?:hoac|ngoai tru)\b', fold(question)):
        return {**out, 'ok':False, 'stage':'scope',
                'message':'Mình cần xác định rõ nhóm ban đầu trước khi lọc loại trừ hoặc kết hợp các lựa chọn. Bạn hãy tìm nhóm cầu thủ trước, rồi hỏi “Trong số đó ai chưa từng chơi cho Liverpool?”; mình sẽ lọc theo dữ liệu đã ghi nhận.'}

    if out['route'] == 'global':
        run = graph.run('MATCH (n:FootballEntity) RETURN n.dataset_id AS run LIMIT 1')[0]['run']
        summaries = communities.load(run)
        if summaries:
            text, used = communities.answer(client, question, summaries)
            m = portrait.network_measures(graph)
            members = [n for s in summaries if s['id'] in used for n in s['nucleus']['members'][:4]]
            ids = [m['ids'][n] for n in members if n in m['ids']]
            edges = [(m['names'][a], 'TEAMMATE_OF', m['names'][b]) for a, b in m['network'].subgraph(ids).edges()]
            return {**out, 'ok': True, 'communities': [s for s in summaries if s['id'] in used],
                    'answer': text, 'edges': edges}
        out['route'] = 'analytics'
        out['notes'].append('Chưa có tóm tắt cộng đồng cho graph này; dùng công cụ phân tích.')

    if out['route'] == 'analytics':
        try:
            name, args, _ = choose_tool(client, question, params)
        except (ValueError, KeyError, TypeError):
            if not params:
                return {**out, 'ok': False, 'stage': 'analytics',
                        'message': 'Mình chưa có dữ liệu hoặc công cụ phù hợp để trả lời câu này. '
                                   'Kho dữ liệu hiện hỗ trợ các mối liên hệ cầu thủ–CLB, HLV, đồng đội, chuyển nhượng và phân tích mạng. '
                                   'Bạn có thể hỏi, chẳng hạn: “Harry Kane từng chơi cho những CLB nào?”.'}
            out['route'] = 'planner'
            out['notes'].append('Không khớp công cụ phân tích, chuyển sang lập kế hoạch truy vấn.')
        else:
            if name == 'filter_by_count':
                computed = aggregation.execute(graph, args)
                return {**out, **computed, 'ok': True, 'tool': name, 'args': args,
                        'answer': aggregation.answer(args, computed['rows'], computed['total']), 'edges': [],
                        'notes': [*out['notes'], 'Đếm các thực thể khác nhau trong dữ liệu; không phải toàn bộ lịch sử sự nghiệp.']}
            rows = tools(graph, name, args)
            return {**out, 'ok': True, 'tool': name, 'args': args, 'rows': rows,
                    'answer': _tool_answer(name, args, rows), 'edges': _tool_edges(graph, name, rows)}

    result = agent.generate_v3(client, graph, question, params, limit=requested_limit(question))
    out.update({k: result.get(k) for k in ('plan', 'query', 'checks', 'escalated', 'attempts', 'fast')})
    if any(p.startswith(('V1','V3','V5')) for p in result.get('checks') or []):
        return {**out, 'ok':False, 'stage':'verification',
                'message':'Truy vấn chưa đáp ứng đầy đủ tên, quan hệ hoặc loại kết quả bạn hỏi. Mình chưa có câu trả lời tin cậy; bạn có thể tách yêu cầu thành từng bước để mình kiểm tra đúng điều kiện không?'}
    if not result['ok']:
        message = ('Câu hỏi nằm ngoài những gì đồ thị lưu trữ.' if result.get('unsupported')
                   else 'Chưa lập được kế hoạch hợp lệ cho câu hỏi này; hãy diễn đạt rõ hơn.')
        return {**out, 'ok': False, 'stage': 'planner', 'message': message}
    types = agent.param_types(graph, params)
    rows = result['rows']
    exclude_anchors = bool(re.search(r'(?:clb|cau lac bo|doi bong)\s+nao\s+khac', fold(question)))
    filtered_total = None
    if exclude_anchors and agent.check(result['plan'], types) == 'Club':
        excluded = [v for k,v in params.items() if types[k]=='Club']
        if excluded:
            base = result['query'].rsplit(' RETURN ',1)[0]
            base += ' WHERE NOT ans.canonical_name IN $excluded_anchors'
            query_params = {**params,'excluded_anchors':excluded}
            out['query'] = base + ' RETURN ' + result['query'].rsplit(' RETURN ',1)[1]
            rows = graph.run(out['query'],query_params)
            filtered_total = graph.run(base+' RETURN count(DISTINCT ans) AS count',query_params)[0]['count']
            out['excluded_anchors'] = excluded
    packets, text = _answer(graph, rows, result['provenance'], params)
    answers = [r['name'] for r in rows if r.get('name')]
    trace = agent.trace(graph, result['plan'], params, types)
    total = trace[-1]['count'] if len(result['plan']['chains']) == 1 and result['plan']['output'] == 'list' else None
    if filtered_total is not None:
        total = filtered_total
    if result['provenance'].get('kind') != 'direct':
        text = text.replace(' [kết quả truy vấn graph; chưa gắn bằng chứng riêng]', '') + \
            '\n\n_Kết quả suy ra qua nhiều bước trên đồ thị; đường suy luận được vẽ ở đồ thị con bên dưới._'
    return {**out, 'ok': True, 'rows': rows, 'packets': packets, 'answer': text, 'total': total, 'trace': trace,
            'edges': portrait.plan_edges(graph, result['plan'], params, types, answers) if answers else []}
