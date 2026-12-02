import re
import unicodedata
from .query import fold


PROMINENCE = 3  # times more graph links than the runner-up


def link(graph, question):
    """Resolve exact canonical/alias mentions, with longest matches and explicit ambiguity.

    Does not guess a surname when multiple people share it.
    """
    rows = graph.run('MATCH (n:FootballEntity) RETURN n.canonical_name AS name,n.aliases AS aliases,labels(n) AS labels,COUNT { (n)--(:FootballEntity) } AS degree')
    degree = {row['name']: row.get('degree') or 0 for row in rows}
    original = unicodedata.normalize('NFC', question)
    q = fold(original)  # NFD then dropping marks keeps one character per NFC character, so offsets match
    candidates = []
    extra = {'mu': 'Manchester United', 'man utd': 'Manchester United', 'spurs': 'Tottenham Hotspur',
             'quỷ đỏ': 'Manchester United', 'the reds': 'Liverpool', 'degea': 'David de Gea'}
    for row in rows:
        aliases = [row['name']] + (row.get('aliases') or [])
        aliases.extend(k for k,v in extra.items() if v==row['name'])
        for alias in aliases:
            if not isinstance(alias,str) or len(alias)<2:
                continue
            for match in re.finditer(r'(?<!\w)' + re.escape(fold(alias)) + r'(?!\w)',q):
                candidates.append((match.start(),match.end(),row['name'],'Club' if 'Club' in row['labels'] else 'Person'))
        # A bare surname ("Ronaldo", "Neville"), matched with its capital letter and accents so that
        # Vietnamese words folding to the same letters ("cần" -> "can") never count.
        surname = row['name'].split()[-1] if 'Club' not in row['labels'] and ' ' in row['name'] else ''
        if len(surname) >= 4 and surname[0].isupper():
            for match in re.finditer(r'(?<!\w)' + re.escape(surname) + r'(?!\w)', original):
                candidates.append((match.start(),match.end(),row['name'],'Person'))
    # A club name typed in part ("liver", "chel", "arse"): an unaccented word of four letters or more that
    # starts the first word of club names, resolved to the far better connected club (same rule as surnames).
    # Unaccented only, so Vietnamese words never count; full mentions found above always win.
    clubs = [(fold(r['name']).split()[0], r['name']) for r in rows if 'Club' in r['labels']]
    for match in re.finditer(r'(?<!\w)[A-Za-z]{4,}(?!\w)', original):
        word = match.group().lower()
        if any(c[0] <= match.start() < c[1] for c in candidates):
            continue
        hits = sorted({name for first, name in clubs if first.startswith(word) and first != word},
                      key=lambda n: -degree.get(n, 0))
        if hits and (len(hits) == 1 or degree.get(hits[0], 0) >= PROMINENCE * max(1, degree.get(hits[1], 0))):
            candidates.append((match.start(), match.end(), hits[0], 'Club'))
    accepted=[]
    for c in sorted(set(candidates),key=lambda c: (-(c[1]-c[0]),c[0],c[2])):
        # A shorter mention inside an already accepted longer one ("Kane" in "Harry Kane") is not ambiguous.
        if any(c[0]<a[1] and a[0]<c[1] for a in accepted):
            continue
        same=sorted({a for a in candidates if a[:2]==c[:2]}, key=lambda a: -degree.get(a[2], 0))
        # A full canonical mention wins over another person's surname/alias (Valencia vs Antonio Valencia).
        exact = [a for a in same if fold(a[2]) == q[c[0]:c[1]]]
        if len(exact) == 1:
            same = exact
            c = exact[0]
        # Do not turn an explicitly named, absent person into a different person sharing their surname.
        before = original[:c[0]].rstrip()
        previous_word = re.search(r'([^\W\d_]+)$', before, re.UNICODE)
        if (c[3] == 'Person' and fold(c[2]) != q[c[0]:c[1]] and previous_word
                and previous_word.group()[0].isupper()
                and fold(previous_word.group()) not in {'hlv','ong','anh','cua','va','voi','ve','hoi','nhu','la','con','the','ai','tu','den','giua'}
                and ' ' not in q[c[0]:c[1]]):
            continue
        if len(same) > 1:
            # A bare surname: take the far better connected person ("Kane" -> Harry Kane), else ask.
            if degree.get(same[0][2], 0) < PROMINENCE * max(1, degree.get(same[1][2], 0)):
                raise ValueError('Tên chưa rõ: ' + question[c[0]:c[1]] + ' (có thể là: '
                                 + ', '.join(a[2] for a in same[:4]) + ')')
            c = same[0]
            if any(a[2] == c[2] for a in accepted):
                continue
        accepted.append(c)
    accepted.sort()
    params={}
    for _,_,name,kind in accepted:
        if name in params.values():
            continue
        primary='club' if kind=='Club' else 'person'
        key=primary if primary not in params else 'other'
        if key in params:
            raise ValueError('Bản hiện tại hỗ trợ tối đa hai thực thể cùng loại trong câu hỏi')
        params[key]=name
    return params
