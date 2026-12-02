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
Phân biệt cạnh từ báo và đường suy diễn Wikidata; đồng đội của A từng làm việc với HLV B không chứng minh B huấn luyện A.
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


def facts_for(result):
    packets = result.get('packets') or [
        {'row_id': f'R{i+1}', 'data': row, 'sources': [], 'provenance_kind': 'aggregate'}
        for i, row in enumerate(result.get('rows') or [])]
    return [{'row_id': p['row_id'], 'data': p['data'], 'kind': p.get('provenance_kind'),
             'sources': [{k: s[k] for k in ('source_id', 'quote', 'url', 'rule', 'witnesses') if k in s}
                         for s in p.get('sources', [])[:2]]} for p in packets[:30]]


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


def fallback(result):
    """Still answer in sentences if the model is offline or its prose fails validation."""
    rows = result.get('rows') or [p['data'] for p in result.get('packets') or []]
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
    if any(s in question for s in ('hlv', 'huan luyen', 'dan dat')):
        lead = 'Những cái tên mình tìm được cho câu hỏi về huấn luyện viên là'
    elif any(s in question for s in ('clb', 'cau lac bo', 'doi bong')):
        lead = 'Các câu lạc bộ được ghi nhận cho câu hỏi này gồm'
    else:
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


PRESENT_CLAIM = re.compile(r'\bhiện (đang|tại|nay|giờ)\b|\bbây giờ\b|\bđang (thi đấu|chơi|dẫn dắt|huấn luyện|làm việc|khoác áo)\b', re.I)
PRESENT_NOTE = 'Đồ thị lưu quan hệ đã được báo chí ghi nhận theo thời gian, không phải trạng thái hiện tại.'


def _caveats(result, out):
    """Caveats go inside the answer itself (the chat view shows no separate notes): a "currently" question,
    and a year filter that works on article dates."""
    for note in ([PRESENT_NOTE] if result.get('present') else []) + ([result['year_note']] if result.get('year_note') else []):
        if note not in out['answer']:
            out['answer'] += f'\n\n_{note}_'
    return out


def compose(client, question, result, memory, recent):
    from .progress import report
    report('writing')
    return _caveats(result, _compose(client, question, result, memory, recent))


def _compose(client, question, result, memory, recent):
    facts = facts_for(result)
    if not facts:
        answer, sources = fallback(result)
        return {'answer': answer, 'sources': sources, 'followups': [], 'displayed_names': [], 'answer_mode': 'grounded_fallback'}
    context = {'facts': facts, 'total': result.get('total'), 'shown': len(result.get('rows') or []),
               'plan': result.get('plan'), 'tool': result.get('tool'), 'params': result.get('params'),
               'trace': result.get('trace'), 'notes': result.get('notes') or []}
    if context['total'] is not None:
        # Explicit counts are also grounded facts, with a distinct reference.
        facts.append({'row_id': 'R0', 'data': {'total': context['total'], 'shown': context['shown']}, 'sources': [], 'kind': 'aggregate'})
    preference = memory.get('style', 'normal')
    payload = {'question': question, 'standalone_question': result.get('resolved_question') or result.get('question'),
               'style': preference, 'present_tense_question': bool(result.get('present')),
               'recent_conversation': [{'question': t['question'], 'answer': t['result'].get('answer', '')[:450]} for t in recent[-3:]],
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
        if result.get('tool') in ('path_between', 'pagerank_teammates', 'top_clubs') and displayed != names:
            raise ValueError('The writer changed the order of ranked/path results')
        followups = [s.strip()[:160] for s in obj.get('followups', []) if isinstance(s, str) and not re.search(r'https?://|[<>]', s)][:2]
        followups = [s for s in followups if not any(x in fold(s) for x in ('bao nhieu lan thi dau','bao nhieu ban thang','phong do hien tai'))]
        return {'answer': answer, 'sources': sources, 'followups': followups, 'displayed_names': displayed, 'answer_mode': 'grounded_narrative'}
    except (ValueError, TypeError, KeyError, OSError):
        answer, sources = fallback(result)
        names = [str(r['name']) for r in result.get('rows') or [] if r.get('name') and fold(str(r['name'])) in fold(answer)]
        return {'answer': answer, 'sources': sources, 'followups': [], 'displayed_names': names, 'answer_mode': 'grounded_fallback'}
