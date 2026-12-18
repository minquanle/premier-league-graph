"""Conversational answers grounded in the current retrieved rows and row-bound sources."""
import json
import re

from .query import fold

SYSTEM = '''Bạn là trợ lý bóng đá Premier League, đang trò chuyện bằng tiếng Việt.
Viết câu trả lời tự nhiên, trực tiếp, có liên kết giữa các ý, như một người trợ lý hiểu câu hỏi.
CHỈ dùng dữ kiện trong CONTEXT của lượt này. Lịch sử chỉ giúp hiểu cách hỏi và sở thích; không phải bằng chứng.
Không thêm kiến thức bóng đá từ trí nhớ, không suy ra quan hệ hiện tại từ quan hệ lịch sử.
Trả lời đúng câu hỏi, không đọc lại tên cột hay nói "có N kết quả khớp". Với số đếm hãy nói đó là số người/CLB gì.
Danh sách ngắn có thể viết thành đoạn; danh sách dài dùng gạch đầu dòng và một câu dẫn có ý nghĩa.
Luôn viết rõ tên người/CLB trong câu; mã [R1] chỉ là chú thích nguồn, không thay thế tên.
Không chỉ trả một chuỗi tên: hãy có một câu trả lời đầy đủ với chủ ngữ và vị ngữ.
Giữ nguyên thứ tự các dòng kết quả, nhất là xếp hạng và đường đi; không tự sắp xếp lại.
Vai trò Player/Coach không cho biết quốc tịch hoặc tình trạng hiện tại. Không tự thêm quốc tịch, năm sinh,
thành tích hay chữ "cựu" cho một vai trò nếu dữ kiện không nêu rõ.
Nếu chỉ là một phần kết quả, nói rõ giới hạn, không coi số dòng hiển thị là tổng số.
Với filter_by_count, nêu tổng số khớp (R0), số đang hiển thị và điều kiện lọc; mỗi dòng có số liên kết riêng.
related_names là danh sách dùng để đếm DISTINCT. Số CLB được ghi nhận trong kho dữ liệu có thể chưa đủ toàn bộ sự nghiệp.
Phân biệt cạnh từ báo và đường suy diễn Wikidata; đồng đội của A từng làm việc với HLV B không chứng minh B huấn luyện A.
Phép giao các nhánh trả về người/CLB chung của các đầu vào, không chứng minh các đầu vào có quan hệ trực tiếp.
Đồng đội chung của A và B có thể chơi cùng mỗi người ở CLB và thời gian khác nhau; không suy ra A và B cùng đội.
Với chân dung, outgoing=true nghĩa là nhân vật đang hỏi là đầu quan hệ; outgoing=false là chiều ngược lại.
Mỗi nhận định từ dữ liệu phải gắn mã dòng [R1], [R2]... đúng dòng cung cấp thông tin.
Chỉ dùng mã có trong CONTEXT. Không tự viết URL, mã nguồn khác, ngày, tên hoặc số liệu chưa được cung cấp.
Nếu dữ liệu rỗng, nói chưa tìm thấy trong kho dữ liệu; không kết luận sự việc chưa từng xảy ra.
Nếu present_tense_question=true: không viết "hiện đang", "hiện tại", "hiện nay", "bây giờ", "đang thi đấu/dẫn dắt";
chỉ nói các quan hệ đã được ghi nhận trong dữ liệu.
Nếu người dùng xin giải thích bằng chứng, trình bày mối liên hệ và câu trích có sẵn, không bịa lý do.
Các câu gợi ý là câu hỏi tiếp theo ngắn, liên quan ngữ cảnh, tối đa 2 câu; không khẳng định sự kiện mới.
Trả JSON {"answer":"câu trả lời tiếng Việt có [R...]", "followups":["câu hỏi", "câu hỏi"]}.
'''
SCHEMA = {'type': 'object', 'properties': {'answer': {'type': 'string'},
          'followups': {'type': 'array', 'items': {'type': 'string'}, 'maxItems': 2}},
          'required': ['answer', 'followups'], 'additionalProperties': False}


def facts_for(result, limit=30):
    packets = result.get('packets') or [
        {'row_id': f'R{i+1}', 'data': row, 'sources': [], 'provenance_kind': 'aggregate'}
        for i, row in enumerate(result.get('rows') or [])]
    return [{'row_id': p['row_id'], 'data': p['data'], 'kind': p.get('provenance_kind'),
             'sources': [{k: s[k] for k in ('source_id', 'quote', 'url', 'rule', 'witnesses') if k in s}
                         for s in p.get('sources', [])[:2]]} for p in packets[:limit]]


def _citations(text, facts):
    by_id = {p['row_id']: p for p in facts}
    # Small models often group adjacent citations; that is valid if every referenced row exists.
    text = re.sub(r'\[((?:R\d+)(?:\s*[,;]\s*R\d+)+)\]',
                  lambda m: ' '.join(f'[{x}]' for x in re.findall(r'R\d+', m.group(1))), text)
    used = re.findall(r'\[(R\d+)\]', text)
    if not set(used) <= set(by_id) or (facts and not used):
        raise ValueError('Answer does not cite available result rows')
    if re.search(r'https?://|\]\(', text) or '<' in text or '>' in text:
        raise ValueError('The model must use row references, not invent links or markup')
    # A row code used as a noun ("[R1] là HLV...") must not disappear when inferred rows have no URL.
    # Expand it from the actual row, never from model memory.
    for ident in dict.fromkeys(used):
        data = by_id[ident]['data']
        name = data.get('name')
        if name and fold(str(name)) not in fold(text):
            text = text.replace(f'[{ident}]', f'**{name}** [{ident}]', 1)
        elif not name and data.get('count') is not None and not re.search(r'\d', re.sub(r'\[R\d+\]', '', text)):
            text = text.replace(f'[{ident}]', str(data['count']) + f' [{ident}]', 1)
    # Numbers must be in retrieved fields (or explicit display counts), not invented by the writer.
    context = json.dumps([{k: p[k] for k in ('data', 'sources')} for p in facts], ensure_ascii=False)
    for claim in ('người Anh', 'người Pháp', 'người Đức', 'người Bồ Đào Nha', 'người Tây Ban Nha',
                  'người Brazil', 'người Argentina', 'cựu huấn luyện viên', 'cựu HLV', 'sinh năm'):
        if fold(claim) in fold(text) and fold(claim) not in fold(context):
            raise ValueError('Unsupported biographical claim: ' + claim)
    allowed = set(re.findall(r'\d+(?:[.,]\d+)*', context))
    for p in facts:
        for v in p['data'].values():
            if isinstance(v, float):
                allowed.update(format(v, f'.{n}f').rstrip('0').rstrip('.').replace('.', ',') for n in range(1, 7))
                allowed.update(format(v, f'.{n}f').rstrip('0').rstrip('.') for n in range(1, 7))
    prose = re.sub(r'\[R\d+\]', '', text)
    if any(n not in allowed for n in re.findall(r'\d+(?:[.,]\d+)*', prose)):
        raise ValueError('Unverified number in generated prose')

    sources, indices = [], {}
    def replace(m):
        p = by_id[m.group(1)]
        source = next((s for s in p.get('sources', []) if s.get('url')), None)
        if source:
            url = source['url']
            if not re.match(r'^https?://[^\s<>"()]+$', url):
                return ''
            if url not in indices:
                indices[url] = len(sources)+1
                sources.append({'id': indices[url], **source})
            return f'[{indices[url]}]({url})'
        return ''  # inferred/aggregate rows are explained by their graph trace, not a fabricated article
    text = re.sub(r'[ \t]+', ' ', re.sub(r'\[(R\d+)\]', replace, text))
    return _tidy(text), sources


def _tidy(text):
    """Punctuation left behind where row codes without an article link were removed:
    "Kenny Dalglish [R6], [R7], [R8]" -> "Kenny Dalglish,,," must read "Kenny Dalglish,"."""
    text = re.sub(r' +([,.;:!?])', r'\1', text)
    text = re.sub(r'(?:,\s*){2,}', ', ', text)          # runs of commas
    text = re.sub(r',\s*([.;:!?])', r'\1', text)         # a comma right before the end of a sentence
    text = re.sub(r'(^|\n)\s*,\s*', r'\1', text)         # a line that now starts with a comma
    text = re.sub(r',\s*(\n|$)', r'.\1', text)           # ...or ends with one
    return re.sub(r' {2,}', ' ', text).strip()


def _shared_teammates(result):
    """An intersection of teammate sets proves shared neighbours, not a direct teammate edge.

    Keep this relation meaning in code: a row citation alone cannot validate a
    writer's claim that the two anchors played together at an invented club.
    """
    plan = result.get('plan') or {}
    chains = plan.get('chains') or []
    params = result.get('params') or {}
    if len(chains) < 2 or any(c.get('hops') != ['teammates'] for c in chains):
        return None
    anchors = [params.get(c.get('from')) for c in chains]
    if any(not isinstance(n, str) or not n for n in anchors) or len(set(anchors)) != len(anchors):
        return None
    who = ', '.join(f'**{n}**' for n in anchors[:-1]) + ' và **' + anchors[-1] + '**'
    rows = result.get('rows') or []
    names = [str(r['name']) for r in rows if r.get('name')]
    if plan.get('output') == 'count':
        if len(rows) != 1 or not isinstance(rows[0].get('count'), int):
            return None
        answer = f'Trong dữ liệu hiện có, {who} có **{rows[0]["count"]} đồng đội chung**.'
    elif plan.get('output') == 'list':
        if not names:
            answer = f'Mình chưa tìm thấy đồng đội chung của {who} trong dữ liệu hiện có.'
        else:
            total = result.get('total')
            if isinstance(total, int) and total >= len(names):
                answer = f'Trong dữ liệu hiện có, {who} có **{total} đồng đội chung**.'
                if total > len(names):
                    answer += f' Mình đang hiển thị {len(names)} người:'
            else:
                answer = f'Những người từng là đồng đội của cả {who} gồm:'
            answer += '\n\n' + (', '.join(f'**{n}**' for n in names) + '.' if len(names) <= 8
                                   else '\n'.join(f'- **{n}**' for n in names))
    else:
        return None
    answer += ('\n\nMỗi người trong danh sách có thể từng chơi cùng từng cầu thủ ở CLB hoặc thời gian khác nhau. '
               'Phép tìm đồng đội chung không khẳng định các cầu thủ được hỏi từng thi đấu cùng nhau.'
               if names else '\n\nKết quả này không đủ để kết luận các cầu thủ được hỏi từng thi đấu cùng nhau hay chưa.')
    return {'answer': answer, 'sources': [], 'followups': [], 'displayed_names': names,
            'answer_mode': 'grounded_shared_teammates'}


RELATION_TEXT = {
    'clubs_played_for': ('CLB', 'mà {s} từng thi đấu cho'),
    'players_of_club': ('cầu thủ', 'từng thi đấu cho {s}'),
    'clubs_managed': ('CLB', 'mà {s} từng dẫn dắt'),
    'managers_of_club': ('HLV', 'từng dẫn dắt {s}'),
    'transfer_destinations': ('CLB', 'mà {s} từng chuyển nhượng đến'),
    'players_transferred_in': ('cầu thủ', 'từng chuyển nhượng đến {s}'),
    'loan_destinations': ('CLB', 'mà {s} từng được cho mượn đến'),
    'players_loaned_in': ('cầu thủ', 'từng được cho mượn đến {s}'),
    'contract_extended_with': ('CLB', 'mà {s} từng gia hạn hợp đồng'),
    'players_extended_by': ('cầu thủ', 'từng gia hạn hợp đồng với {s}'),
    'clubs_negotiating_for': ('CLB', 'từng đàm phán chiêu mộ {s}'),
    'negotiation_targets': ('cầu thủ', 'mà {s} từng đàm phán chiêu mộ'),
    'clubs_appointed_by': ('CLB', 'từng bổ nhiệm {s} làm HLV'),
    'managers_appointed': ('HLV', 'từng được {s} bổ nhiệm'),
    'clubs_dismissed_by': ('CLB', 'từng sa thải {s}'),
    'managers_dismissed': ('HLV', 'từng bị {s} sa thải'),
    'clubs_resigned_from': ('CLB', 'mà {s} từng từ chức'),
    'clients_of_agent': ('người', 'được {s} đại diện'),
    'agents_of': ('người đại diện', 'của {s}'),
    'criticized_targets': ('người', 'từng bị {s} chỉ trích'),
    'critics_of': ('người', 'từng chỉ trích {s}'),
    'clubs_criticized': ('CLB', 'từng bị {s} chỉ trích'),
    'critics_of_club': ('người', 'từng chỉ trích {s}'),
    'conflicts_with': ('người', 'có xung đột với {s}'),
    'teammates': ('đồng đội', 'của {s}'),
    'coaches_of_player': ('HLV', 'từng huấn luyện {s}'),
    'players_coached': ('cầu thủ', 'từng được {s} huấn luyện'),
    'transfer_flow_to': ('CLB', 'từng nhận cầu thủ chuyển từ {s}'),
    'transfer_flow_from': ('CLB', 'từng có cầu thủ chuyển sang {s}'),
}


def _relation_answer(result, memory):
    """Keep relation direction in the answer tied to the executed plan.

    Correct row citations alone cannot validate a model's claim about who
    coached whom. These closed-catalogue results have an exact meaning already;
    express that meaning directly, including nested hops and intersections.
    """
    plan, params = result.get('plan') or {}, result.get('params') or {}
    if (result.get('selection') or {}).get('constraints') or result.get('tool'):
        return None
    chains = plan.get('chains') or []
    if not chains or plan.get('output') not in ('list', 'count'):
        return None
    descriptions, noun = [], ''
    for chain in chains:
        subject = params.get(chain.get('from'))
        if not subject or not chain.get('hops'):
            return None
        subject = f'**{subject}**'
        for hop in chain['hops']:
            if hop not in RELATION_TEXT:
                return None
            noun, clause = RELATION_TEXT[hop]
            description = noun + ' ' + clause.format(s=subject)
            subject = 'các ' + description
        descriptions.append(description)
    rows = result.get('rows') or []
    facts = facts_for(result, limit=100)
    names = [str(r['name']) for r in rows if r.get('name')]
    scope = (' ' + descriptions[0]) if len(descriptions) == 1 else (
        f' {noun} cùng thuộc các nhóm: ' + '; '.join(descriptions))
    if plan['output'] == 'count':
        if len(rows) != 1 or type(rows[0].get('count')) is not int:
            return None
        answer = f'Trong dữ liệu hiện có, mình tìm được **{rows[0]["count"]}**' + scope + '.'
        sources = []
    elif not names:
        answer, sources = 'Mình chưa tìm thấy' + scope + ' trong dữ liệu hiện có.', []
    else:
        by_name = {str(p['data'].get('name')): p['row_id'] for p in facts}
        total = result.get('total')
        displayed = names[:8] if memory.get('style') == 'short' else names
        answer = 'Theo dữ liệu hiện có,' + scope + ' gồm:'
        if isinstance(total, int) and total > len(displayed):
            answer += f' (hiển thị {len(displayed)} trong tổng số {total})'
        def render_names(items):
            cited = [f'**{n}**' + (f' [{by_name[n]}]' if n in by_name else '') for n in items]
            return ', '.join(cited) + '.' if len(cited) <= 8 else '\n'.join('- ' + n for n in cited)

        checked = {p['data']['name']: p['career_match'] for p in result.get('packets', [])
                   if 'career_match' in p and p['data'].get('name')}
        if checked and any(checked.get(n) is not True for n in displayed):
            matched = [n for n in displayed if checked.get(n) is True]
            pending = [n for n in displayed if checked.get(n) is not True]
            answer = 'Kết quả đối chiếu cho nhóm' + scope + '.'
            if isinstance(total, int) and total > len(displayed):
                answer += f' Đang hiển thị {len(displayed)} trong tổng số {total} kết quả.'
            if matched:
                answer += '\n\nHồ sơ Wikidata cũng ghi nhận vai trò tại CLB:\n' + render_names(matched)
            answer += '\n\nĐồ thị trích xuất từ báo, còn cần kiểm chứng:\n' + render_names(pending)
            displayed = matched + pending
        else:
            answer += '\n\n' + render_names(displayed)
        answer, sources = _citations(answer, facts + ([{'row_id': 'R0', 'data': {'total': total, 'shown': len(displayed)}, 'sources': []}]
                                                     if isinstance(total, int) else []))
        names = displayed
    derived = {'teammates', 'coaches_of_player', 'players_coached', 'transfer_flow_to', 'transfer_flow_from'}
    if any(h in derived for c in chains for h in c['hops']):
        answer += '\n\nĐồ thị suy ra liên kết từ các giai đoạn ở cùng CLB trên Wikidata.' if not any(
            h.startswith('transfer_flow') for c in chains for h in c['hops']) else '\n\nDòng chuyển đội được suy ra từ các giai đoạn sự nghiệp trên Wikidata.'
    return {'answer': answer, 'sources': sources, 'followups': [], 'displayed_names': names,
            'answer_mode': 'grounded_relation'}


def fallback(result):
    """Still answer in sentences if the model is offline or its prose fails validation."""
    shared = _shared_teammates(result)
    if shared is not None:
        return shared['answer'], shared['sources']
    relation = _relation_answer(result, {})
    if relation is not None:
        return relation['answer'], relation['sources']
    rows = result.get('rows') or [p['data'] for p in result.get('packets') or []]
    if result.get('tool') == 'filter_by_count':
        from .aggregation import answer
        return answer(result['args'], rows, result['total'], (result.get('selection') or {}).get('constraints')), []
    if not rows:
        return ('Mình chưa tìm thấy thông tin phù hợp trong dữ liệu đang có. '
                'Bạn có thể thử một tên đầy đủ hoặc đổi cách hỏi để mình tìm tiếp.'), []
    if result.get('route') == 'profile':
        name = rows[0]['name']
        roles = {'Player': 'cầu thủ', 'Coach': 'huấn luyện viên', 'Agent': 'người đại diện', 'Club': 'câu lạc bộ'}
        known_roles = [roles[r] for r in rows[0].get('roles', []) if r in roles]
        text = f'**{name}** được ghi nhận trong kho dữ liệu' + (' với vai trò ' + ' và '.join(known_roles) if known_roles else '') + '.'
        selected = [facts_for(result)[0]]
        for relation, phrase, outgoing in [('PLAYS_FOR', ' từng thi đấu cho ', True),
                                            ('MANAGES', ' từng dẫn dắt ', True),
                                            ('PLAYS_FOR', ' có những cầu thủ được ghi nhận gồm ', False)]:
            found = [p for p in facts_for(result) if p['data'].get('relation') == relation
                     and p['data'].get('outgoing') is outgoing]
            if found:
                text += '\n\nTheo các quan hệ được lưu, ' + name + phrase + ', '.join(
                    f'**{p["data"]["name"]}**' for p in found[:5]) + '.'
                selected.extend(found[:5])
        if len(selected) == 1:
            text += ' Bạn muốn tìm hiểu về sự nghiệp hay các mối liên hệ của họ?'
        sources = []
        for p in selected:
            for s in p.get('sources', []):
                if s.get('url') and s['url'] not in [x['url'] for x in sources]:
                    sources.append({'id': len(sources)+1, **s})
        return text, sources
    if len(rows) == 1 and 'count' in rows[0] and not rows[0].get('name'):
        n = rows[0]['count']
        q = fold(result.get('resolved_question') or result.get('question') or '')
        noun = 'cầu thủ' if 'cau thu' in q else 'huấn luyện viên' if 'hlv' in q or 'huan luyen vien' in q else 'câu lạc bộ' if 'clb' in q or 'cau lac bo' in q else 'người'
        return f'Theo dữ liệu đang có, **{n} {noun}** đáp ứng điều kiện bạn hỏi. Con số này được tính từ các quan hệ lịch sử trong đồ thị.', []
    if result.get('tool') == 'path_between':
        return 'Hai người nối với nhau qua chuỗi đồng đội: **' + ' → '.join(r['name'] for r in rows) + '**. Các liên kết này được suy ra từ thời gian cùng CLB trên Wikidata.', []
    names = [str(r['name']) for r in rows if r.get('name')]
    question = fold(result.get('resolved_question') or result.get('question') or '')
    # A club mentioned in the question does not make the returned people clubs.
    lead = 'Mình tìm được những cái tên sau trong dữ liệu'
    answer = lead + ': ' + ', '.join(f'**{n}**' for n in names[:8]) + '.'
    if len(names) > 8:
        answer += ' Bạn có thể mở phần dữ liệu bên dưới để xem danh sách đầy đủ.'
    if result.get('total') and result['total'] > len(rows):
        answer += f' Đây là {len(rows)} trong tổng số {result["total"]} kết quả được ghi nhận.'
    facts = facts_for(result)
    urls = []
    for p in facts:
        for s in p['sources']:
            if s.get('url') and s['url'] not in [x['url'] for x in urls]:
                urls.append(s)
    return answer, [{'id': i+1, **s} for i, s in enumerate(urls[:6])]


def explain_evidence(result):
    """Expose available provenance; never turn a request for sources into new retrieval."""
    sources, lines, rules = [], [], []
    for fact in facts_for(result):
        for source in fact['sources']:
            url = source.get('url')
            if url and re.match(r'^https?://[^\s<>"()]+$',url) and url not in [s['url'] for s in sources]:
                sources.append({'id':len(sources)+1, **source})
                label = str(fact['data'].get('name') or 'Dữ kiện')
                lines.append(f'- {label}: [nguồn {len(sources)}]({url})')
            if source.get('rule') and source['rule'] not in rules:
                rules.append(source['rule'])
    if lines:
        answer = 'Đây là các nguồn đã gắn với dữ kiện trong câu trả lời trước:\n\n' + '\n'.join(lines[:10])
    elif result.get('tool'):
        answer = 'Câu trả lời trước được tính từ các quan hệ trong kho dữ liệu, không có một bài báo riêng làm nguồn cho toàn bộ phép tính. Bạn có thể mở “Xem dữ liệu và bằng chứng” để xem kết quả và truy vấn.'
    else:
        answer = 'Câu trả lời trước dựa trên các quan hệ trong đồ thị. Hiện chưa có liên kết bài báo riêng gắn với các kết quả này; đường truy vấn trong phần dữ liệu giúp bạn kiểm tra cách tìm ra chúng.'
    if rules: answer += '\n\n' + '\n'.join(rules)
    return {'answer':answer, 'sources':sources, 'followups':[], 'answer_mode':'grounded_evidence'}


PRESENT_CLAIM = re.compile(r'\bhiện (đang|tại|nay|giờ)\b|\bbây giờ\b|\bđang (thi đấu|chơi|dẫn dắt|huấn luyện|làm việc|khoác áo)\b', re.I)
PRESENT_NOTE = 'Đồ thị lưu quan hệ đã được báo chí ghi nhận theo thời gian, không phải trạng thái hiện tại.'


def _caveats(result, out):
    """Caveats go inside the answer itself (the chat view shows no separate notes): a "currently" question,
    and a year filter that works on article dates."""
    for note in (([PRESENT_NOTE] if result.get('present') else []) + ([result['year_note']] if result.get('year_note') else [])
                 + ([result['coach_note']] if result.get('coach_note') else [])):
        if note not in out['answer']:
            out['answer'] += f'\n\n_{note}_'
    return out


def compose(client, question, result, memory, recent):
    from .progress import report
    report('writing')
    return _caveats(result, _compose(client, question, result, memory, recent))


def _compose(client, question, result, memory, recent):
    if result.get('tool') == 'filter_by_count':
        answer, sources = fallback(result)
        return {'answer': answer, 'sources': sources, 'followups': [],
                'displayed_names': [r['name'] for r in result.get('rows', []) if r.get('name')],
                'answer_mode': 'grounded_aggregation'}
    if result.get('tool') in ('network_communities', 'network_core', 'community_nucleus',
                              'pagerank_teammates', 'top_clubs', 'count_players', 'filter_previous_set') and result.get('answer'):
        return {'answer': result['answer'], 'sources': [], 'followups': [],
                'displayed_names': [r['name'] for r in result.get('rows', []) if r.get('name')],
                'answer_mode': 'grounded_analytics'}
    if result.get('route') == 'confirm' and result.get('answer'):
        return {'answer': result['answer'], 'sources': result.get('sources') or [], 'followups': [],
                'displayed_names': [], 'answer_mode': result.get('answer_mode') or 'grounded_confirmation'}
    shared = _shared_teammates(result)
    if shared is not None:
        return shared
    relation = _relation_answer(result, memory)
    if relation is not None:
        return relation
    if result.get('tool')=='constrained_path':
        return {'answer':result['answer'],'sources':[],'followups':[], 'displayed_names':[r['name'] for r in result['rows']], 'answer_mode':'grounded_path'}
    if result.get('tool') == 'path_between':
        answer, sources = fallback(result)
        return {'answer':answer,'sources':sources,'followups':[],
                'displayed_names':[r['name'] for r in result.get('rows',[])], 'answer_mode':'grounded_path'}
    if result.get('tool') == 'compare_counts':
        from .comparison import answer
        return {'answer':answer(result),'sources':[],'followups':[],
                'displayed_names':[r['name'] for r in result['rows']], 'answer_mode':'grounded_comparison'}
    facts = facts_for(result)
    if not facts:
        answer, sources = fallback(result)
        return {'answer': answer, 'sources': sources, 'followups': [], 'displayed_names': [], 'answer_mode': 'grounded_fallback'}
    context = {'facts': facts, 'total': result.get('total'), 'shown': len(result.get('rows') or []),
               'plan': result.get('plan'), 'tool': result.get('tool'), 'args': result.get('args'), 'params': result.get('params'),
               'trace': result.get('trace'), 'notes': result.get('notes') or [], 'selection': result.get('selection')}
    if context['total'] is not None:
        # Explicit counts are also grounded facts, with a distinct reference.
        summary = {'total': context['total'], 'shown': context['shown']}
        if result.get('tool') == 'filter_by_count':
            from .aggregation import METRICS
            summary.update({'filter': result['args'], 'count_unit': METRICS[result['args']['metric']][3],
                            'scope': 'Số lượng được ghi nhận trong kho dữ liệu, có thể chưa đầy đủ sự nghiệp.'})
        facts.append({'row_id': 'R0', 'data': summary, 'sources': [], 'kind': 'aggregate'})
    preference = memory.get('style', 'normal')
    payload = {'question': question, 'standalone_question': result.get('resolved_question') or result.get('question'),
               'style': preference, 'present_tense_question': bool(result.get('present')),
               'recent_questions': [t['question'] for t in recent[-3:]],
               'CONTEXT': context}
    try:
        if client is None:
            raise ValueError('Model offline')
        messages = [{'role': 'system', 'content': SYSTEM},
                    {'role': 'user', 'content': json.dumps(payload, ensure_ascii=False)}]
        for attempt in range(2):
            response = client.complete(messages, schema=SCHEMA, temperature=0.2 if not attempt else 0, max_tokens=2200)
            try:
                if response.get('finish_reason') == 'length':
                    raise ValueError('Truncated answer')
                obj = json.loads(response['content'])
                if not isinstance(obj.get('answer'), str) or not obj['answer'].strip():
                    raise ValueError('Empty prose')
                if result.get('present') and PRESENT_CLAIM.search(obj['answer']):
                    raise ValueError('Không khẳng định trạng thái hiện tại; chỉ nêu quan hệ đã được ghi nhận')
                _citations(obj['answer'], facts)
                break
            except (ValueError, TypeError, KeyError) as error:
                if attempt:
                    raise
                messages += [{'role': 'assistant', 'content': response['content']},
                             {'role': 'user', 'content': 'Viết lại câu trả lời, chỉ dùng dữ kiện đã cho. Sửa lỗi: '+str(error)}]
        prose = obj['answer']
        # Preserve short-list completeness even if the writer leaves one returned name out of its prose.
        named = [p for p in facts if p['data'].get('name')]
        if len(named) <= 15 and preference != 'short' and result.get('route') != 'profile':
            missing = [p for p in named if fold(str(p['data']['name'])) not in fold(prose)
                       and f'[{p["row_id"]}]' not in prose and not re.search(r'\[[^]]*\b'+p['row_id']+r'\b[^]]*\]',prose)]
            if missing:
                prose += '\n\nTrong dữ liệu còn ghi nhận ' + ', '.join(f'**{p["data"]["name"]}** [{p["row_id"]}]' for p in missing) + '.'
        answer, sources = _citations(prose, facts)
        names = list(dict.fromkeys(str(p['data']['name']) for p in facts if p['data'].get('name')))
        positions = {n: fold(answer).find(fold(n)) for n in names}
        displayed = sorted((n for n in names if positions[n] >= 0), key=lambda n: positions[n])
        if result.get('tool') in ('path_between', 'pagerank_teammates', 'top_clubs', 'filter_by_count') and displayed != names:
            raise ValueError('The writer changed the order of ranked/path results')
        if result.get('tool') == 'filter_by_count':
            from .aggregation import introduction
            # Pagination and dataset scope are product guarantees, not optional model phrasing.
            answer = introduction(result['args'], result['total'], len(result.get('rows') or []),
                                  (result.get('selection') or {}).get('constraints')) + '\n\n' + answer
            answer += '\n\nSố lượng được ghi nhận trong kho dữ liệu có thể chưa bao phủ toàn bộ sự nghiệp.'
        followups = [s.strip()[:160] for s in obj.get('followups', []) if isinstance(s, str) and not re.search(r'https?://|[<>]', s)][:2]
        followups = [s for s in followups if not any(x in fold(s) for x in ('bao nhieu lan thi dau','bao nhieu ban thang','phong do hien tai'))]
        return {'answer': answer, 'sources': sources, 'followups': followups, 'displayed_names': displayed, 'answer_mode': 'grounded_narrative'}
    except (ValueError, TypeError, KeyError, OSError):
        answer, sources = fallback(result)
        names = [str(r['name']) for r in result.get('rows') or [] if r.get('name') and fold(str(r['name'])) in fold(answer)]
        return {'answer': answer, 'sources': sources, 'followups': [], 'displayed_names': names, 'answer_mode': 'grounded_fallback'}
