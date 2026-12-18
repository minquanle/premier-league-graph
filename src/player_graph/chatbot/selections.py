"""Remember executable set definitions so follow-ups filter all matches, before pagination."""
from copy import deepcopy
import re

from . import agent, aggregation
from .linking import link
from .query import fold


SET_REFERENCE = r'\b(trong so (?:do|nay)|trong nhom (?:do|nay)|nhom (?:do|nay)|nhung (?:nguoi|cau thu|hlv) (?:do|nay)|so ho|danh sach (?:tren|vua roi)|ho)\b'


def capture(result, graph):
    if result.get('excluded_anchors'):
        return None  # Do not reconstruct a broader set that loses the exclusion.
    if not result.get('ok') or any(p.startswith('V5') for p in result.get('checks') or []):
        return None
    if result.get('selection'):
        return deepcopy(result['selection'])
    if result.get('tool') == 'filter_by_count':
        return {'kind':'count_filter', 'args':deepcopy(result['args']), 'constraints':[],
                'source_question':result.get('resolved_question') or result['question']}
    if (result.get('plan') or {}).get('output') in ('list', 'count') and result.get('params'):
        types = agent.param_types(graph, result['params'])
        kind = agent.check(result['plan'], types)
        replay = {**deepcopy(result['plan']), 'output': 'list'}
        return {'kind':'hop_plan', 'plan':replay, 'params':dict(result['params']),
                'types':types, 'entity_kind':kind, 'constraints':[],
                'limit':20, 'count_only':result['plan']['output'] == 'count', 'years':result.get('years'),
                'source_question':result.get('resolved_question') or result['question']}
    return None


def _clarify(question, message):
    return {'ok':True, 'route':'clarification', 'answer_mode':'conversation', 'answer':message,
            'question':question, 'params':{}, 'notes':[]}


def _previous(memory, recent, graph):
    last = memory.get('last_result') or {}
    # Old sessions may contain an answer that was displayed despite a type-check failure.
    if any(p.startswith('V5') for p in last.get('checks') or []):
        for turn in reversed(recent):
            candidate = turn['result']
            if (candidate.get('ok') and candidate.get('route') not in ('chat', 'clarification', 'unavailable')
                    and not any(p.startswith('V5') for p in candidate.get('checks') or [])):
                last = candidate
                break
    return capture(last, graph)


def followup(question, memory, recent, graph):
    q = fold(question)
    # Vietnamese "do Mino Raiola đại diện" introduces the agent. Folding
    # "do" and "đó" together must not turn it into a reference to a prior set.
    reference_text = re.sub(r'\b(những (?:người|cầu thủ|hlv)) do\b', r'\1 bởi', question, flags=re.I)
    reference_text = re.sub(
        r'\b(nhung (?:nguoi|cau thu|hlv)) do(?=\s+(?!(?:tung|da|se|co|khong|chua)\b)'
        r'(?:\w+\s+){1,3}dai dien\b)', r'\1 boi', reference_text, flags=re.I)
    # "Salah thuộc cộng đồng nào, ai là cốt lõi của nhóm đó?" names its own group: not a previous set.
    explicit_ref = bool(re.search(SET_REFERENCE, fold(reference_text))) and not re.search(r'cong dong|thuoc nhom|nhom nao', q)
    parallel = bool(re.match(r'^(?:vay |the )?con\b', q))
    if not explicit_ref and not parallel:
        return None
    selection = _previous(memory, recent, graph)
    if selection is None:
        return _clarify(question, 'Bạn muốn lọc trong nhóm nào vừa nhắc tới? Bạn có thể nói lại điều kiện của nhóm đó.') if explicit_ref else None
    if parallel and not explicit_ref and selection['kind'] != 'count_filter' and not selection.get('constraints'):
        # "Còn Tottenham thì sao?" after a plain question asks the same question about Tottenham (ellipsis,
        # resolved by the conversation layer); it repeats a filter only when the previous answer was filtered.
        return None
    try:
        params = link(graph, question)
    except ValueError as error:
        return _clarify(question, str(error))
    types = agent.param_types(graph, params) if params else {}
    # Multiple alternatives/contrasting predicates need an explicit scope, never silently AND them.
    if len(params)>1 and re.search(r'\b(?:hoac|hay|tru|khong|chua)\b', q):
        return _clarify(question, 'Bạn muốn lấy người từng chơi cho ít nhất một trong các đội, hay lọc từng điều kiện? Bạn có thể lọc một đội trước rồi thêm điều kiện ở câu tiếp theo.')
    kind = ('Club' if aggregation.METRICS[selection['args']['metric']][0] == 'Club' else 'Person') if selection['kind'] == 'count_filter' else selection['entity_kind']
    constraints = deepcopy(selection.get('constraints') or [])
    additions = []
    for key, target in params.items():
        target_kind = types[key]
        if kind == 'Person' and target_kind == 'Club':
            hop = 'clubs_managed' if re.search(r'dan dat|huan luyen', q) else 'clubs_played_for' if re.search(r'choi|thi dau|khoac ao', q) or parallel else None
        elif kind == 'Person' and target_kind == 'Person':
            hop = 'teammates' if re.search(r'dong doi|choi cung', q) else 'coaches_of_player' if re.search(r'duoc|duoi quyen|hoc tro', q) else 'players_coached' if 'huan luyen' in q else None
        elif kind == 'Club' and target_kind == 'Person':
            hop = 'players_of_club' if re.search(r'choi|thi dau|khoac ao', q) else None
        else:
            hop = None
        if hop is None:
            return _clarify(question, 'Mình vẫn giữ điều kiện của nhóm trước. Bạn muốn lọc nhóm này theo quan hệ thi đấu, dẫn dắt hay đồng đội?')
        constraint = {'hop':hop, 'target':target}
        if re.search(r'\b(?:khong|chua|chua tung|khong tung)\s+(?:tung\s+)?(?:choi|thi dau|khoac ao|dan dat|duoc|la dong doi)', q):
            constraint['exclude'] = True
        additions.append(constraint)
    count_only = bool(re.search(r'bao nhieu|dem|so luong', q))
    all_results = bool(re.search(r'tat ca|toan bo', q))
    list_results = bool(re.search(r'\bla ai\b|\b(?:liet ke|ke ten|cho xem danh sach)\b', q))
    if not additions and not count_only and not all_results and not list_results:
        return _clarify(question, 'Bạn muốn lọc thêm điều kiện gì trong nhóm vừa hỏi?') if explicit_ref else None
    if parallel and additions:
        # "Còn Chelsea?" repeats the last filter; "trong số đó ... Chelsea" adds an intersection.
        for c in additions:
            index = next((i for i in range(len(constraints)-1,-1,-1) if constraints[i]['hop'] == c['hop']), None)
            if index is not None:
                constraints.pop(index)
    for c in additions:
        if c not in constraints: constraints.append(c)
    selection['constraints'] = constraints
    if selection['kind'] == 'count_filter':
        args = selection['args']
        args['count_only'] = count_only
        if all_results: args['limit'] = 100
        computed = aggregation.execute(graph, args, constraints)
        answer = aggregation.answer(args, computed['rows'], computed['total'], constraints)
        tool = 'filter_by_count'
        resolved = selection['source_question'] + '; lọc thêm: ' + aggregation.describe_constraints(constraints).replace('**','')
    else:
        selection.update({'count_only':count_only, 'limit':100 if all_results else selection['limit']})
        years = selection.get('years')
        compiled, _ = agent.compile_plan(selection['plan'], selection['types'], years=years)
        base = re.sub(r'\bans\b', 'entity', compiled.rsplit(' RETURN ',1)[0])
        clauses, scope_params = aggregation.constraint_query(constraints, kind)
        where = (' AND ' if ' WHERE ' in base else ' WHERE ') + ' AND '.join(clauses) if clauses else ''
        query = base + where + ''' WITH DISTINCT entity ORDER BY entity.canonical_name
            WITH collect({name:entity.canonical_name}) AS matches
            RETURN size(matches) AS total, matches[..$set_limit] AS rows'''
        data = graph.run(query, {**selection['params'], **scope_params,
                                **(agent.year_params(years) if years else {}), 'set_limit':selection['limit']})[0]
        rows = [{'count':data['total']}] if count_only else data['rows']
        computed = {'rows':rows, 'total':data['total'], 'query':query}
        args, tool = {}, 'filter_previous_set'
        noun = 'CLB' if kind == 'Club' else 'người'
        answer = f'Trong nhóm vừa hỏi, có **{data["total"]} {noun}**'
        answer += (' đáp ứng điều kiện ' + aggregation.describe_constraints(constraints) if constraints else '') + '.'
        if not count_only and rows:
            if data['total'] > len(rows): answer += f' Mình đang hiển thị {len(rows)} kết quả.'
            answer += '\n\n' + ', '.join('**' + r['name'] + '**' for r in rows) + '.'
        if years: answer += '\n\nVẫn giữ điều kiện năm đăng báo của nhóm ban đầu; đây không phải năm sự việc diễn ra.'
        resolved = selection['source_question'] + '; lọc thêm: ' + aggregation.describe_constraints(constraints).replace('**','')
    return {**computed, 'ok':True, 'route':'analytics', 'tool':tool, 'args':args,
            'params':params, 'selection':selection, 'resolved_question':resolved,
            'answer':answer, 'edges':[], 'notes':['Giữ toàn bộ điều kiện của tập kết quả trước và lọc trước khi giới hạn hiển thị.']}
