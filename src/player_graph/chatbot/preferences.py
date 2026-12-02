"""Personal preferences are dialogue acts, not football graph questions."""
import json
import re
import unicodedata

from neo4j.exceptions import Neo4jError

from .query import fold


SCHEMA = {'type':'object', 'properties':{
    'intent':{'type':'string','enum':['set_favourite_club','get_favourite_club','clear_favourite_club','other']},
    'mention':{'type':'string'}}, 'required':['intent','mention'], 'additionalProperties':False}
SYSTEM = '''Classify a Vietnamese utterance about the user's own favourite football club.
Understand paraphrases, informal spelling and typing mistakes. This is personal memory, not football retrieval.
set_favourite_club: the user states their own preference. mention MUST be an exact substring of this utterance.
get_favourite_club: the user asks you to recall their preferred club, including a short phrase like "đội tôi thích".
clear_favourite_club: the user explicitly asks you to forget their favourite club.
other: football facts, someone else's preferences, general interests, instructions to change response style,
or a factual question that merely contains the word "thích".
A question asking which club they like MUST NOT set a preference. Never infer preferences from football questions.
If known_mentioned_clubs is supplied, mention MUST be the appropriate canonical club from that list.
Vietnamese pronouns such as "mình" and "tôi" are not club names.
Return JSON {"intent":"...", "mention":"..."}; mention is empty unless setting a preference.'''

SELF = r'\b(?:toi|minh|to|em)\b'
PREFERENCE = r'\b(?:thich|yeu thich|ham mo|co vu|fan|me)\b'
QUESTION = r'\b(?:nao\w*|gi|gif|j|khong|ko)\b'
FOOTBALL_FACT = r'cau thu|huan luyen|\bhlv\b|tung choi|thi dau|choi cho|dan dat|bao nhieu|thanh tich|vo dich|ban thang'
OTHER_INTEREST = r'tra loi|cach noi|cach tra|xem bong da|da bong|lap trinh|an uong|nghe nhac|doc sach|xem phim|du lich|choi game'
DEICTIC = r'(?:doi(?: bong)?|clb)?\s*(?:do|nay|ay)'


def parse(text):
    """Fast grammar for common first-person preferences; unfamiliar forms use semantic classification."""
    original = unicodedata.normalize('NFC', text.strip())
    q = fold(original)
    if not re.search(SELF,q) or not re.search(PREFERENCE,q):
        return None
    if re.search(r'\b(?:quen|xoa|dung nho|khong luu)\b',q) and not re.search(r'dung quen|khong quen',q):
        return 'clear_favourite_club',''
    reminder = re.match(r'^(?:dung quen|hay nho|nho rang|ghi nho rang)\s+', q)
    if reminder:
        return parse(original[reminder.end():])
    # Avoid treating style preferences or general hobbies as favourite football clubs.
    if re.search(OTHER_INTEREST,q):
        return None
    if re.search(FOOTBALL_FACT,q):
        return None
    if re.search(QUESTION,q) and (re.search(r'\b(?:doi|clb|cau lac bo)\b',q)
                                 or re.search(r'\b(?:toi|minh|to|em)\s+(?:rat\s+)?(?:thich|ham mo|co vu)',q)):
        return 'get_favourite_club',''
    if re.fullmatch(r'(?:doi(?: bong)?|clb|cau lac bo)\s+(?:(?:yeu thich|ham mo)\s+)?(?:cua\s+)?(?:toi|minh|to|em)(?:\s+(?:yeu )?thich)?[.!?]*',q):
        return 'get_favourite_club',''
    if re.search(r'\b(?:khong|ko|chang|chua)\b',q):
        return None
    first = re.fullmatch(
        r'(?:toi|minh|to|em)\s+(?:(?:rat|cuc|cuc ky|sieu|van|chi)\s+)*(?:la\s+)?'
        r'(?:mot\s+)?(?:fan(?:\s+cua)?|ham mo|co vu|yeu thich|thich|me)\s+'
        r'(?:(?:doi(?: bong)?|clb|cau lac bo)\s+)?(?P<target>[^,;!?\n]+?)(?:\s+(?:nhe|nha|day|do|a))?[.!]*',q)
    inverted = re.fullmatch(
        r'(?:doi(?: bong)?|clb|cau lac bo)\s+(?:yeu thich|ham mo)\s+(?:cua\s+)?(?:toi|minh|to|em)\s+la\s+(?P<target>[^,;!?\n]+)[.!]*',q)
    match = first or inverted
    if match:
        target = original[match.start('target'):match.end('target')].strip(' .')
        if fold(target) not in ('bong da','doi bong','clb','cau lac bo'):
            return 'set_favourite_club',target
    return None


def classify(text, client, candidate_provider=None):
    fast = parse(text)
    if fast:
        return fast
    q = fold(text)
    if client is None or not re.search(SELF,q) or not re.search(PREFERENCE,q):
        return None
    # The writer never receives authority to store an invented or inferred club.
    if re.search(OTHER_INTEREST,q) or re.search(FOOTBALL_FACT,q):
        return None
    try:
        candidates = candidate_provider(text) if candidate_provider else []
        schema = SCHEMA
        if candidates:
            schema = {**SCHEMA, 'properties':{**SCHEMA['properties'], 'mention':{'type':'string','enum':['',*candidates]}}}
        response = client.complete([{'role':'system','content':SYSTEM},
                                    {'role':'user','content':json.dumps({'utterance':text,'known_mentioned_clubs':candidates},ensure_ascii=False)}],
                                   schema=schema,temperature=0,max_tokens=180)
        obj = json.loads(response['content'])
        intent, mention = obj['intent'],obj['mention']
        if intent not in SCHEMA['properties']['intent']['enum'] or not isinstance(mention,str):
            return None
        if intent == 'set_favourite_club':
            if (not mention.strip() or (mention not in candidates and fold(mention) not in fold(text))
                    or re.search(QUESTION,q) or '?' in text):
                return None
            if fold(mention).strip() in {'toi','minh','em','ban','doi','doi bong','clb','cau lac bo','fan','thich','day','do'}:
                return None
            if re.search(r'\b(?:khong|ko|chang|chua)\b',q): return None
        return None if intent == 'other' else (intent,mention.strip())
    except (ValueError,TypeError,KeyError,OSError):
        return None


def _reply(answer):
    return {'ok':True,'route':'chat','answer_mode':'conversation','answer':answer,
            'params':{},'notes':[],'followups':[]}


def replace_club_reference(question, memory):
    favourite = memory.get('favourite_club')
    if not favourite: return question
    pattern = (r'(?:doi(?: bong)?|clb|cau lac bo)\s+'
               r'(?:(?:yeu thich|ham mo)\s+cua\s+(?:toi|minh|to|em)'
               r'|(?:toi|minh|to|em)\s+(?:yeu thich|thich|ham mo))')
    original = unicodedata.normalize('NFC',question)
    for match in reversed(list(re.finditer(pattern,fold(original)))):
        original = original[:match.start()] + favourite + original[match.end():]
    return original


def handle(question, conv, memory, *, graph, client, linker, param_types):
    pending = memory.get('pending_favourite_clubs') or []
    selected = next((n for n in pending if fold(n)==fold(question).strip(' .!?')),None)
    choice = re.fullmatch(r'(?:so |doi thu |thu )?(\d+)', fold(question).strip(' .!?'))
    if choice and 0 < int(choice.group(1)) <= len(pending):
        selected = pending[int(choice.group(1))-1]
    cached_graph = []
    def resolve(value, named_only=False):
        try:
            if not cached_graph: cached_graph.append(graph() if callable(graph) else graph)
            if cached_graph[0] is None: return [] if named_only else [value]
            linked = linker(cached_graph[0],value)
            types = param_types(cached_graph[0],linked) if linked else {}
            clubs = list(dict.fromkeys(n for k,n in linked.items() if types.get(k)=='Club'))
            # A named player is not a favourite club.
            return clubs if linked else [] if named_only else [value]
        except ValueError:
            return []
        except (OSError,Neo4jError):
            return [] if named_only else [value]
    intent = ('set_favourite_club',selected) if selected else classify(question,client,
                                candidate_provider=lambda text:resolve(text,named_only=True))
    if intent is None:
        q = fold(question)
        if (re.search(SELF,q) and re.search(PREFERENCE,q) and not re.search(FOOTBALL_FACT,q)
                and not re.search(OTHER_INTEREST,q)):
            return _reply('Bạn muốn mình ghi nhớ CLB yêu thích, hay nhắc lại đội bạn đã nói? Mình muốn hiểu đúng ý bạn.')
        return None
    kind, mention = intent
    def remember(value):
        if re.fullmatch(DEICTIC, fold(value)):
            focus = [item['name'] for item in memory.get('focus',[]) if item['kind']=='Club']
            if len(focus) != 1:
                return _reply('Bạn đang nói đến CLB nào? Bạn viết tên đội để mình ghi nhớ đúng nhé.')
            value = focus[0]
        if len(value)>150:
            return _reply('Bạn muốn mình ghi nhớ đội nào? Bạn có thể viết riêng tên câu lạc bộ nhé.')
        clubs = resolve(value)
        if len(clubs) != 1:
            if clubs:
                memory['pending_favourite_clubs'] = clubs
                return _reply('Bạn muốn mình ghi nhớ CLB nào là đội yêu thích: ' + ' hay '.join(clubs) + '?')
            return _reply('Mình muốn ghi nhớ đúng đội bạn thích. Bạn có thể nói rõ tên câu lạc bộ không?')
        memory['favourite_club'] = clubs[0]
        # Older declarations must not overwrite a newer semantic/contextual preference.
        memory['favourite_club_reset_after'] = conv['turns'][-1]['id'] if conv['turns'] else 0
        memory.pop('pending_favourite_clubs',None)
        return _reply(f'Mình nhớ rồi, bạn thích **{clubs[0]}**. Bạn có thể gọi là “đội tôi thích” khi hỏi tiếp nhé.')
    if kind == 'set_favourite_club':
        return remember(mention)
    if kind == 'clear_favourite_club':
        memory.pop('favourite_club',None)
        memory.pop('pending_favourite_clubs',None)
        memory['favourite_club_reset_after'] = conv['turns'][-1]['id'] if conv['turns'] else 0
        return _reply('Mình đã xóa thông tin về CLB yêu thích của bạn trong cuộc trò chuyện này.')
    if kind == 'get_favourite_club':
        # Recover explicit user statements missed by older versions, never infer from the assistant's answer.
        reset = memory.get('favourite_club_reset_after',-1)
        for turn in reversed(conv['turns']):
            if turn['id'] <= reset: break
            declaration = parse(turn['question'])
            if declaration and declaration[0] == 'set_favourite_club':
                if re.fullmatch(DEICTIC, fold(declaration[1])):
                    break
                clubs = resolve(declaration[1])
                if len(clubs)==1: memory['favourite_club']=clubs[0]
                break
        favourite = memory.get('favourite_club')
        if favourite:
            clubs = resolve(favourite)
            if len(clubs)==1: favourite=memory['favourite_club']=clubs[0]
        return _reply(f'Bạn thích **{favourite}** — mình vẫn nhớ nhé.' if favourite
                      else 'Bạn chưa cho mình biết đội yêu thích trong cuộc trò chuyện này. Bạn hâm mộ CLB nào?')
    return None
