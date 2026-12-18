"""Deterministic checks on a hop plan, run before trusting the fast planner.

The fast planner (one greedy call) is right about 86% of the time. Its remaining mistakes are
systematic, so sampling more plans does not fix them; these checks find most of them without a
model call, and a flagged plan is re-planned once with thinking (see agent.generate_v3).

Each check returns a short message that is shown to the model as feedback and to the user as part
of the reasoning trace:
  V1  every entity the linker found must be used by the plan
  V2  soft role types: e.g. players_coached needs a coach as input, coaches_of_player a player
  V3  relation cue words in the question must be covered by a hop of that relation family
  V4  an empty result on a question that is not asking whether something exists
  V5  the answer type the question asks for ("CLB nào", "ai", "bao nhiêu") must match the plan
"""
import re
from .query import fold

# hop -> (role its input should have, role of its output); None = no expectation.
ROLE_IO = {
    'teammates': ('Player', 'Player'),
    'coaches_of_player': ('Player', 'Coach'),
    'players_coached': ('Coach', 'Player'),
    'clubs_managed': ('Coach', None),
    'managers_of_club': (None, 'Coach'),
    'managers_appointed': (None, 'Coach'),
    'managers_dismissed': (None, 'Coach'),
    'players_of_club': (None, 'Player'),
    'clubs_played_for': ('Player', None),
    'clients_of_agent': ('Agent', 'Player'),
    'agents_of': ('Player', 'Agent'),
}

# Relation family of each hop, and the Vietnamese cue words that announce that family.
FAMILY = {
    'teammates': 'TEAM',
    'coaches_of_player': 'COACHED', 'players_coached': 'COACHED',
    'clubs_managed': 'MANAGES', 'managers_of_club': 'MANAGES',
    'players_of_club': 'PLAYS', 'clubs_played_for': 'PLAYS',
    'criticized_targets': 'CRIT', 'critics_of': 'CRIT', 'clubs_criticized': 'CRIT', 'critics_of_club': 'CRIT',
    'clients_of_agent': 'AGENT', 'agents_of': 'AGENT',
    'loan_destinations': 'LOAN', 'players_loaned_in': 'LOAN',
    'transfer_destinations': 'TRANSFER', 'players_transferred_in': 'TRANSFER',
    'clubs_appointed_by': 'APPOINT', 'managers_appointed': 'APPOINT',
    'clubs_dismissed_by': 'DISMISS', 'managers_dismissed': 'DISMISS',
    'contract_extended_with': 'EXTEND', 'players_extended_by': 'EXTEND',
    'clubs_negotiating_for': 'NEGOTIATE', 'negotiation_targets': 'NEGOTIATE',
    'conflicts_with': 'CONFLICT',
    'transfer_flow_to': 'FLOW', 'transfer_flow_from': 'FLOW',
}
CUES = {
    'TEAM': r'đồng đội|chơi cùng|sát cánh',
    'COACHED': r'học trò|dưới quyền|huấn luyện',
    'MANAGES': r'dẫn dắt',
    'PLAYS': r'chơi cho|khoác áo|thi đấu cho|cầu thủ của',
    'CRIT': r'chỉ trích|chê bai',
    'AGENT': r'người đại diện|đại diện cho|\bagent\b',
    'LOAN': r'cho mượn|theo dạng mượn',
    'TRANSFER': r'chuyển nhượng|chuyển đến|chuyển sang',
    'APPOINT': r'bổ nhiệm',
    'DISMISS': r'sa thải|sa\-thải',
    'EXTEND': r'gia hạn',
    'NEGOTIATE': r'đàm phán|thương thảo',
    'CONFLICT': r'mâu thuẫn|xung đột|bất hòa',
}
EXISTENCE = r'\bcó\b.*\bkhông\b|bao nhiêu|số lượng|đếm'


def effective_roles(graph, names):
    """Role labels plus the roles the edges prove: labels alone are incomplete (Kolo Touré is labelled
    Player only, yet has players coached; Roberto Mancini is labelled Coach only, yet has teammates)."""
    if not names:
        return {}
    rows = graph.run('''MATCH (n:FootballEntity) WHERE n.canonical_name IN $names
        RETURN n.canonical_name AS name, [l IN labels(n) WHERE l IN ['Player','Coach','Agent']] AS labels,
               EXISTS { (n)-[:PLAYS_FOR]->() } OR EXISTS { (n)-[:TEAMMATE_OF]-() } OR EXISTS { (n)-[:PLAYED_UNDER]->() } AS player,
               EXISTS { (n)-[:MANAGES]->() } OR EXISTS { (n)<-[:PLAYED_UNDER]-() } AS coach,
               EXISTS { (n)-[:REPRESENTS]->() } AS agent''', {'names': list(names)})
    return {r['name']: sorted(set(r['labels']) | {role for role, flag in
                                                 (('Player', r['player']), ('Coach', r['coach']), ('Agent', r['agent'])) if flag})
            for r in rows}


def expected_answer(question):
    """'count', 'Club', 'Person' or None, read from the question word."""
    q = fold(question)
    if re.search(r'bao nhieu|so luong|\bdem\b', q):
        return 'count'
    club = re.search(r'(clb|cau lac bo|doi bong|doi) nao', q)
    person = re.search(r'\bai\b|(hlv|cau thu|nguoi|hoc tro|than chu|nguoi dai dien) nao', q)
    if club and not person:
        return 'Club'
    if person and not club:
        return 'Person'
    return None


def requested_role(question):
    q = fold(question)
    if re.match(r'\s*(?:nhung )?cau thu nao\b|\s*trong so (?:cac|nhung) cau thu\b', q):
        return 'Player'
    if re.match(r'\s*(?:nhung )?(?:hlv|huan luyen vien) nao\b|\s*trong so (?:cac|nhung) (?:hlv|huan luyen vien)\b', q):
        return 'Coach'
    return None


def check_plan(plan, question, params, types, roles, hops, rows=None):
    """List of problems found in a type-valid plan (empty list = nothing suspicious)."""
    problems, q = [], fold(question)
    unused = sorted(set(params) - {c['from'] for c in plan['chains']})
    if unused:
        problems.append('V1: the question also names ' + ', '.join(f'{k}={params[k]!r}' for k in unused)
                        + ' but the plan never uses it (an intersection with a second chain may be needed)')
    for chain in plan['chains']:
        name = params[chain['from']]
        current = set(roles.get(name) or []) if types[chain['from']] == 'Person' else None
        who = name
        for hop in chain['hops']:
            need, give = ROLE_IO.get(hop, (None, None))
            if need and current and need not in current:
                problems.append(f'V2: hop {hop} expects a {need} as input, but {who} is '
                                + '/'.join(sorted(current)) + ' (direction may be reversed)')
            current, who = ({give}, f'the result of {hop}') if give else (None, f'the result of {hop}')
    families = {FAMILY.get(h) for c in plan['chains'] for h in c['hops']}
    for family, cue in CUES.items():
        found = re.search(fold(cue), q)
        if not found or family in families:
            continue
        # "huấn luyện" also describes managing a club; only "học trò"/"dưới quyền" insist on the player-coach link.
        if family == 'COACHED' and 'MANAGES' in families and not re.search(r'hoc tro|duoi quyen', q):
            continue
        if family == 'MANAGES' and 'COACHED' in families and all(t == 'Person' for t in types.values()):
            continue  # "HLV từng dẫn dắt Salah" also means a player-coach relation.
        # "Cầu thủ của Southampton chuyển sang CLB nào" is what a transfer-flow hop counts.
        if family in ('PLAYS', 'TRANSFER') and 'FLOW' in families:
            continue
        if family == 'TRANSFER' and 'LOAN' in families and re.search(r'cho muon|dang muon', q):
            continue
        cue_text = question.lower()[found.start():found.end()]
        problems.append(f'V3: the question says "{cue_text}" but no hop of that relation is in the plan')
    want = expected_answer(question)
    role = requested_role(question)
    for chain in plan['chains']:
        end_role = ROLE_IO.get(chain['hops'][-1], (None, None))[1]
        if role and end_role and role != end_role:
            problems.append(f'V6: the requested answers are {role} entities, but the branch from '
                            + chain['from'] + f' ends with {end_role} entities')
    end = hops[plan['chains'][0]['hops'][-1]][3]
    if want == 'count' and plan['output'] != 'count':
        problems.append('V5: the question asks how many, but the plan output is a list')
    elif want in ('Club', 'Person'):
        if plan['output'] != 'list':
            problems.append(f'V5: the question asks which {want} entities, but the plan output is a count')
        if end != want:
            problems.append(f'V5: the question asks for a {want}, but the plan returns {end} entities')
    if rows is not None:
        empty = not rows or (plan['output'] == 'count' and rows[0].get('count') == 0)
        if empty and not re.search(fold(EXISTENCE), q):
            problems.append('V4: the plan returns nothing; check relation directions and hops')
    return problems


# Who is criticised: "ai chỉ trích X", "X bị ai chỉ trích" make X the target; "X chỉ trích ai" makes X the critic.
# The fast planner reverses the passive form, so the first hop from a named person is corrected here,
# only between hops with the same input and output types.
TO_TARGET = {'criticized_targets': 'critics_of'}
TO_CRITIC = {v: k for k, v in TO_TARGET.items()}
WHO = r'(?:những\s+)?(?:ai|người nào|nhân vật nào|cầu thủ nào|hlv nào|huấn luyện viên nào|cựu cầu thủ nào)'


def _critic_role(name, q):
    """'target', 'critic' or None for the person `name` in the lower-cased question `q`."""
    for mention in dict.fromkeys((name.lower(), name.lower().split()[-1])):
        at = q.find(mention)
        if at < 0:
            continue
        before, after = q[:at], q[at + len(mention):]
        if re.search(r'chỉ trích\s+(?:cả\s+)?$', before):
            return 'target'
        if re.match(r'\s*(?:đã\s+)?(?:từng\s+)?(?:bị|được)\s+' + WHO + r'[^?.,;]{0,20}?chỉ trích', after):
            return 'target'
        if re.match(r'\s*(?:đã\s+)?(?:từng\s+)?chỉ trích', after):
            return 'critic'
        return None
    return None


def fix_directions(plan, question, params):
    """Correct explicit criticism/coaching directions without guessing from a person's label."""
    import copy
    import unicodedata
    q = unicodedata.normalize('NFC', question).lower()
    fixed, changed = copy.deepcopy(plan), False
    for chain in fixed.get('chains') or []:
        if not chain.get('hops') or chain.get('from') not in params:
            continue
        role = _critic_role(params[chain['from']], q)
        swap = TO_TARGET if role == 'target' else TO_CRITIC if role == 'critic' else {}
        if chain['hops'][0] in swap:
            chain['hops'][0] = swap[chain['hops'][0]]
            changed = True
        if chain['hops'][0] in ('coaches_of_player', 'players_coached'):
            direction = _coaching_direction(question, params[chain['from']])
            if direction and chain['hops'][0] != direction:
                chain['hops'][0] = direction
                changed = True
    return fixed, changed


def _coaching_direction(question, name):
    """Unambiguous active/passive forms; a coach can also have been a player."""
    q = fold(question)
    for mention in dict.fromkeys((fold(name), fold(name).split()[-1])):
        match = re.search(r'(?<!\w)' + re.escape(mention) + r'(?!\w)', q)
        if not match:
            continue
        before, after = q[:match.start()], q[match.end():]
        if re.search(r'(?:hoc tro|cau thu)\s+(?:cua|duoi quyen)\s*$', before):
            return 'players_coached'
        if re.search(r'(?:hlv|huan luyen vien)\s+(?:cua|cho)\s*$', before):
            return 'coaches_of_player'
        if re.match(r'\s*(?:da\s+)?(?:tung\s+)?duoc\s+.{0,40}huan luyen', after):
            return 'coaches_of_player'
        if re.match(r'\s*(?:da\s+)?(?:tung\s+)?huan luyen\b', after):
            return 'players_coached'
        if re.search(r'huan luyen\s*$', before):
            return 'coaches_of_player'
    return None
