import re
import time
import unicodedata
import weakref

from rapidfuzz import fuzz, process

from .query import fold


PROMINENCE = 3  # times more graph links than the runner-up
MAX_ENTITIES = 3
KEYS = {'person': ('person', 'other', 'third'), 'club': ('club', 'other', 'third')}

# Nicknames used in Vietnamese and English football writing. Keys with Vietnamese letters are matched
# with their accents ("bầy cáo", never "bay cao"); plain-ASCII keys are matched like any alias.
NICKNAMES = {
    'mu': 'Manchester United', 'man utd': 'Manchester United', 'man united': 'Manchester United', 'quỷ đỏ': 'Manchester United',
    'man city': 'Manchester City', 'man xanh': 'Manchester City', 'the citizens': 'Manchester City',
    'pháo thủ': 'Arsenal', 'the gunners': 'Arsenal',
    'the blues': 'Chelsea',
    'lữ đoàn đỏ': 'Liverpool', 'the reds': 'Liverpool', 'the kop': 'Liverpool',
    'spurs': 'Tottenham Hotspur', 'gà trống': 'Tottenham Hotspur',
    'bầy cáo': 'Leicester City', 'the foxes': 'Leicester City',
    'chích chòe': 'Newcastle United', 'the magpies': 'Newcastle United',
    'búa tạ': 'West Ham United', 'the hammers': 'West Ham United',
    'the toffees': 'Everton', 'wolves': 'Wolverhampton Wanderers', 'bầy sói': 'Wolverhampton Wanderers',
    'kền kền trắng': 'Real Madrid', 'los blancos': 'Real Madrid',
    'barca': 'FC Barcelona', 'barça': 'FC Barcelona', 'barcelona': 'FC Barcelona',
    'hùm xám': 'Bayern Munich', 'bayern': 'Bayern Munich',
    'bà đầm già': 'Juventus', 'juve': 'Juventus', 'psg': 'Paris Saint-Germain',
    'cr7': 'Cristiano Ronaldo', 'kdb': 'Kevin De Bruyne', 'degea': 'David de Gea',
    # First names and short forms that, in English football, mean one person.
    'pep': 'Pep Guardiola', 'mou': 'José Mourinho', 'sir alex': 'Alex Ferguson',
}
# Typo tolerance for name spans that match nothing exactly: accept one clear winner, ask otherwise.
FUZZY_ACCEPT, FUZZY_ASK = 90, 82
FUZZY_SOLE = 85  # the only name in reach, e.g. a swapped letter ("Chelsae") scores ~86


VIETNAMESE_MARKS = {'̣', '̉', '̛', '̆'}  # dot below, hook above, horn, breve

# Name spans must not depend on Shift/capitalisation. Bound them by question
# vocabulary rather than fuzzy-matching arbitrary windows of the whole sentence.
QUESTION_WORDS = set(('ai la gi nao cua co khong ko chua roi da duoc bi tung tai trong giua voi tu toi den ve va hay hoac '
    'nguoi cau thu clb doi bong hlv huan luyen dan dat hoc tro dai dien nhung cac mot hai ba bon nam sau bay tam chin muoi '
    'choi thi dau khoac ao cung chung sat canh bao nhieu so luong dem liet ke ten xin chao giup minh ban anh ong ay do nay '
    'con the sao vay cho duong di qua noi ket phai dung it nhat hon tren duoi toi thieu da bat buoc tranh thi hien gio '
    'moi truoc sau khi luc thoi diem chuyen nhuong muon gia han hop dong chi trich che bai lam viec thong tin gioi thieu '
    'biet them nho xac nhan that su dung lan nao nhom danh sach vua la cua khac tim top xep hang theo ngoai tru ma boi quyen '
    'who which what where when how many did does is are was were has have had ever played play managed coached '
    'and or with for of the at to from in a an both common teammates clubs coaches players please list count').split())


def _vietnamese(text):
    """Vietnamese words ("Hà Nội", "Những") carry marks that foreign player names do not."""
    return 'đ' in text.lower() or any(c in VIETNAMESE_MARKS for c in unicodedata.normalize('NFD', text))


def _fuzzy(original, accepted, index, corrections):
    """Candidates for name spans ("hary kane", "Arsenl") that no exact alias matched."""
    words = [m for m in re.finditer(r'[^\W\d_][\w\'’.-]*', original)
             if fold(m.group()) not in QUESTION_WORDS and not _vietnamese(m.group())]
    spans, i = [], 0
    while i < len(words):  # consecutive name words, at most three long
        j = i
        while j + 1 < len(words) and j + 1 - i < 3 and original[words[j].end():words[j + 1].start()] == ' ':
            j += 1
        spans.append((words[i].start(), words[j].end()))
        i = j + 1
    choices, keys, kinds = index['choices'], index['choice_keys'], index['kinds']
    found, unresolved = [], []
    for start, end in spans:
        if any(start < a[1] and a[0] < end for a in accepted):
            continue
        text = original[start:end]
        if len(fold(text)) < (6 if ' ' not in text else 5) or _vietnamese(text):
            continue
        hits = process.extract(fold(text), keys, scorer=fuzz.ratio, limit=6)
        names = list(dict.fromkeys(choices[key] for key, score, _ in hits if score >= FUZZY_ASK))
        if not names:
            unresolved.append((start, end, text))
            continue
        best = hits[0][1]
        runner = max((s for key, s, _ in hits if choices[key] != names[0]), default=0)
        if (best >= FUZZY_ACCEPT and runner < best - 5) or (len(names) == 1 and best >= FUZZY_SOLE):
            found.append((start, end, names[0], kinds[names[0]]))
            corrections.append((text, names[0]))
        else:
            raise ValueError('Tên chưa rõ: ' + text + ' (có thể là: ' + ', '.join(names[:4]) + ')')
    for start, end, text in unresolved:
        # In a pair/intersection, silently dropping an unknown second endpoint
        # changes the question. Check adjacency, not arbitrary prose words.
        for a in [*accepted, *found]:
            gap = original[a[1]:start] if a[1] <= start else original[end:a[0]] if end <= a[0] else None
            if gap is not None and re.fullmatch(r'\s*(?:va|voi|den|&)\s*', fold(gap)):
                raise ValueError(f'Mình chưa nhận diện được **{text}** trong kho dữ liệu. Bạn kiểm tra lại tên nhé; mình cần đủ các thực thể bạn hỏi.')
    return found


_INDEX = weakref.WeakKeyDictionary()
INDEX_TTL = 600  # seconds; the graph does not change while the app runs, a reload picks up a new import


def _index(graph):
    """Names, aliases and their patterns, built once per graph connection instead of on every question."""
    now = time.monotonic()
    try:
        hit = _INDEX.get(graph)
    except TypeError:  # an object that cannot be weakly referenced: no caching
        hit = None
    if hit and now - hit['at'] < INDEX_TTL:
        return hit
    rows = graph.run('MATCH (n:FootballEntity) RETURN n.canonical_name AS name,n.aliases AS aliases,labels(n) AS labels,COUNT { (n)--(:FootballEntity) } AS degree')
    kinds = {row['name']: 'Club' if 'Club' in row['labels'] else 'Person' for row in rows}
    aliases, surnames, choices = [], [], {}
    for row in rows:
        for alias in [row['name']] + (row.get('aliases') or []):
            if not isinstance(alias, str) or len(alias) < 2:
                continue
            folded = fold(alias)
            aliases.append((folded, re.compile(r'(?<!\w)' + re.escape(folded) + r'(?!\w)'), row['name'], kinds[row['name']]))
            if len(alias) >= 4:
                choices.setdefault(folded, row['name'])
        # A bare surname ("Ronaldo", "Neville"), matched with its capital letter and accents so that
        # Vietnamese words folding to the same letters ("cần" -> "can") never count.
        surname = row['name'].split()[-1] if 'Club' not in row['labels'] and ' ' in row['name'] else ''
        if len(surname) >= 4 and surname[0].isupper():
            surnames.append((surname, re.compile(r'(?<!\w)' + re.escape(surname) + r'(?!\w)'), row['name']))
    index = {'at': now, 'rows': rows, 'kinds': kinds, 'aliases': aliases, 'surnames': surnames,
             'degree': {row['name']: row.get('degree') or 0 for row in rows},
             'clubs': [(fold(r['name']).split()[0], r['name']) for r in rows if 'Club' in r['labels']],
             'choices': choices, 'choice_keys': list(choices)}
    try:
        _INDEX[graph] = index
    except TypeError:
        pass
    return index


def link(graph, question, corrections=None, mentions=None, pins=None):
    """Resolve canonical/alias/nickname mentions, with longest matches and explicit ambiguity.

    `pins` maps a folded mention to the person or club the user chose when asked "which one?".

    Does not guess a surname when multiple people share it. A misspelt name is accepted only when one
    name is clearly closest; it is then reported in `corrections` as (typed text, canonical name).
    """
    index = _index(graph)
    degree, kinds = index['degree'], index['kinds']
    original = re.sub(r'\s+', ' ', unicodedata.normalize('NFC', question))
    q = fold(original)  # NFD then dropping marks keeps one character per NFC character, so offsets match
    lowered = original.lower()
    candidates = []
    for nickname, name in NICKNAMES.items():
        if name not in kinds:
            continue
        accented = fold(nickname) != nickname
        text = lowered if accented and len(lowered) == len(original) else q
        for match in re.finditer(r'(?<!\w)' + re.escape(nickname if accented else fold(nickname)) + r'(?!\w)', text):
            candidates.append((match.start(), match.end(), name, kinds[name]))
    # A plain substring test first: the word-boundary regex only runs for the few names in the question.
    for folded, pattern, name, kind in index['aliases']:
        if folded in q:
            # A short alias is also a common word ("Ba" / "cú ăn ba"): only a capitalised mention counts.
            candidates.extend((m.start(), m.end(), name, kind) for m in pattern.finditer(q)
                              if len(folded) > 3 or original[m.start()].isupper())
    for surname, pattern, name in index['surnames']:
        if surname in original:
            candidates.extend((m.start(), m.end(), name, 'Person') for m in pattern.finditer(original))
    # A club name typed in part ("liver", "chel", "arse"): an unaccented word of four letters or more that
    # starts the first word of club names, resolved to the far better connected club (same rule as surnames).
    # Unaccented only, so Vietnamese words never count; full mentions found above always win.
    clubs = index['clubs']
    for match in re.finditer(r'(?<!\w)[A-Za-z]{4,}(?!\w)', original):
        word = match.group().lower()
        if any(c[0] <= match.start() < c[1] for c in candidates):
            continue
        hits = sorted({name for first, name in clubs if first.startswith(word)},
                      key=lambda n: -degree.get(n, 0))
        if hits and (len(hits) == 1 or degree.get(hits[0], 0) >= PROMINENCE * max(1, degree.get(hits[1], 0))):
            candidates.append((match.start(), match.end(), hits[0], 'Club'))
    accepted=[]
    for c in sorted(set(candidates),key=lambda c: (-(c[1]-c[0]),c[0],c[2])):
        # A shorter mention inside an already accepted longer one ("Kane" in "Harry Kane") is not ambiguous.
        if any(c[0]<a[1] and a[0]<c[1] for a in accepted):
            continue
        same=sorted({a for a in candidates if a[:2]==c[:2]}, key=lambda a: -degree.get(a[2], 0))
        # The user already picked who this mention means (answer to "Ronaldo nào?"): no second question.
        pinned = (pins or {}).get(q[c[0]:c[1]])
        if pinned and any(a[2] == pinned for a in same):
            c = next(a for a in same if a[2] == pinned)
            if not any(a[2] == c[2] for a in accepted):
                accepted.append(c)
            continue
        # A full canonical mention wins over another person's surname/alias (Valencia vs Antonio Valencia).
        exact = [a for a in same if fold(a[2]) == q[c[0]:c[1]]]
        # A one-word name ("Ronaldo") that is also part of a better-known person's name is ambiguous.
        rivals = [a for a in same if a not in exact and a[3] == 'Person']
        if (len(exact) == 1 and exact[0][3] == 'Person' and ' ' not in exact[0][2] and rivals
                and degree.get(rivals[0][2], 0) >= degree.get(exact[0][2], 0)):
            raise ValueError('Tên chưa rõ: ' + original[c[0]:c[1]] + ' (có thể là: '
                             + ', '.join(a[2] for a in [*rivals[:3], exact[0]]) + ')')
        if len(exact) == 1:
            same = exact
            c = exact[0]
        # Do not turn an explicitly named, absent person into a different person sharing their surname.
        before = original[:c[0]].rstrip()
        previous_word = re.search(r'([^\W\d_]+)$', before, re.UNICODE)
        if (c[3] == 'Person' and fold(c[2]) != q[c[0]:c[1]] and previous_word
                and previous_word.group()[0].isupper()  # "So sánh Ferguson": a lowercase word is not a first name
                and not _vietnamese(previous_word.group())
                and fold(previous_word.group()) not in QUESTION_WORDS
                and fold(previous_word.group()) not in {'hlv','ong','anh','cua','va','voi','ve','hoi','nhu','la','con','the','ai','tu','den','giua'}
                and ' ' not in q[c[0]:c[1]]):
            continue
        # Same for the word after: "Frank Lampart" is someone typed in full, not Thomas Frank ("Frank").
        next_word = re.match(r'\s+([^\W\d_][\w\'’.-]*)', original[c[1]:])
        # Only a capitalised next word continues a name: "Mourinho vô địch" ("vô" has no tone mark) does not.
        if (c[3] == 'Person' and fold(c[2]) != q[c[0]:c[1]] and ' ' not in q[c[0]:c[1]] and next_word
                and next_word.group(1)[0].isupper()
                and fold(next_word.group(1)) not in QUESTION_WORDS and not _vietnamese(next_word.group(1))
                and not any(a[0] == c[1] + next_word.start(1) for a in candidates)):
            continue
        if len(same) > 1:
            # A bare surname: take the far better connected person ("Kane" -> Harry Kane), else ask.
            if degree.get(same[0][2], 0) < PROMINENCE * max(1, degree.get(same[1][2], 0)):
                raise ValueError('Tên chưa rõ: ' + original[c[0]:c[1]] + ' (có thể là: '
                                 + ', '.join(a[2] for a in same[:4]) + ')')
            c = same[0]
            if any(a[2] == c[2] for a in accepted):
                continue
        accepted.append(c)
    accepted += _fuzzy(original, accepted, index, corrections if corrections is not None else [])
    accepted.sort()
    params={}
    for start,end,name,kind in accepted:
        if mentions is not None:
            mentions.append((original[start:end], name, kind))
        if name in params.values():
            continue
        key = next((k for k in KEYS['club' if kind == 'Club' else 'person'] if k not in params), None)
        if key is None or len(params) >= MAX_ENTITIES:
            raise ValueError(f'Mình chỉ xử lý được tối đa {MAX_ENTITIES} người hoặc CLB trong một câu hỏi. '
                             'Bạn có thể tách thành nhiều câu ngắn hơn.')
        params[key]=name
    return params
