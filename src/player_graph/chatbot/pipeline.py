"""One question, end to end: link entities, route, plan or pick an analytics tool, answer with evidence.

Every step is returned so the interface can show the reasoning: linked entities, the chosen route,
the plan with the number of entities reached after each hop, the automatic checks, the Cypher query,
the answer rows bound to their news evidence, and the edges to draw.
"""
import re
import unicodedata

from . import agent, aggregation, communities, portrait, comparison, paths, lookups, honours
from .progress import report
from .analytics import choose_tool, tools
from .answer import career_match, evidence_packets, render
from .linking import link
from .narrative import PRESENT_NOTE
from .query import fold

ANALYTICS_CUES = ('pagerank', 'xep hang', 'trung tam', 'anh huong', 'quan trong nhat', 'hat nhan', 'loi cua mang',
                  'loi mang', 'cot loi', 'cong dong', 'thuoc nhom', 'nhom nao', 'noi voi nhau', 'ket noi voi',
                  'duong di', 'qua nhung ai', 'nhieu cau thu nhat', 'k-core', 'k core')
PRESENT_CUES = ('hien tai', 'hien dang', 'hien nay', 'hien gio', 'bay gio', 'luc nay', 'mua nay',
                'dang thi dau', 'dang dan dat', 'dang choi', 'dang khoac ao', 'dang lam', 'dang huan luyen')

# Unaccented Vietnamese ("nhung ai tung dan dat Chelsea") makes the 4B planner confuse relations. When a whole
# question carries no accents, the usual question and relation words get theirs back; lowercase words only,
# so names are never touched.
ACCENTS = {
    'huan luyen vien': 'huấn luyện viên', 'nguoi dai dien': 'người đại diện', 'chuyen nhuong': 'chuyển nhượng',
    'cau lac bo': 'câu lạc bộ', 'nhung ai': 'những ai', 'dan dat': 'dẫn dắt', 'huan luyen': 'huấn luyện',
    'thi dau': 'thi đấu', 'choi cho': 'chơi cho', 'bo nhiem': 'bổ nhiệm', 'sa thai': 'sa thải', 'chuyen den': 'chuyển đến',
    'chuyen toi': 'chuyển tới', 'cho muon': 'cho mượn', 'chi trich': 'chỉ trích', 'dong doi': 'đồng đội',
    'dai dien': 'đại diện', 'cau thu': 'cầu thủ', 'bao nhieu': 'bao nhiêu', 'tu chuc': 'từ chức', 'gia han': 'gia hạn',
    'hop dong': 'hợp đồng', 'dam phan': 'đàm phán', 'hoc tro': 'học trò', 'xung dot': 'xung đột', 'mau thuan': 'mâu thuẫn',
    'nhung': 'những', 'tung': 'từng', 'cua': 'của', 'nao': 'nào', 'duoc': 'được', 'voi': 'với', 'lan': 'lẫn', 'va': 'và',
}
ACCENT_CUES = ('dan dat', 'huan luyen', 'thi dau', 'choi cho', 'nhung ai', 'cau thu', 'bao nhieu', 'dong doi', 'chi trich',
               'tung', 'bo nhiem', 'sa thai', 'chuyen', 'dai dien', 'hoc tro', 'cho muon')


def restore_accents(question):
    if fold(question) != question.lower() or not any(re.search(rf'\b{c}\b', question) for c in ACCENT_CUES):
        return question
    for plain in sorted(ACCENTS, key=len, reverse=True):
        question = re.sub(rf'(?<!\w){plain}(?!\w)', ACCENTS[plain], question)
    return question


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


MIXED_TARGETS = re.compile(r'((?:nhung\s+)?ai)\s+(?:va|cung|lan)\s+((?:nhung\s+)?(?:doi bong|doi|clb|cau lac bo)\s+nao)')


def split_mixed(question):
    """'X chỉ trích những ai và những đội nào?' -> one question for people, one for clubs (a plan returns one type)."""
    question = unicodedata.normalize('NFC', question)
    m = MIXED_TARGETS.search(fold(question))
    if not m:
        return None
    head, tail = question[:m.start()], question[m.end():]
    return [head + question[m.start(1):m.end(1)] + tail, head + question[m.start(2):m.end(2)] + tail]


def split_questions(question):
    """'A? B?' -> ['A?', 'B?'] when a message holds several questions, each of at least three words."""
    parts = [p.strip() for p in re.split(r'(?<=[?？])\s+', question.strip()) if p.strip()]
    if len(parts) < 2 or any(len(fold(p).split()) < 3 for p in parts):
        return None
    return parts[:4]


# Shapes of question the planner has no operation for. Answering them with a plan that ignores
# the condition gives a confident wrong answer (a full list for "after 2020", a count for "who has more").
COMPARE = re.compile(r'\bso sanh\b|\bhon\b.*\b(?:hay|so voi|ai|doi nao|nguoi nao|ben nao|clb nao)\b'
                     r'|\b(?:hay|so voi|ai|doi nao|nguoi nao|ben nao|clb nao)\b.*\bhon\b')
YEAR_RANGE = re.compile(r'\b((?:19|20)\d{2})\s*(?:[-–]|den)\s*((?:19|20)\d{2})\b')
YEAR = re.compile(r'\b(?:sau|truoc|tu|den|trong|vao|giai doan|mua(?: giai)?|thoi gian)\s+(?:nam\s+)?((?:19|20)\d{2})\b'
                  r'|\bnam\s+((?:19|20)\d{2})\b')


def is_comparison(question, params):
    """Two named entities weighed against each other: "A hay B có nhiều đồng đội hơn?", "so sánh A và B"."""
    return len(params or {}) >= 2 and bool(COMPARE.search(fold(question)))


def year_filter(question):
    """The year range a question restricts itself to, or None: "sau năm 2020" -> (2021, None)."""
    q = fold(question)
    span = YEAR_RANGE.search(q)  # searched first: "giai đoạn 2016-2020" also starts like a single year
    if span:
        return int(span.group(1)), int(span.group(2))
    m = YEAR.search(q)
    if not m:
        return None
    year = int(m.group(1) or m.group(2))
    word = q[m.start():m.end()].split()[0]
    return {'sau': (year + 1, None), 'tu': (year, None), 'truoc': (None, year - 1), 'den': (None, year)}.get(word, (year, year))


def year_label(years):
    start, end = years
    if start and end:
        return f'năm {start}' if start == end else f'{start}–{end}'
    return f'từ {start}' if start else f'đến hết {end}'


UNSUPPORTED = {
    'compare': ('Mình chưa so sánh được hai bên theo tiêu chí này. Mình so sánh được số đồng đội, số CLB từng thi đấu '
                'hoặc dẫn dắt, số HLV, số học trò, và với CLB là số cầu thủ, số HLV, số cầu thủ chuyển đến. '
                'Ví dụ: “{a} hay {b} có nhiều đồng đội hơn?”.'),
    'compare_mixed': 'Mình chỉ so sánh được hai người với nhau hoặc hai CLB với nhau.',
    'year': ('Mình chưa lọc được câu hỏi này theo năm: quan hệ đồng đội, HLV–cầu thủ và dòng chuyển nhượng được suy ra '
             'từ Wikidata, không gắn với năm cụ thể. Bạn có thể hỏi lại không kèm năm.'),
}

# What to count for a comparison, from the words of the question: (needs all, needs any, hop, noun).
COMPARE_PERSON = [
    ((), ('dong doi',), 'teammates', 'đồng đội'),
    ((), ('hoc tro', 'cau thu da huan luyen', 'cau thu da dan dat'), 'players_coached', 'học trò'),
    (('clb',), ('dan dat', 'huan luyen', 'lam hlv'), 'clubs_managed', 'CLB từng dẫn dắt'),
    (('cau lac bo',), ('dan dat', 'huan luyen', 'lam hlv'), 'clubs_managed', 'CLB từng dẫn dắt'),
    ((), ('hlv', 'huan luyen vien'), 'coaches_of_player', 'HLV từng huấn luyện'),
    ((), ('clb', 'cau lac bo', 'doi bong'), 'clubs_played_for', 'CLB từng thi đấu'),
]
COMPARE_CLUB = [
    ((), ('hlv', 'huan luyen vien', 'dan dat'), 'managers_of_club', 'HLV'),
    ((), ('chieu mo', 'mua', 'chuyen nhuong', 'chuyen den'), 'players_transferred_in', 'cầu thủ chuyển đến'),
    ((), ('cau thu', 'nguoi'), 'players_of_club', 'cầu thủ'),
]


def compare(graph, question, params, years, out):
    """Count the same thing for each named entity and weigh them, without the model: "A hay B có nhiều X hơn?"."""
    types = agent.param_types(graph, params)
    keys = list(params)[:2]
    if types[keys[0]] != types[keys[1]]:
        return {**out, 'ok': False, 'stage': 'unsupported', 'reason': 'compare', 'message': UNSUPPORTED['compare_mixed']}
    q = fold(question)
    table = COMPARE_CLUB if types[keys[0]] == 'Club' else COMPARE_PERSON
    pick = next(((hop, noun) for every, some, hop, noun in table
                 if all(w in q for w in every) and any(w in q for w in some)), None)
    names = [params[k] for k in keys]
    if pick is None:
        return {**out, 'ok': False, 'stage': 'unsupported', 'reason': 'compare',
                'message': UNSUPPORTED['compare'].format(a=names[0], b=names[1])}
    hop, noun = pick
    if years and agent.HOPS[hop][0] not in agent.DATED:
        return {**out, 'ok': False, 'stage': 'unsupported', 'reason': 'year', 'message': UNSUPPORTED['year']}
    bounds = agent.year_params(years) if years else {}
    counts = []
    for key in keys:
        cypher, _ = agent.compile_plan({'chains': [{'from': key, 'hops': [hop]}], 'output': 'count'}, types, years=years)
        counts.append(graph.run(cypher, {**params, **bounds})[0]['count'])
    (a, b), (x, y) = names, counts
    verdict = (f'Hai bên bằng nhau.' if x == y else
               f'Như vậy **{a if x > y else b}** nhiều hơn {abs(x - y)}.')
    source = ('được suy ra từ thời gian cùng CLB trên Wikidata' if agent.HOPS[hop][0] not in agent.DATED
              else 'đếm từ các quan hệ đã được báo chí ghi nhận' + (f' ({year_label(years)})' if years else ''))
    answer = f'Theo dữ liệu đang có, **{a}** có **{x}** {noun}, **{b}** có **{y}** {noun}. {verdict}\n\n_Số liệu {source}._'
    rows = [{'name': n, 'count': c} for n, c in zip(names, counts)]
    return {**out, 'ok': True, 'route': 'compare', 'rows': rows, 'answer': answer, 'edges': [],
            'compare': {'hop': hop, 'noun': noun},
            'packets': [{'row_id': f'R{i + 1}', 'data': r, 'sources': [], 'provenance_kind': 'aggregate'} for i, r in enumerate(rows)]}


# What the graph does not hold, so such questions get a plain answer at once instead of a model call and a dead end.
NOT_STORED = [
    (r'sinh nam|nam sinh|bao nhieu tuoi|\btuoi\b|quoc tich|nguoi nuoc nao|vi tri thi dau|choi o vi tri|chieu cao|can nang',
     'tiểu sử như năm sinh, tuổi, quốc tịch hay vị trí thi đấu'),
    (r'bao nhieu ban\b|ban thang|ghi ban|kien tao|so tran|ra san|the do|the vang|phong do',
     'thống kê thi đấu như bàn thắng, kiến tạo hay số trận'),
    (r'vo dich|ty so|ket qua tran|bang xep hang|xep thu|danh hieu|\bcup\b',
     'kết quả trận đấu, danh hiệu hay bảng xếp hạng'),
    (r'bao nhieu tien|phi chuyen nhuong|gia tri chuyen nhuong|muc luong|(?<!so )\bluong\b|trieu euro|trieu bang|trieu usd',
     'số tiền chuyển nhượng hay tiền lương'),
]
FOOTBALL = re.compile(r'\b(bong da|cau thu|hlv|huan luyen|clb|cau lac bo|doi bong|doi hinh|chuyen nhuong|dong doi|premier|'
                      r'ngoai hang|tran dau|mua giai|giai dau|mang (?:dong doi|quan he|luoi)|pagerank|cong dong|hat nhan|k-core|hop dong|cho muon|'
                      r'sa thai|bo nhiem|dan dat|thi dau|tien dao|thu mon|hau ve|tien ve|chi trich|nguoi dai dien|football|club|player|coach)\b')
SCOPE = ('Mình trả lời về mạng quan hệ bóng đá Anh trong kho dữ liệu: cầu thủ từng thi đấu cho CLB nào, HLV nào dẫn dắt ai, '
         'đồng đội, chuyển nhượng, ai chỉ trích ai, và các chỉ số mạng như PageRank hay cộng đồng.')


def suggestions(graph, params):
    """Two questions the graph can answer, about the entity just asked about when there is one."""
    if params:
        key, name = next(iter(params.items()))
        if agent.param_types(graph, {key: name})[key] == 'Club':
            return [f'Những ai từng dẫn dắt {name}?', f'Cầu thủ nào từng thi đấu cho {name}?']
        return [f'{name} từng thi đấu cho những CLB nào?', f'Ai từng huấn luyện {name}?']
    return ['Harry Kane từng thi đấu cho những CLB nào?', 'Ai có PageRank cao nhất trong mạng đồng đội?']


# Requests for something other than football facts ("viết code Python…"); "mảng" (array) is not "mạng" (network).
NOT_FOOTBALL = re.compile(r'\b(code|python|javascript|java|sql|lap trinh|thuat toan|ham so|bai tho|cong thuc nau)\b')


def out_of_scope(graph, question, params, out):
    """A plain, immediate answer for questions outside the graph, with questions that would work instead."""
    q = fold(question)
    if re.search(r'\b(?:ngay nao|ngay may|thang nao|nam nao|khi nao|bao gio|luc nao|thoi diem nao|tu khi nao)\b',q) and re.search(r'chuyen|gia nhap|ky hop dong|cho muon|bo nhiem|sa thai|gia han|dan dat|roi|den|thi dau',q):
        return {**out,'ok':False,'stage':'unsupported','reason':'event_date',
                'message':'Kho dữ liệu hiện chưa lưu ngày chính xác của sự kiện này. Các mốc thời gian gắn với quan hệ là ngày đăng bài báo, nên mình không thể dùng chúng để khẳng định ngày chuyển nhượng, ký hợp đồng hoặc bổ nhiệm. Mình có thể tra cứu quan hệ và các bài báo làm bằng chứng để bạn kiểm tra thêm.',
                'followups':suggestions(graph,params)}
    if not re.search(r'\w', q):
        return {**out, 'ok': False, 'stage': 'out_of_scope',
                'message': 'Bạn muốn hỏi gì về cầu thủ, HLV hay CLB? Bạn có thể thử một trong các câu dưới đây.',
                'followups': suggestions(graph, params)}
    if not params and NOT_FOOTBALL.search(q):
        return {**out, 'ok': False, 'stage': 'out_of_scope',
                'message': 'Câu hỏi này nằm ngoài phạm vi của mình. ' + SCOPE + ' Bạn có thể thử một trong các câu dưới đây.',
                'followups': suggestions(graph, params)}
    missing = next((label for pattern, label in NOT_STORED if re.search(pattern, q)), None)
    if missing:
        message = (f'Kho dữ liệu không lưu {missing}; mình chỉ có các quan hệ được báo chí ghi nhận '
                   '(thi đấu cho, dẫn dắt, chuyển nhượng, chỉ trích…) và các quan hệ suy ra từ Wikidata.')
    elif any(cue in q for cue in ANALYTICS_CUES) or communities.is_global(question, params):
        return None
    elif not params and not FOOTBALL.search(q):
        message = 'Câu hỏi này nằm ngoài phạm vi của mình. ' + SCOPE
    else:
        return None
    return {**out, 'ok': False, 'stage': 'out_of_scope', 'message': message + ' Bạn có thể thử một trong các câu dưới đây.',
            'followups': suggestions(graph, params)}


WHY = re.compile(r'\b(vi sao|tai sao|ly do|nguyen nhan|vi dau|why)\b')
# Which relation a "why" question is about, from its verb; without one, any relation with articles.
WHY_RELATIONS = [('sa thai', 'DISMISSED_MANAGER'), ('tu chuc', 'RESIGNED_FROM'), ('bo nhiem', 'APPOINTED_MANAGER_OF'),
                 ('cho muon', 'LOANED_TO'), ('gia han', 'EXTENDED_CONTRACT_WITH'), ('chi trich', 'CRITICIZES'),
                 ('xung dot', 'CONFLICTS_WITH'), ('mau thuan', 'CONFLICTS_WITH'), ('dam phan', 'NEGOTIATES_TO_SIGN'),
                 ('chuyen', 'TRANSFERRED_TO'), ('mua', 'TRANSFERRED_TO'), ('ban', 'TRANSFERRED_TO'),
                 ('dan dat', 'MANAGES'), ('huan luyen', 'MANAGES'), ('thi dau', 'PLAYS_FOR'), ('choi cho', 'PLAYS_FOR')]
RELATION_VI = {'DISMISSED_MANAGER': 'sa thải', 'RESIGNED_FROM': 'từ chức tại', 'APPOINTED_MANAGER_OF': 'được bổ nhiệm dẫn dắt',
               'LOANED_TO': 'được cho mượn tới', 'EXTENDED_CONTRACT_WITH': 'gia hạn hợp đồng với', 'CRITICIZES': 'chỉ trích',
               'CONFLICTS_WITH': 'có xung đột với', 'NEGOTIATES_TO_SIGN': 'đàm phán chiêu mộ', 'TRANSFERRED_TO': 'chuyển tới',
               'MANAGES': 'dẫn dắt', 'PLAYS_FOR': 'thi đấu cho', 'REPRESENTS': 'là người đại diện của'}


CONFIRM = re.compile(r'\b(xac nhan|co phai|phai khong|dung khong|co dung|co that|that su|hay khong|hay chua|co tung\b.*\b(?:khong|chua))\b')
CONFIRM_RELATIONS = [(r'choi cho|thi dau cho|khoac ao|choi o|thi dau o', 'PLAYS_FOR', 'từng thi đấu cho'),
                     (r'dan dat|huan luyen|cam quan|lam hlv', 'MANAGES', 'từng dẫn dắt'),
                     (r'sa thai', 'DISMISSED_MANAGER', 'từng bị sa thải bởi'),
                     (r'cho muon', 'LOANED_TO', 'từng được cho mượn tới'),
                     (r'chuyen (?:den|sang|toi)|gia nhap', 'TRANSFERRED_TO', 'từng chuyển tới')]


def confirm(graph, question, params, out):
    """"Xác nhận giúp tôi là X từng chơi cho Y": a direct yes or no from one person-club edge, or None."""
    q = fold(question)
    # Asking whether A and B are teammates is not asking for their shared neighbours.
    teammate_cue = re.search(r'\bdong doi\b|\b(?:choi|da|thi dau) (?:cung|chung) (?:(?:mot )?doi|nhau)\b|\bcung thi dau\b', q)
    common_cue = re.search(r'\bdong doi chung\b|\bchung (?:nhung |cac )?dong doi\b|\b(?:ai|nguoi nao)\b', q)
    boolean_cue = CONFIRM.search(q) or re.search(r'\b(?:khong|chua|ko)\b', q)
    if teammate_cue and boolean_cue and not common_cue:
        if len(params) != 2:
            return {**out, 'ok': False, 'stage': 'confirmation', 'message':
                    'Mình cần nhận diện đủ hai cầu thủ để kiểm tra họ có là đồng đội không. '
                    'Bạn viết rõ hai tên nhé; mình sẽ không thay câu hỏi này bằng danh sách đồng đội của một người.'}
        types = agent.param_types(graph, params)
        if all(types.get(k) == 'Person' for k in params):
            if year_filter(question):
                return {**out, 'ok': False, 'stage': 'unsupported', 'message':
                        'Cạnh đồng đội suy diễn hiện chưa đủ dữ kiện để xác nhận quan hệ vào năm bạn hỏi. '
                        'Mình không thể dùng ngày đăng báo để thay cho thời gian thi đấu cùng nhau.'}
            a, b = params.values()
            rows = graph.run('''MATCH (a:Person {canonical_name:$person})-[r:TEAMMATE_OF]-(b:Person {canonical_name:$other})
                RETURN r.clubs AS clubs, r.years_together AS years_together''', {'person': a, 'other': b})
            found = bool(rows)
            if found:
                ids = sorted({club for r in rows for club in (r.get('clubs') or [])})
                clubs = graph.run('''MATCH (c:Club) WHERE c.entity_id IN $ids OR c.qid IN $ids
                    RETURN DISTINCT c.canonical_name AS name ORDER BY name LIMIT 20''', {'ids': ids}) if ids else []
                at = ' tại ' + ', '.join(f'**{r["name"]}**' for r in clubs) if clubs else ''
                answer = ('Mình chưa thể xác nhận chắc chắn hai người là đồng đội ở đội một. '
                          f'Đồ thị có ghi nhận một liên kết đồng đội trực tiếp giữa **{a}** và **{b}**{at}. '
                          'Tuy nhiên, đây là cạnh suy ra từ khoảng thời gian thuộc cùng CLB trên Wikidata, '
                          'chưa phải bằng chứng hai người cùng thi đấu ở đội một. Dữ liệu có thể lẫn giai đoạn '
                          'đội trẻ, hợp đồng hoặc cho mượn.')
            else:
                answer = (f'Mình chưa tìm thấy liên kết đồng đội trực tiếp giữa **{a}** và **{b}** trong đồ thị. '
                          'Điều này không đủ để kết luận họ chưa từng là đồng đội, vì dữ liệu có thể chưa đầy đủ.')
            return {**out, 'ok': True, 'route': 'confirm', 'rows': [], 'answer': answer,
                    'confirmed': None, 'graph_recorded': found,
                    'verification_status': 'inferred_unverified' if found else 'not_found',
                    'edges': [(a, 'TEAMMATE_OF', b)] if found else [], 'answer_mode': 'grounded_confirmation'}
        return {**out, 'ok': False, 'stage': 'confirmation', 'message':
                'Quan hệ đồng đội cần hai cầu thủ. Bạn hãy nêu rõ tên hai người muốn kiểm tra.'}
    if len(params) != 2:
        return None
    plain_yes_no = re.search(r'\b(?:khong|chua|ko)\s*[?.!]*$', q) and not re.search(
        r'\b(?:ai|nao|bao nhieu|nhung|cac|dong doi|hoc tro)\b', q)
    if not CONFIRM.search(q) and not plain_yes_no:
        return None
    types = agent.param_types(graph, params)
    person = next((v for k, v in params.items() if types.get(k) == 'Person'), None)
    club = next((v for k, v in params.items() if types.get(k) == 'Club'), None)
    relation = next(((rel, vi) for cue, rel, vi in CONFIRM_RELATIONS if re.search(cue, q)), None)
    if not (person and club and relation):
        return None
    if year_filter(question):
        return {**out, 'ok': False, 'stage': 'unsupported', 'reason': 'event_year',
                'message': 'Mình có ngày đăng bài báo nhưng chưa đủ dữ liệu để xác nhận quan hệ này vào đúng năm bạn hỏi.'}
    rel, vi = relation
    rows = graph.run(f'''MATCH (p:Person {{canonical_name: $person}})-[r:{rel}]-(c:Club {{canonical_name: $club}})
        RETURN count(r) AS count, head(collect(p.qid)) AS person_qid, head(collect(c.qid)) AS club_qid''', {'person': person, 'club': club})
    found = bool(rows and rows[0]['count'])
    corroborated = career_match(rel, rows[0].get('person_qid'), rows[0].get('club_qid')) if found else None
    answer = (f'Kho dữ liệu ghi nhận **{person}** {vi} **{club}**.' if found else
              f'Mình chưa tìm thấy bằng chứng trong đồ thị để xác nhận **{person}** {vi} **{club}**.')
    if found and rel in ('MANAGES', 'PLAYS_FOR'):
        answer += (' Hồ sơ Wikidata cũng ghi nhận vai trò này.' if corroborated else
                   ' Đây là quan hệ trích xuất từ báo. Mình chưa xác nhận được vai trò này bằng hồ sơ Wikidata.')
    return {**out, 'ok': True, 'route': 'confirm', 'rows': [], 'answer': answer,
            'confirmed': True if found and (rel not in ('MANAGES', 'PLAYS_FOR') or corroborated) else None,
            'graph_recorded': found,
            'edges': [(person, rel, club)] if found else [], 'answer_mode': 'grounded_narrative'}


def why(graph, question, params, out):
    """Answer "why" from what the graph does hold: the relation, how many articles report it, and links to read.

    The published graph keeps article links but not the reasons, so the model is not asked to explain:
    it could only guess."""
    q = fold(question)
    names = list(params.values())
    cued = [rel for cue, rel in WHY_RELATIONS if cue in q][:1]

    def find(relations):
        return graph.run('''MATCH (a:FootballEntity)-[r]-(b:FootballEntity)
            WHERE a.canonical_name IN $names AND type(r) IN $relations AND (size($names) = 1 OR b.canonical_name IN $names)
            WITH DISTINCT r
            RETURN startNode(r).canonical_name AS subject, type(r) AS relation, endNode(r).canonical_name AS object,
                   r.evidence_count AS articles, r.first_publication AS first, r.last_publication AS last,
                   r.assertion_ids[..6] AS assertions
            ORDER BY articles DESC LIMIT 3''', {'names': names, 'relations': relations})
    # The verb's relation first; between two named entities, any reported relation if that one is absent.
    rows = find(cued or sorted(agent.DATED)) if cued or len(names) > 1 else []
    if not rows:
        return {**out, 'ok': True, 'route': 'why', 'rows': [], 'edges': [], 'answer_mode': 'grounded_narrative', 'answer':
                'Mình chưa tìm thấy quan hệ nào như vậy trong kho dữ liệu, nên cũng không có bài báo để giải thích lý do.'}
    sources, lines = [], []
    for row in rows:
        when = row['first'][:4] + ('' if row['first'][:4] == row['last'][:4] else '–' + row['last'][:4])
        lines.append(f"**{row['subject']}** {RELATION_VI.get(row['relation'], row['relation'])} **{row['object']}** "
                     f"({row['articles']} bài báo, {when})")
        articles = graph.run('''UNWIND $ids AS aid
            MATCH (:ExtractionAssertion {assertion_id: aid})-[:EVIDENCED_BY]->(a:SourceArticle)
            RETURN DISTINCT a.title AS title, a.canonical_url AS url, a.published_at AS published
            ORDER BY published LIMIT 4''', {'ids': row['assertions']})
        for a in articles:
            if a.get('url') and a['url'] not in [s['url'] for s in sources] and len(sources) < 5:
                sources.append({'id': len(sources) + 1, 'url': a['url'], 'quote': a.get('title') or ''})
    answer = ('Kho dữ liệu ghi nhận ' + '; '.join(lines) + ', nhưng chỉ lưu đường dẫn bài báo chứ không lưu nội dung '
              'giải thích lý do, nên mình không tự suy đoán.')
    answer += (' Bạn có thể đọc lý do trong các bài báo nguồn: ' + ', '.join(f"[{s['id']}]({s['url']})" for s in sources) + '.'
               if sources else '')
    return {**out, 'ok': True, 'route': 'why', 'rows': [{'name': r['object'], **r} for r in rows], 'sources': sources,
            'answer': answer, 'edges': [(r['subject'], r['relation'], r['object']) for r in rows], 'answer_mode': 'grounded_narrative'}


NOT_NAMES = {'clb', 'hlv', 'ngoai', 'hang', 'anh', 'premier', 'league', 'epl', 'ai', 'cau', 'doi', 'nhung', 'trong',
             'co', 'toi', 'ban', 'neu', 'vi', 'tai', 'khi', 'hay', 'liet', 'cho', 'so', 'top', 'mang', 'pagerank',
             'wikidata', 'leiden', 'xac', 'tinh', 'tim', 'ke'}
RELATION_CUE = re.compile(r'choi|thi dau|khoac ao|dan dat|huan luyen|dong doi|sa thai|chi trich|chuyen|cho muon|'
                          r'dai dien|bo nhiem|clb|cau lac bo|doi bong|cau thu|hlv')


def unlinked_name(question):
    """A capitalised name the linker could not resolve ("Johnny Bravoson từng…"), or None.

    Only for football questions; a single capitalised word opening the sentence is just sentence case."""
    if not RELATION_CUE.search(fold(question)):
        return None
    words = re.findall(r'[^\W\d_]+', unicodedata.normalize('NFC', question))
    runs, run = [], []
    for i, w in enumerate(words + ['.']):
        if w[0].isupper() and fold(w) not in NOT_NAMES:
            run.append((i, w))
            continue
        if run and (len(run) >= 2 or run[0][0] > 0):
            runs.append([w for _, w in run])
        run = []
    return ' '.join(max(runs, key=len)) if runs else None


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
    if name == 'network_communities':
        return (f'Thành phần liên thông lớn nhất của mạng đồng đội được chia thành **{len(rows)} cộng đồng Leiden**. '
                'Các nhóm được tính từ cấu trúc liên kết, không đồng nghĩa với một CLB:\n\n' + '\n'.join(
                    f'- **{r["name"]}**: {r["count"]} người; lõi {r["nucleus"]["k"]}-core '
                    f'({r["nucleus"]["size"]} người). Một số thành viên trung tâm: '
                    + ', '.join(r['central_people'][:3]) + '.' for r in rows))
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


def ask(client, graph, question, params=None, pins=None):
    if paths.requested(question):
        return {'question':question,'notes':[],**paths.execute(graph,question)}
    parts = (split_compound(question) or split_questions(question) or split_mixed(question)) if params is None else None
    if parts:
        # One plan returns one kind of answer: ask each part on its own and show them together.
        results = [(part, ask(client, graph, part, **({'pins': pins} if pins else {}))) for part in parts]
        merged = {}
        for _, r in results:
            merged.update(r.get('params') or {})
        return {'question': question, 'notes': [], 'ok': any(r['ok'] for _, r in results), 'route': 'compound',
                'params': merged, 'parts': results,
                'message': next((r.get('message') for _, r in results if not r['ok']), '')}
    question = restore_accents(question)
    out = {'question': question, 'notes': []}
    if any(cue in fold(question) for cue in PRESENT_CUES):
        out['notes'].append(PRESENT_NOTE)
        out['present'] = True
    report('linking')
    mentions = []
    try:
        params = params if params is not None else link(graph, question, corrections=out.setdefault('corrections', []), mentions=mentions, **({'pins': pins} if pins else {}))
    except ValueError as error:
        return {**out, 'ok': False, 'stage': 'linking', 'message': str(error)}
    out['params'] = params
    if len(mentions) == 1:
        out['focus_mention'] = mentions[0][0]
    years = year_filter(question)
    if years:
        out['years'] = years
        out['year_note'] = (f'Kết quả được lọc theo năm đăng của các bài báo ghi nhận quan hệ ({year_label(years)}), '
                            'không hẳn là năm sự việc diễn ra.')
        out['notes'].append(out['year_note'])
    if honours.requested(question):
        # Titles and head-coach tenures come from Wikidata season winners, not from the news graph.
        report('analytics')
        done = honours.execute(client, graph, question, params, years)
        if done is not None:
            notes = [n for n in out['notes'] if n != out.get('year_note')
                     and not (n == PRESENT_NOTE and done.get('tool') == 'current_coach')]
            return {**out, 'notes': notes, **done}
    outside = out_of_scope(graph, question, params, out)
    if outside:
        return outside
    for typed, name, kind in mentions:
        if kind != 'Club':
            continue
        ambiguous = re.search(r'\bduoc\s+' + re.escape(fold(typed))
                              + r'\s+cho muon (?:den|toi)\s*(?=,|\?|$)', fold(question))
        if ambiguous:
            clearer = question[:ambiguous.start()] + 'được cho mượn tới ' + name + question[ambiguous.end():]
            return {**out, 'ok': False, 'route': 'clarification', 'stage': 'loan_direction',
                    'message': f'Bạn muốn tìm cầu thủ được mượn tới **{name}**, hay cầu thủ được **{name}** cho đội khác mượn? '
                               'Cụm từ vừa rồi chưa rõ chiều cho mượn.',
                    'followups': [clearer]}
    if is_comparison(question, params):
        # "Ai có ít … hơn?" is answered by comparison.py, which names the side with fewer; compare() covers
        # every other comparison (more criteria, year filters, refusals) and any "fewer" one comparison.py cannot count.
        if not years and re.search(r'\bit\b.*\bhon\b', fold(question)):
            fewer = comparison.execute(graph, question, params)
            if fewer and fewer.get('ok'):
                return {**out, **fewer}
        return compare(graph, question, params, years, out)
    if params and WHY.search(fold(question)):
        return why(graph, question, params, out)
    confirmed = confirm(graph, question, params, out)
    if confirmed:
        return confirmed
    out['route'] = route(question, params)
    if years and out['route'] != 'planner':
        # Community summaries and the network tools describe the whole period at once.
        return {**out, 'ok': False, 'stage': 'unsupported', 'reason': 'year', 'message': UNSUPPORTED['year']}
    path_request = paths.connection_requested(question)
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
        report('communities')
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
        # A missing offline summary must not turn a supported network question into
        # an unrelated model-selected count or lookup. Compute the current graph.
        if params:
            return {**out, 'ok': False, 'stage': 'communities', 'message':
                    'Chưa có tóm tắt cộng đồng theo CLB cho đồ thị này. Bạn có thể hỏi các cộng đồng của toàn mạng, '
                    'hoặc nêu một cầu thủ để xem người đó thuộc cộng đồng nào.'}
        rows = tools(graph, 'network_communities', {})
        return {**out, 'ok': True, 'route': 'analytics', 'tool': 'network_communities', 'args': {},
                'rows': rows, 'edges': [], 'answer': _tool_answer('network_communities', {}, rows),
                'notes': [*out['notes'], 'Tính trực tiếp trên graph đang kết nối; không cần tóm tắt ngoại tuyến.']}

    if out['route'] == 'analytics':
        report('analytics')
        try:
            name, args, _ = choose_tool(client, question, params)
        except (ValueError, KeyError, TypeError):
            unknown = unlinked_name(question) if not params else None
            if unknown:
                return {**out, 'ok': False, 'stage': 'linking', 'unknown_name': unknown,
                        'message': f'Mình không tìm thấy **{unknown}** trong kho dữ liệu, nên không có thông tin để trả lời. '
                                   'Bạn kiểm tra lại chính tả hoặc thử tên đầy đủ nhé.',
                        'followups': suggestions(graph, params)}
            if not params:
                return {**out, 'ok': False, 'stage': 'analytics',
                        'message': 'Mình chưa có dữ liệu hoặc công cụ phù hợp để trả lời câu này. '
                                   'Kho dữ liệu hiện hỗ trợ các mối liên hệ cầu thủ–CLB, HLV, đồng đội, chuyển nhượng và phân tích mạng. '
                                   'Bạn có thể hỏi, chẳng hạn: “Harry Kane từng chơi cho những CLB nào?”.',
                        'followups': suggestions(graph, params)}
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

    report('planning')
    known = lookups.match(question, params, mentions)
    if known:
        plan, types = known
        query, _ = agent.compile_plan(plan, types, requested_limit(question), years)
        rows = graph.run(query, {**params, **(agent.year_params(years) if years else {})})
        result = {'ok': True, 'plan': plan, 'query': query, 'rows': rows,
                  'provenance': agent.provenance(plan, types), 'checks': [], 'attempts': []}
        out['route'] = 'lookup'
    else:
        result = agent.generate_v3(client, graph, question, params, limit=requested_limit(question), years=years)
    out.update({k: result.get(k) for k in ('plan', 'query', 'checks', 'escalated', 'attempts', 'fast')})
    if any(p.startswith(('V1','V3','V5','V6')) for p in result.get('checks') or []):
        return {**out, 'ok':False, 'stage':'verification',
                'message':'Truy vấn chưa đáp ứng đầy đủ tên, quan hệ hoặc loại kết quả bạn hỏi. Mình chưa có câu trả lời tin cậy; bạn có thể tách yêu cầu thành từng bước để mình kiểm tra đúng điều kiện không?'}
    if not result['ok']:
        message = ('Mình không tìm được cách trả lời câu này từ các quan hệ trong kho dữ liệu. ' + SCOPE
                   if result.get('unsupported') else 'Mình chưa hiểu rõ câu hỏi này; bạn thử diễn đạt khác hoặc chọn một câu dưới đây.')
        return {**out, 'ok': False, 'stage': 'planner', 'message': message, 'followups': suggestions(graph, params)}
    if years and not agent.dated(result['plan']):
        return {**out, 'ok': False, 'stage': 'unsupported', 'reason': 'year', 'message': UNSUPPORTED['year']}
    report('evidence')
    types = agent.param_types(graph, params)
    rows = result['rows']
    exclude_anchors = bool(re.search(r'(?:clb|cau lac bo|doi bong)\s+nao\s+khac', fold(question)))
    filtered_total = None
    if exclude_anchors and agent.check(result['plan'], types) == 'Club':
        excluded = [v for k,v in params.items() if types[k]=='Club']
        if excluded:
            base = result['query'].rsplit(' RETURN ',1)[0]
            base += (' AND ' if ' WHERE ' in base else ' WHERE ') + 'NOT ans.canonical_name IN $excluded_anchors'
            query_params = {**params, **(agent.year_params(years) if years else {}), 'excluded_anchors':excluded}
            out['query'] = base + ' RETURN ' + result['query'].rsplit(' RETURN ',1)[1]
            rows = graph.run(out['query'],query_params)
            filtered_total = graph.run(base+' RETURN count(DISTINCT ans) AS count',query_params)[0]['count']
            out['excluded_anchors'] = excluded
    packets, text = _answer(graph, rows, result['provenance'], params)
    answers = [r['name'] for r in rows if r.get('name')]
    trace = agent.trace(graph, result['plan'], params, types, years)
    total = trace[-1]['count'] if len(result['plan']['chains']) == 1 and result['plan']['output'] == 'list' else None
    if filtered_total is not None:
        total = filtered_total
    if result['provenance'].get('kind') != 'direct':
        text = text.replace(' [kết quả truy vấn graph; chưa gắn bằng chứng riêng]', '') + \
            '\n\n_Kết quả suy ra qua nhiều bước trên đồ thị; đường suy luận được vẽ ở đồ thị con bên dưới._'
    coach_note = _coach_note(graph, result['plan'], params, types, years)
    if coach_note:
        text += f'\n\n_{coach_note}_'
    return {**out, 'ok': True, 'rows': rows, 'packets': packets, 'answer': text, 'total': total, 'trace': trace,
            'coach_note': coach_note,
            'edges': portrait.plan_edges(graph, result['plan'], params, types, answers) if answers else []}


COACH_HOPS = {'managers_of_club', 'managers_dismissed', 'managers_appointed'}


def _coach_note(graph, plan, params, types, years):
    """News-extracted coaches of a club checked against the club's head-coach list (Wikipedia/Wikidata)."""
    chains = plan.get('chains') or []
    if len(chains) != 1 or len(chains[0]['hops']) != 1 or chains[0]['hops'][0] not in COACH_HOPS:
        return None
    key = chains[0]['from']
    if types.get(key) != 'Club':
        return None
    query, _ = agent.compile_plan({'chains': chains, 'output': 'list'}, types, 100, years)
    names = [r['name'] for r in graph.run(query, {**params, **(agent.year_params(years) if years else {})})]
    missing = honours.head_coach_check(graph, params[key], names)
    if not missing:
        return None
    return (f'Đối chiếu với danh sách HLV trưởng của {params[key]} (Wikipedia/Wikidata): không có '
            + ', '.join(missing[:6]) + (f' và {len(missing) - 6} người khác' if len(missing) > 6 else '')
            + '. Quan hệ này có thể bị trích sai từ báo, hoặc người đó chỉ là HLV đội trẻ, trợ lý.')
