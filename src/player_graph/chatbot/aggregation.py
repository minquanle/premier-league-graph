"""Bounded whole-graph count filters over a fixed set of football relations."""
import re

from .query import fold


METRICS = {
    'clubs_played_for': ('Player', '(entity)-[:PLAYS_FOR]->(related:Club)', 'cầu thủ', 'CLB từng thi đấu'),
    'clubs_managed': ('Coach', '(entity)-[:MANAGES]->(related:Club)', 'HLV', 'CLB từng dẫn dắt'),
    'players_at_club': ('Club', '(entity)<-[:PLAYS_FOR]-(related:Person)', 'CLB', 'cầu thủ từng thi đấu'),
    'coaches_at_club': ('Club', '(entity)<-[:MANAGES]-(related:Person)', 'CLB', 'HLV từng dẫn dắt'),
    'coaches_of_player': ('Player', '(entity)-[:PLAYED_UNDER]->(related:Person)', 'cầu thủ', 'HLV từng huấn luyện'),
    'players_coached': ('Coach', '(entity)<-[:PLAYED_UNDER]-(related:Person)', 'HLV', 'cầu thủ từng huấn luyện'),
    'teammates': ('Player', '(entity)-[:TEAMMATE_OF]-(related:Person)', 'cầu thủ', 'đồng đội'),
}
FIELDS = {'metric', 'min_count', 'max_count', 'limit', 'count_only'}
CONSTRAINTS = {
    'clubs_played_for': ('Person', 'Club', '-[:PLAYS_FOR]->', 'từng thi đấu cho'),
    'clubs_managed': ('Person', 'Club', '-[:MANAGES]->', 'từng dẫn dắt'),
    'coaches_of_player': ('Person', 'Person', '-[:PLAYED_UNDER]->', 'từng được huấn luyện bởi'),
    'players_coached': ('Person', 'Person', '<-[:PLAYED_UNDER]-', 'từng huấn luyện'),
    'teammates': ('Person', 'Person', '-[:TEAMMATE_OF]-', 'từng là đồng đội của'),
    'players_of_club': ('Club', 'Person', '<-[:PLAYS_FOR]-', 'từng có cầu thủ'),
}


def constraint_query(constraints, entity_kind):
    clauses, params = [], {}
    if not isinstance(constraints, list) or len(constraints) > 8:
        raise ValueError('Invalid set constraints')
    for i, c in enumerate(constraints):
        if (not isinstance(c, dict) or set(c) not in ({'hop', 'target'}, {'hop', 'target', 'exclude'})
                or ('exclude' in c and type(c['exclude']) is not bool)
                or not isinstance(c['hop'], str) or c['hop'] not in CONSTRAINTS):
            raise ValueError('Invalid set constraint')
        source, target, edge, _ = CONSTRAINTS[c['hop']]
        if source != entity_kind or not isinstance(c['target'], str) or not 1 <= len(c['target']) <= 200:
            raise ValueError('Constraint type mismatch')
        key = f'set_target_{i}'
        clauses.append(('NOT ' if c.get('exclude') else '') + f'EXISTS {{ (entity){edge}(:{target} {{canonical_name: ${key}}}) }}')
        params[key] = c['target']
    return clauses, params


def describe_constraints(constraints):
    return ' và '.join(('chưa được ghi nhận ' if c.get('exclude') else '') + CONSTRAINTS[c['hop']][3] + ' **' + c['target'] + '**' for c in constraints)


def validate(args):
    if (not isinstance(args, dict) or set(args) != FIELDS
            or not isinstance(args['metric'], str) or args['metric'] not in METRICS):
        raise ValueError('Unsupported count filter')
    if type(args['min_count']) is not int or not 0 <= args['min_count'] <= 100000:
        raise ValueError('Invalid minimum count')
    if args['max_count'] is not None and (type(args['max_count']) is not int
            or not args['min_count'] <= args['max_count'] <= 100000):
        raise ValueError('Invalid maximum count')
    if type(args['limit']) is not int or not 1 <= args['limit'] <= 100:
        raise ValueError('Invalid display limit')
    if type(args['count_only']) is not bool:
        raise ValueError('Invalid count output')
    return args


# A count filter answers only questions that ask for a number or a ranking, about a relation it counts.
COUNT_CUE = re.compile(r'\d|\b(?:mot|hai|ba|bon|nam|sau|bay|tam|chin|muoi)\s+(?:clb|doi|cau lac bo|cau thu|hlv|nguoi)\b'
                       r'|\bnhieu\b|\bit\b.{0,25}\bnhat\b|bao nhieu|\btop\b|xep hang|hang dau|toi da|toi thieu|tro len|tro xuong|\bmoc\b')
# Relations the count metrics do not cover: "bị sa thải nhiều lần nhất" is not "dẫn dắt nhiều CLB nhất".
OTHER_RELATIONS = re.compile(r'sa thai|chi trich|chuyen nhuong|chuyen den|chuyen sang|cho muon|dai dien|'
                             r'bo nhiem|dam phan|xung dot|mau thuan|ky hop dong|ban cho|mua ')


def fits(question):
    """True when the question asks for a number or a ranking over a counted relation, so a model-chosen count
    filter is not standing in for a lookup of a name the linker did not find ("Johnny Bravoson từng chơi…")."""
    q = fold(question)
    return bool(COUNT_CUE.search(q) and not OTHER_RELATIONS.search(q))


def parse(question):
    """Recognize common unambiguous quantifiers; other paraphrases use the tool selector."""
    q = fold(question)
    clubs = r'(?:cau lac bo|clb|doi bong)'
    if re.search(clubs+r'\s+(?:nao\s+)?(?:co|tung co|ghi nhan)', q) and re.search(r'hlv|huan luyen vien', q):
        metric, unit = 'coaches_at_club', r'(?:hlv|huan luyen vien)'
    elif re.search(clubs+r'\s+(?:nao\s+)?(?:co|tung co|ghi nhan)', q) and 'cau thu' in q:
        metric, unit = 'players_at_club', r'cau thu'
    elif re.search(clubs, q) and re.search(r'choi|thi dau|khoac ao', q):
        metric, unit = 'clubs_played_for', clubs
    elif re.search(clubs, q) and re.search(r'dan dat|huan luyen', q):
        metric, unit = 'clubs_managed', clubs
    elif re.search(clubs, q) and 'cau thu' in q:
        metric, unit = 'players_at_club', r'cau thu'
    elif 'cau thu' in q and re.search(r'(?:duoc|tung duoc).{0,30}huan luyen|duoi quyen|nhieu\s+(?:hlv|huan luyen vien)', q):
        metric, unit = 'coaches_of_player', r'(?:hlv|huan luyen vien)'
    elif 'cau thu' in q and re.search(r'huan luyen|hlv', q):
        metric, unit = 'players_coached', r'cau thu'
    elif 'dong doi' in q:
        metric, unit = 'teammates', r'dong doi'
    else:
        return None
    lo, hi = 1, None
    between = re.search(r'tu\s+(\d+)\s+(?:den|toi)\s+(\d+)\s*'+unit, q)
    after = re.search(r'(\d+)\s*'+unit+r'\s*(tro len|tro xuong)', q)
    before = re.search(r'(it nhat|toi thieu|hon|tren|toi da|khong qua|duoi|it hon|dung|chi)\s+(\d+)\s*'+unit, q)
    if between:
        lo, hi = map(int, between.groups())
    elif before:
        cue, n = before.group(1), int(before.group(2))
        if cue in ('it nhat', 'toi thieu'): lo = n
        elif cue in ('hon', 'tren'): lo = n+1
        elif cue in ('toi da', 'khong qua'): lo, hi = 0, n
        elif cue in ('duoi', 'it hon'): lo, hi = 0, n-1
        else: lo = hi = n
    elif after:
        n = int(after.group(1))
        if after.group(2) == 'tro len': lo = n
        else: lo, hi = 0, n
    elif not re.search(r'nhieu\s+'+unit+r'\s+nhat', q):
        return None
    limit = re.search(r'(?:top|liet ke|ke ten|cho toi)\s+(\d+)\s*(?:cau thu|hlv|clb|nguoi)?', q)
    args = {'metric': metric, 'min_count': lo, 'max_count': hi,
            'limit': min(100, max(1, int(limit.group(1)))) if limit else 100 if re.search(r'tat ca|toan bo', q) else 20,
            'count_only': bool(re.search(r'bao nhieu\s+(?:cau thu|hlv|huan luyen vien|clb|cau lac bo|nguoi)', q))}
    try:
        return validate(args)
    except ValueError:
        return None


def execute(graph, args, constraints=None):
    validate(args)
    label, pattern, _, _ = METRICS[args['metric']]
    clauses, scope_params = constraint_query(constraints or [], 'Club' if label == 'Club' else 'Person')
    scope = (' WHERE ' + ' AND '.join(clauses)) if clauses else ''
    # Only the fixed label/pattern above enter Cypher. Bounds and limits remain parameters.
    query = f'''MATCH (entity:{label}){scope}
        OPTIONAL MATCH {pattern}
        WITH entity, collect(DISTINCT related.canonical_name) AS related_names
        WITH entity, related_names, size(related_names) AS count
        WHERE count >= $min_count AND ($max_count IS NULL OR count <= $max_count)
        WITH entity, related_names, count ORDER BY count DESC, entity.canonical_name
        WITH collect({{name: entity.canonical_name, count: count, related_names: related_names}}) AS matches
        RETURN size(matches) AS total, matches[..$limit] AS rows'''
    result = graph.run(query, {**{k: args[k] for k in ('min_count', 'max_count', 'limit')}, **scope_params})[0]
    rows = [{'count': result['total']}] if args['count_only'] else result['rows']
    return {'rows': rows, 'total': result['total'], 'query': query}


def introduction(args, total, shown=0, constraints=None):
    _, _, noun, _ = METRICS[args['metric']]
    verb, unit = {
        'clubs_played_for': ('từng thi đấu cho', 'CLB'), 'clubs_managed': ('từng dẫn dắt', 'CLB'),
        'players_at_club': ('có', 'cầu thủ từng thi đấu'), 'players_coached': ('từng huấn luyện', 'cầu thủ'),
        'coaches_at_club': ('có', 'HLV từng dẫn dắt'), 'coaches_of_player': ('từng được huấn luyện bởi', 'HLV'),
        'teammates': ('có', 'đồng đội'),
    }[args['metric']]
    lo, hi = args['min_count'], args['max_count']
    condition = f'đúng {lo}' if lo == hi else f'ít nhất {lo}' if hi is None else f'không quá {hi}' if lo == 0 else f'từ {lo} đến {hi}'
    lead = f'Trong dữ liệu hiện có, mình tìm được **{total} {noun}** {verb} **{condition} {unit}**.'
    if constraints:
        lead = lead[:-1] + ' và ' + describe_constraints(constraints) + '.'
    if not args['count_only'] and total > shown:
        lead += f' Mình đang hiển thị {shown} trong tổng số {total}, theo số lượng giảm dần.'
    return lead


def answer(args, rows, total, constraints=None):
    relation = METRICS[args['metric']][3]
    lead = introduction(args, total, len(rows), constraints)
    if not args['count_only'] and rows:
        lead += '\n\n' + '\n'.join(f'- **{r["name"]}**: {r["count"]} {relation}.' for r in rows)
    return lead + '\n\nĐây là số lượng được ghi nhận trong kho dữ liệu, có thể chưa bao phủ toàn bộ sự nghiệp.'
