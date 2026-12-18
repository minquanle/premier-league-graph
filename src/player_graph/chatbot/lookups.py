"""Compile fully recognized football questions using the same hop catalogue as the planner."""
import re

from . import agent
from .query import fold


CLUB = r'(?:clb|doi bong|cau lac bo|doi)'
COACH = r'(?:hlv|huan luyen vien)'
WHO = r'(?:nhung )?(?:ai|nguoi nao)'
PLAYER_WHO = rf'(?:{WHO}|(?:nhung )?cau thu nao)'
COACH_WHO = rf'(?:{WHO}|(?:nhung )?{COACH} nao)'
WHICH = r'(?:(?:nhung |cac )?' + CLUB + r' nao|bao nhieu ' + CLUB + r')'
WHEN = r'(?:da )?(?:tung )?'
PLAY = r'(?:choi cho|thi dau cho|khoac ao)'
PATTERNS = {
    'clubs_played_for': [rf'@ {WHEN}{PLAY} {WHICH}'],
    'clubs_managed': [rf'@ {WHEN}dan dat {WHICH}'],
    'coaches_of_player': [rf'{COACH_WHO} {WHEN}huan luyen @', rf'{COACH} cua @ la ai'],
    'players_coached': [rf'@ {WHEN}huan luyen (?:{PLAYER_WHO}|bao nhieu cau thu)', rf'hoc tro cua @ (?:gom nhung ai|la ai)'],
    'players_of_club': [rf'{PLAYER_WHO} {WHEN}{PLAY} @', r'@ co bao nhieu cau thu'],
    'managers_of_club': [rf'{COACH_WHO} {WHEN}dan dat @', rf'@ {WHEN}co bao nhieu {COACH}'],
    'teammates': [r'@ co bao nhieu dong doi', r'dong doi cua @ (?:la ai|gom nhung ai)', rf'{PLAYER_WHO} {WHEN}la dong doi cua @'],
}
SHARED = (r'@ va @ co (?:nhung dong doi chung nao|bao nhieu dong doi chung)', rf'{WHO} {WHEN}la dong doi cua ca @ va @')


def match(question, params, mentions):
    """Consume the whole utterance. Unmatched qualifiers must go to the general planner."""
    if not params or not mentions:
        return None
    names = {name: key for key, name in params.items()}
    q = ' '.join(fold(question).split()).strip(' .!?')
    types = {}
    for typed, name, kind in sorted(mentions, key=lambda m: -len(m[0])):
        if name not in names:
            return None
        q = re.sub(r'(?<!\w)' + re.escape(fold(typed)) + r'(?!\w)', '@', q)
        types[names[name]] = kind
    if types.keys() != params.keys() or q.count('@') != len(params):
        return None
    if len(params) == 2 and set(types.values()) == {'Person'} and any(re.fullmatch(p, q) for p in SHARED):
        hop = 'teammates'
    elif len(params) == 1:
        hop = next((h for h, patterns in PATTERNS.items() if agent.HOPS[h][2] in types.values()
                    and any(re.fullmatch(p, q) for p in patterns)), None)
        if hop is None:
            return None
    else:
        return None
    plan = {'chains': [{'from': key, 'hops': [hop]} for key in params],
            'output': 'count' if 'bao nhieu' in q else 'list'}
    return plan, types
