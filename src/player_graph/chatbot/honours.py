"""Overview questions on honours and coaching tenures: "tỷ lệ vô địch của HLV X", "CLB nào vô địch Ngoại hạng Anh
nhiều nhất", "HLV nào tại vị lâu nhất ở MU"...

Every number is computed here from data/cache/honours.json (Wikidata season winners, head-coach tenures, built by
player_graph.honours). The model only picks a tool when the question's wording is not recognised; it never
writes a number.

Definitions shown with every answer:
- a coach is credited with a title when he was in charge of the winning club at the end of that season;
- a "mùa giải dẫn dắt" is a club and a season whose end (mid-May) falls inside a head-coach tenure;
- league-title rate = national titles / seasons coached at clubs of leagues whose champions are in the data.
"""
import json
import re

from .backend import ROOT
from .query import fold

DATA_FILE = ROOT / 'data/cache/honours.json'
SEASON_END = 4.5 / 12  # mid-May
_STATE = {}

COMPETITION_CUES = [
    ('ENG1', r'ngoai hang anh|premier league|\bepl\b'),
    ('ENGALL', r'vo dich (?:quoc gia |nuoc )?anh\b|giai (?:vo dich )?anh\b|hang nhat anh|bong da anh'),
    ('FACUP', r'\bfa cup\b|\bcup fa\b'),
    ('EFLCUP', r'cup lien doan anh|league cup|carabao|efl cup'),
    ('UCL', r'champions league|\bc1\b|cup c1|cup chau au|\bucl\b'),
    ('UEL', r'europa league|\bc2\b|uefa cup|cup uefa'),
    ('UECL', r'conference league|\bc3\b'),
    ('ESP1', r'la ?liga|vo dich (?:quoc gia )?tay ban nha'),
    ('ITA1', r'serie a|vo dich (?:quoc gia )?(?:y|italia)\b'),
    ('GER1', r'bundesliga|vo dich (?:quoc gia )?duc\b'),
    ('FRA1', r'ligue 1|vo dich (?:quoc gia )?phap\b'),
    ('POR1', r'primeira liga|vo dich (?:quoc gia )?bo dao nha'),
    ('NED1', r'eredivisie|vo dich (?:quoc gia )?ha lan'),
    ('SCO1', r'vo dich (?:quoc gia )?scotland|scottish premiership'),
    ('FCWC', r'club world cup|fifa club|cup the gioi|intercontinental'),
    ('ENGSC', r'sieu cup anh|community shield'),
    ('USC', r'sieu cup chau au|uefa super cup'),
    ('ESPCUP', r'copa del rey|cup nha vua'),
    ('ITACUP', r'coppa italia'),
    ('GERCUP', r'dfb|cup quoc gia duc'),
    ('FRACUP', r'cup quoc gia phap'),
]
CATEGORY_CUES = [('league', r'vo dich quoc gia|\bvdqg\b|chuc vo dich giai|vo dich giai quoc gia|giai vo dich quoc gia'),
                 ('continental', r'chau au|cup chau luc'), ('cup', r'cup quoc gia')]
CATEGORY_VI = {'league': 'vô địch quốc gia', 'cup': 'cúp quốc gia', 'league_cup': 'cúp liên đoàn',
               'continental': 'cúp châu Âu', 'world': 'cúp thế giới cho CLB', 'supercup': 'siêu cúp'}
MAJOR = {'league', 'cup', 'league_cup', 'continental', 'world'}

HONOURS = re.compile(r'vo dich|danh hieu|chuc vo dich|\bcup\b|\bcup\s|trophy|\btitle|thanh cong nhat|giat|doat|\bgianh\b.*\b(?:giai|cup)'
                     r'|gianh (?:duoc )?(?:gi|nhung gi|bao nhieu)|thanh tich|bo suu tap')
TENURE = re.compile(r'tai vi|nhiem ky|bao lau|lau nhat|ngan nhat|bao nhieu (?:mua|nam)\b|thoi gian (?:dan dat|lam hlv|cam quan)')
RATE = re.compile(r'ty le|phan tram|\b%|xac suat|hieu suat')
COACH_WORD = re.compile(r'\bhlv\b|huan luyen vien|nha cam quan|thuyen truong|ong thay')
CLUB_WORD = re.compile(r'\bclb\b|cau lac bo|doi bong|\bdoi\b')
PLAYER_WORD = re.compile(r'cau thu|tien dao|tien ve|hau ve|thu mon')
MOST = re.compile(r'\bnhieu\b.{0,30}\bnhat\b|cao nhat|hang dau|\btop\b|xep hang|thanh cong nhat|lon nhat|lau nhat|'
                  r'ngan nhat|it nhat|thap nhat|\bnhieu\b.{0,30}\bhon ca\b')
COACH_CUE = re.compile(r'\bhlv\b|huan luyen|dan dat|cam quan|ty le|ty so phan tram|phan tram|\bmua\b.{0,20}dan dat|khi lam')
PLAYER_CUE = re.compile(r'cau thu|thi dau|khoac ao|\bchoi\b|ra san')
LAST = re.compile(r'gan nhat|gan day nhat|lan cuoi|moi nhat|cuoi cung|bao lau (?:roi )?(?:chua|khong)|'
                  r'bao nhieu (?:mua|nam) (?:roi )?(?:chua|khong)|chua vo dich.{0,30}bao lau|tu lan cuoi')
TREBLE = re.compile(r'cu an ba|\ban ba\b|treble|cu an bon|\ban bon\b|cu an hai|cu dup|\bdouble\b')
BEST_SEASON = re.compile(r'mua (?:giai )?nao.{0,40}(?:nhieu|thanh cong|thang hoa|ruc ro)')
CURRENT = re.compile(r'hien tai|hien nay|bay gio|luc nay|dang (?:dan dat|cam quan|la hlv|huan luyen|ngoi ghe)|hlv truong hien')
COUNT_COACH = re.compile(r'(?:bao nhieu|may|so luong|so) (?:doi |doi )?(?:hlv|huan luyen vien|nha cam quan|doi hlv|thuyen truong)'
                         r'|thay (?:bao nhieu|may|nhieu) (?:hlv|doi|nguoi)|thay hlv')
HISTORY = re.compile(r'lich su|\bsau\b|tu nam|ke tu|tu sau|tu khi|\bthay\b|da dung|trong vong|tu \d{4}|nam \d{4}')
SIDE_TEAM = re.compile(r'reserves|academy|youth|\bU-?\d{2}\b|under-\d{2}|\bB$|\bII$|Castilla|Atl[eè]tic$|Primavera|women|ladies', re.I)


def load():
    if 'data' not in _STATE:
        if not DATA_FILE.exists():
            return None
        data = json.loads(DATA_FILE.read_text(encoding='utf-8'))
        # Reserve, academy and youth sides are not first-team head-coach jobs.
        data['tenures'] = [t for t in data['tenures'] if not SIDE_TEAM.search(t.get('club_name') or '')]
        by_club = {}
        for t in data['tenures']:
            by_club.setdefault(t['club'], []).append(t)
        for rows in by_club.values():
            rows.sort(key=lambda t: t['start'])
        data['by_club'] = by_club
        for t in data['titles']:
            t['sy'] = season_of(t)
            coach = in_charge(by_club, t['club'], t['end'])
            t['coach'], t['coach_name'] = (coach['person'], coach['person_name']) if coach else (None, None)
        _STATE['data'] = data
    return _STATE['data']


def season_of(t):
    """End year of the football season a title belongs to. A "2014–15" item is 2015. A one-year item played in
    the second half of the year (Community Shield in August, Club World Cup in December) opens the next season:
    the 2008 Club World Cup belongs to 2008–09, not to 2007–08. A year-only date is taken as such an event."""
    if '–' in t['season'] or t['category'] in ('league', 'cup', 'league_cup', 'continental'):
        return t.get('year') or int(t['end'] - 0.3)
    year = int(t['end'])
    return year + 1 if t['end'] - year >= 0.5 or t['end'] == year else year


def season_label(sy):
    return f'{sy - 1}–{str(sy)[2:]}' if sy % 100 else f'{sy - 1}–{sy}'


def in_charge(by_club, club, when):
    """The head coach of `club` at time `when` (latest start among overlapping tenures), or None."""
    # Exact containment first: a coach appointed a week after a cup final did not win it. Month-precision
    # dates get a small margin only when no tenure contains the date.
    for margin in (0, 0.05):
        rows = [t for t in by_club.get(club, []) if t['start'] - margin <= when <= t['end'] + margin]
        if rows:
            return max(rows, key=lambda t: t['start'])
    return None


def _names(graph):
    """qid <-> canonical name for entities of the graph, so answers use the graph's names and link to its nodes."""
    if 'names' not in _STATE:
        rows = graph.run('MATCH (n:FootballEntity) WHERE n.qid IS NOT NULL RETURN n.qid AS qid, n.canonical_name AS name, '
                         'labels(n) AS labels', timeout=30)
        _STATE['names'] = {r['qid']: r['name'] for r in rows}
        _STATE['qids'] = {r['name']: r['qid'] for r in rows}
        _STATE['coaches'] = {r['qid'] for r in rows if 'Coach' in r['labels']}
        _STATE['players'] = {r['qid'] for r in rows if 'Player' in r['labels']}
    return _STATE['names'], _STATE['qids']


def club_name(data, names, qid):
    return names.get(qid) or (data['clubs'].get(qid) or {}).get('name') or qid


def person_name(names, qid, fallback):
    return names.get(qid) or fallback or qid


# --- parsing ---------------------------------------------------------------------------------------------------

def competition(q):
    """(groups, category, label) asked about, or (None, None, None) for all competitions."""
    groups = [g for g, cue in COMPETITION_CUES if re.search(cue, q)]
    if 'ENGALL' in groups:
        # "Vô địch Anh" covers the whole top flight; "Ngoại hạng Anh" only the Premier League era (since 1992-93).
        return {'ENG1', 'ENG1OLD'}, None, 'vô địch nước Anh (Ngoại hạng Anh và Hạng Nhất cũ)'
    if groups:
        data = load()
        label = next(c['name'] for c in data['competitions'].values() if c['group'] == groups[0])
        return set(groups), None, label
    category = next((c for c, cue in CATEGORY_CUES if re.search(cue, q)), None)
    return None, category, CATEGORY_VI.get(category)


def season_years(q, years=None):
    """(first, last) season-end years: "mùa 2015-16" -> (2016, 2016); a pipeline year range otherwise; a bare
    year next to a competition ("Champions League 2005") is the season ending that year."""
    m = re.search(r'((?:19|20)\d{2})\s*[-–/]\s*((?:19|20)?\d{2})\b', q)
    if m and len(m.group(2)) == 2:
        end = int(m.group(1)[:2] + m.group(2))
        end += 100 if end < int(m.group(1)) else 0
        return end, end, 'season'
    if m and int(m.group(2)) == int(m.group(1)) + 1 and re.search(r'mua', q):
        return int(m.group(2)), int(m.group(2)), 'season'
    if years is None:
        bare = re.findall(r'\b((?:19|20)\d{2})\b', q)
        if len(bare) == 1:
            return int(bare[0]), int(bare[0])
    return years


def title_year(t):
    return t.get('year') or int(t['end'] - 0.3)


# Domestic cups can only be won by clubs of their country's league.
CUP_COUNTRY = {'FACUP': 'ENG1', 'EFLCUP': 'ENG1', 'ENGSC': 'ENG1', 'ESPCUP': 'ESP1', 'ESPSC': 'ESP1', 'ITACUP': 'ITA1',
               'ITASC': 'ITA1', 'GERCUP': 'GER1', 'FRACUP': 'FRA1', 'FRALCUP': 'FRA1', 'FRASC': 'FRA1', 'NEDCUP': 'NED1',
               'PORCUP': 'POR1', 'PORSC': 'POR1', 'SCOCUP': 'SCO1', 'SCOLCUP': 'SCO1', 'TURCUP': 'TUR1'}
EUROPE = {'ENG1', 'ESP1', 'ITA1', 'GER1', 'FRA1', 'NED1', 'POR1', 'SCO1', 'TUR1', 'RUS1', 'UKR1', 'BEL1', 'GRE1', 'AUT1'}


def years_with_titles(data):
    if 'years' not in _STATE:
        years = {}
        for t in data['titles']:
            years.setdefault(t['group'], set()).add(t.get('sy') or title_year(t))
        _STATE['years'] = years
    return _STATE['years']


def could_win(data, club, year, group):
    """True when `club` could have won competition `group` in the season ending `year`, as far as the data tells:
    the competition has a champion that year and the club plays in the right country (or Europe)."""
    if year not in years_with_titles(data).get(group, ()):
        return False
    league = (data['clubs'].get(club) or {}).get('league')
    if group in ('ENG1', 'ENG1OLD'):
        return league == 'ENG1'
    if group in CUP_COUNTRY:
        return league == CUP_COUNTRY[group]
    category = next(c['category'] for c in data['competitions'].values() if c['group'] == group)
    if category == 'league':
        return league == group
    if category in ('continental', 'supercup', 'world'):
        return league in EUROPE
    return True


def keep(t, groups, category, years, major_only=False):
    if groups and t['group'] not in groups:
        return False
    if category and t['category'] != category:
        return False
    if major_only and not groups and not category and t['category'] not in MAJOR:
        return False
    if years:
        first, last = years[:2]
        # "mùa 2007-08" means the season (the 2008 Club World Cup is not in it); a bare year or a range of
        # years means the year in the title's name ("Club World Cup 2008", "từ 2010 đến 2015").
        value = t['sy'] if len(years) > 2 else title_year(t)
        if (first and value < first) or (last and value > last):
            return False
    return True


# --- computations ----------------------------------------------------------------------------------------------

def seasons_coached(data, person, years=None):
    """[(club, season-end year)] whose mid-May falls inside one of the person's head-coach tenures."""
    out = set()
    for t in data['tenures']:
        if t['person'] != person:
            continue
        for year in range(int(t['start']), int(t['end']) + 1):
            when = year + SEASON_END
            if t['start'] <= when <= t['end'] and in_charge(data['by_club'], t['club'], when) is t:
                if not years or ((not years[0] or year >= years[0]) and (not years[1] or year <= years[1])):
                    out.add((t['club'], year))
    return sorted(out, key=lambda s: s[1])


def coach_record(data, person, groups=None, category=None, years=None):
    titles = [t for t in data['titles'] if t['coach'] == person and keep(t, groups, category, years)]
    seasons = seasons_coached(data, person, years)
    leagues = {c['group'] for c in data['competitions'].values() if c['category'] == 'league'}
    # The rate's denominator: seasons in which the coach's club could have won it (right country, and a
    # champion of that competition recorded for that year). Without a competition: any national league.
    targets = groups or ({c['group'] for c in data['competitions'].values() if c['category'] == category} if category else leagues)
    pool = [s for s in seasons if any(could_win(data, s[0], s[1], g) for g in targets)]
    league_titles = [t for t in titles if t['category'] == 'league']
    trophy_seasons = {(t['club'], t['sy']) for t in titles if t['category'] in MAJOR}
    return {'titles': titles, 'seasons': seasons, 'pool': pool, 'league_titles': league_titles,
            'trophy_seasons': trophy_seasons & set(seasons)}


def player_titles(data, person, groups=None, category=None, years=None):
    """Titles of the clubs a player belonged to when the season ended (Wikidata P54 periods)."""
    if 'spells' not in _STATE:
        from ..derived import load_spells
        _STATE['spells'] = load_spells()
        by_club = {}
        for t in data['titles']:
            by_club.setdefault(t['club'], []).append(t)
        _STATE['titles_by_club'] = by_club
    row = _STATE['spells'].get(person)
    if not row:
        return []
    found = []
    for club, start, end in player_periods(row['player']):
        found += [t for t in _STATE['titles_by_club'].get(club, ()) if start <= t['end'] <= end
                  and keep(t, groups, category, years, major_only=True)]
    return sorted({id(t): t for t in found}.values(), key=lambda t: t['end'])


def player_periods(spells):
    """Dated club periods. A missing end closes at the next club's start; the last open period counts only when
    it started in the last four seasons (Wikidata often never closes old periods: Janko "at Celtic" since 2015)."""
    from datetime import date
    today = date.today().year + (date.today().month - 1) / 12
    # A year-only date ("2003") reads as 1 January; transfers happen in summer, so it is taken as mid-year
    # (Cristiano Ronaldo joined in August 2003 and must not get the 2002-03 title).
    mid = lambda x: x + 0.5 if x is not None and float(x).is_integer() else x
    dated = sorted(((c, mid(a), mid(b)) for c, a, b in spells if a is not None), key=lambda s: s[1])
    out = []
    for i, (club, start, end) in enumerate(dated):
        if end is None:
            later = [s[1] for s in dated[i + 1:] if s[1] > start and s[0] != club]
            end = later[0] if later else (today if start >= today - 4 else None)
        if end and end > start:
            out.append((club, start, end))
    return out


def pct(a, b):
    return f'{100 * a / b:.1f}'.replace('.', ',') + '%' if b else '–'


def breakdown(titles, limit=8):
    counts = {}
    for t in titles:
        counts[t['name']] = counts.get(t['name'], 0) + 1
    return ', '.join(f'{n} {name}' for name, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:limit])


def seasons_text(titles, limit=12):
    shown = list(dict.fromkeys(t['season'] for t in sorted(titles, key=lambda t: t['end'])))
    return ', '.join(shown[:limit]) + (f' và {len(shown) - limit} mùa khác' if len(shown) > limit else '')


NOTE = ('_Nguồn: Wikidata (người vô địch từng mùa, HLV trưởng của CLB) và Wikipedia (danh sách HLV của MU, Liverpool, '
        'Chelsea, Arsenal, Man City; các trận Siêu cúp Anh). Danh hiệu được tính cho HLV đang dẫn dắt vào ngày mùa giải '
        'hoặc trận chung kết kết thúc; Wikidata có thể thiếu một số mùa._')


# --- answers ---------------------------------------------------------------------------------------------------

def answer_coach(graph, data, name, qid, q, years):
    groups, category, label = competition(q)
    names, _ = _names(graph)
    r = coach_record(data, qid, groups, category, years)
    if not r['seasons'] and not r['titles']:
        return None
    seasons, titles = r['seasons'], r['titles']
    clubs = []
    for club, _ in seasons:
        if club not in clubs:
            clubs.append(club)
    span = f' ({years[0] or ""}–{years[1] or ""})' if years else ''
    lines = [f'**{name}** dẫn dắt **{len(seasons)} mùa giải**{span} ở {len(clubs)} CLB '
             f'({", ".join(club_name(data, names, c) for c in clubs[:8])}{"…" if len(clubs) > 8 else ""}).']
    if groups or category:
        lines.append(f'- Vô địch **{label}**: **{len(titles)} lần**' + (f' ({seasons_text(titles)})' if titles else '') + '.')
        if groups and r['pool']:
            lines.append(f'- Tỷ lệ: {len(titles)}/{len(r["pool"])} mùa có thể tranh chức này = **{pct(len(titles), len(r["pool"]))}**.')
    else:
        lt = r['league_titles']
        lines.append(f'- Vô địch quốc gia: **{len(lt)} lần**' + (f' ({breakdown(lt)}; {seasons_text(lt)})' if lt else '') + '.')
        lines.append(f'- **Tỷ lệ vô địch quốc gia: {len(lt)}/{len(r["pool"])} mùa = {pct(len(lt), len(r["pool"]))}**'
                     + (f' (chỉ tính mùa ở các giải có dữ liệu nhà vô địch; {len(seasons) - len(r["pool"])} mùa khác không tính)'
                        if len(seasons) != len(r['pool']) else '') + '. Mẫu số gồm cả mùa CLB đá ở hạng dưới.')
        major = [t for t in titles if t['category'] in MAJOR]
        lines.append(f'- Tổng cộng **{len(major)} danh hiệu lớn** (không tính siêu cúp)' + (f': {breakdown(major)}' if major else '') + '.')
        lines.append(f'- Số mùa có ít nhất một danh hiệu lớn: {len(r["trophy_seasons"])}/{len(seasons)} = '
                     f'**{pct(len(r["trophy_seasons"]), len(seasons))}**.')
        supers = [t for t in titles if t['category'] == 'supercup']
        if supers:
            lines.append(f'- Ngoài ra có {len(supers)} siêu cúp ({breakdown(supers)}).')
        outside = []
        for club, _ in seasons:
            if not (data['clubs'].get(club) or {}).get('league') and club not in outside:
                outside.append(club)
        if outside:
            lines.append('- Danh hiệu ở các giải ngoài danh sách đang theo dõi (giải của '
                         + ', '.join(club_name(data, names, c) for c in outside[:4]) + ') chưa được tính.')
    rows = [{'name': f"{t['name']} {t['season']}", 'club': club_name(data, names, t['club']), 'season': t['season'],
             'competition': t['name'], 'count': 1} for t in sorted(titles, key=lambda t: t['end'])]
    edges = [(name, 'HEAD_COACH_OF', club_name(data, names, c)) for c in clubs if c in names]
    return {'answer': '\n'.join(lines) + '\n\n' + NOTE, 'rows': rows, 'edges': edges, 'tool': 'coach_record',
            'args': {'person': name, 'competition': label, 'years': years}}


def answer_player(graph, data, name, qid, q, years):
    groups, category, label = competition(q)
    names, _ = _names(graph)
    titles = player_titles(data, qid, groups, category, years)
    if not titles:
        return {'answer': f'Mình chưa tìm thấy danh hiệu nào của các CLB mà **{name}** thuộc biên chế lúc mùa giải kết thúc'
                          + (f' ở {label}' if label else '') + '.\n\n' + NOTE, 'rows': [], 'edges': [], 'tool': 'player_titles',
                'args': {'person': name}}
    by_club = {}
    for t in titles:
        by_club.setdefault(club_name(data, names, t['club']), []).append(t)
    lines = [f'**{name}** thuộc biên chế CLB vô địch **{len(titles)} lần**' + (f' ở {label}' if label else ' (danh hiệu lớn, không tính siêu cúp)') + ':']
    lines += [f'- **{club}**: {breakdown(ts)} ({seasons_text(ts, 8)})' for club, ts in by_club.items()]
    lines.append('\n_Tính theo thời gian cầu thủ thuộc biên chế CLB trên Wikidata khi mùa giải kết thúc; có thể gồm mùa '
                 'cầu thủ ít ra sân hoặc đang được cho mượn._')
    rows = [{'name': f"{t['name']} {t['season']}", 'club': club_name(data, names, t['club']), 'count': 1} for t in titles]
    edges = [(name, 'SQUAD_MEMBER_OF', c) for c in by_club if c in names.values()]
    return {'answer': '\n'.join(lines), 'rows': rows, 'edges': edges, 'tool': 'player_titles', 'args': {'person': name}}


def answer_club(graph, data, name, qid, q, years, coach=None):
    groups, category, label = competition(q)
    names, _ = _names(graph)
    titles = [t for t in data['titles'] if t['club'] == qid and keep(t, groups, category, years, major_only=True)]
    if coach:
        titles = [t for t in titles if t['coach'] == coach[1]]
    scope = f'**{label}**' if label else 'các danh hiệu lớn (không tính siêu cúp)'
    who = f' dưới thời **{coach[0]}**' if coach else ''
    if not titles:
        text = f'Mình chưa tìm thấy lần nào **{name}** vô địch {scope}{who} trong dữ liệu.'
        return {'answer': text + '\n\n' + NOTE, 'rows': [], 'edges': [], 'tool': 'club_titles', 'args': {'club': name}}
    if years and len(years) > 2 and not coach:
        # One season asked about ("MU vô địch mùa 2007-08 những giải gì?"): what was won that season.
        everything = sorted((t for t in data['titles'] if t['club'] == qid and t['sy'] == years[0]
                             and (not (groups or category) or keep(t, groups, category, None))), key=lambda t: t['end'])
        coach_names = list(dict.fromkeys(person_name(names, t['coach'], t['coach_name']) for t in everything if t['coach']))
        text = (f'Mùa **{season_label(years[0])}**, **{name}** giành: ' + ', '.join(
            t['name'] + ('' if '–' in t['season'] else f' {t["season"]}') for t in everything)
            + (f' (HLV {", ".join(coach_names)})' if coach_names else '') + '.')
        return {'answer': text + '\n\n' + NOTE, 'rows': [{'name': f"{t['name']} {t['season']}"} for t in everything],
                'edges': [], 'tool': 'club_season', 'args': {'club': name, 'season': season_label(years[0])}}
    lines = [f'**{name}** đã vô địch {scope}{who} **{len(titles)} lần**' + (f': {breakdown(titles, 10)}.' if not label else '.')]
    if not label:
        supers = [t for t in data['titles'] if t['club'] == qid and t['category'] == 'supercup' and keep(t, None, None, years)
                  and (not coach or t['coach'] == coach[1])]
        if supers:
            lines[0] += f' Tính cả {len(supers)} siêu cúp ({breakdown(supers)}) là **{len(titles) + len(supers)} danh hiệu**.'
    if label:
        lines.append(f'Các mùa: {seasons_text(titles, 40)}.')
    else:
        by_season = {}
        for t in sorted(titles, key=lambda t: t['end']):
            entry = by_season.setdefault(t['sy'], [season_label(t['sy']), []])
            entry[1].append(t['name'] + ('' if '–' in t['season'] else f' {t["season"]}'))
        recent = list(by_season.values())[-15:]
        lines.append('Các mùa gần nhất: ' + '; '.join(f'{season} ({", ".join(won)})' for season, won in reversed(recent))
                     + (f'; cùng {len(by_season) - 15} mùa khác' if len(by_season) > 15 else '') + '.')
    coaches = {}
    for t in titles:
        if t['coach']:
            key = person_name(names, t['coach'], t['coach_name'])
            coaches[key] = coaches.get(key, 0) + 1
    if coaches and not coach and COACH_WORD.search(q) and MOST.search(q):
        best = max(coaches.items(), key=lambda kv: kv[1])
        lines.insert(0, f'HLV giúp **{name}** giành nhiều {label or "danh hiệu lớn"} nhất là **{best[0]}** với **{best[1]} lần**.')
    if coaches and not coach:
        unknown = sum(1 for t in titles if not t['coach'])
        lines.append('HLV dẫn dắt khi vô địch: ' + ', '.join(f'**{n}** ({c})' for n, c in sorted(coaches.items(), key=lambda kv: -kv[1])[:8]) + '.'
                     + (f' Còn {unknown} danh hiệu chưa xác định được HLV vì Wikidata thiếu ngày của nhiệm kỳ.' if unknown else ''))
    rows = [{'name': f"{t['name']} {t['season']}", 'coach': person_name(names, t['coach'], t['coach_name']) if t['coach'] else None,
             'count': 1} for t in sorted(titles, key=lambda t: t['end'])]
    edges = [(n, 'HEAD_COACH_OF', name) for n in coaches if n in names.values()]
    return {'answer': '\n\n'.join(lines) + '\n\n' + NOTE, 'rows': rows, 'edges': edges, 'tool': 'club_titles',
            'args': {'club': name, 'competition': label, 'years': years}}


def answer_winner(graph, data, q, years):
    groups, category, label = competition(q)
    names, _ = _names(graph)
    if not (groups or category) or not years:
        return None
    titles = sorted((t for t in data['titles'] if keep(t, groups, category, years)), key=lambda t: t['end'])
    if not titles:
        return {'answer': f'Dữ liệu chưa có nhà vô địch {label} trong giai đoạn bạn hỏi.\n\n' + NOTE, 'rows': [], 'edges': [],
                'tool': 'season_winner', 'args': {'competition': label, 'years': years}}
    lines = [f'- **{t["name"]} {t["season"]}**: **{club_name(data, names, t["club"])}**'
             + (f', HLV **{person_name(names, t["coach"], t["coach_name"])}**' if t['coach'] else '') for t in titles[:30]]
    edges = [(person_name(names, t['coach'], t['coach_name']), 'HEAD_COACH_OF', club_name(data, names, t['club']))
             for t in titles if t['coach'] in names and t['club'] in names]
    rows = [{'name': club_name(data, names, t['club']), 'season': t['season'],
             'coach': person_name(names, t['coach'], t['coach_name']) if t['coach'] else None} for t in titles]
    return {'answer': 'Nhà vô địch theo dữ liệu:\n' + '\n'.join(lines) + '\n\n' + NOTE, 'rows': rows, 'edges': edges,
            'tool': 'season_winner', 'args': {'competition': label, 'years': years}}


def rank_coaches(graph, data, q, years, by_rate, limit=10, min_seasons=5):
    groups, category, label = competition(q)
    names, _ = _names(graph)
    _names(graph)
    people = {t['person'] for t in data['tenures'] if t['person'] in _STATE['coaches'] or t['person'] in names}
    rows = []
    for p in people:
        r = coach_record(data, p, groups, category, years)
        won = r['titles'] if (groups or category) else r['league_titles'] if by_rate else [t for t in r['titles'] if t['category'] in MAJOR]
        base = len(r['pool'])
        if by_rate and base < min_seasons:
            continue
        if won:
            rows.append({'name': person_name(names, p, None), 'count': len(won), 'seasons': base,
                         'rate': len(won) / base if base else 0})
    key = (lambda r: (-r['rate'], -r['count'], r['name'])) if by_rate else (lambda r: (-r['count'], r['rate'] * -1, r['name']))
    rows = sorted(rows, key=key)[:limit]
    what = label or ('vô địch quốc gia' if by_rate else 'danh hiệu lớn (không tính siêu cúp)')
    if by_rate:
        head = (f'HLV có **tỷ lệ {"vô địch " + label if label else what}** cao nhất trong số {len(people)} HLV của đồ thị '
                f'(chỉ xét người dẫn dắt từ {min_seasons} mùa trở lên ở giải có dữ liệu):')
        body = [f'{i + 1}. **{r["name"]}**: {r["count"]}/{r["seasons"]} mùa = **{pct(r["count"], r["seasons"])}**' for i, r in enumerate(rows)]
    else:
        head = f'HLV giành nhiều **{what}** nhất trong số {len(people)} HLV của đồ thị:'
        body = [f'{i + 1}. **{r["name"]}**: **{r["count"]}** ({r["seasons"]} mùa dẫn dắt)' for i, r in enumerate(rows)]
    return {'answer': head + '\n' + '\n'.join(body) + '\n\n' + NOTE, 'rows': rows, 'edges': [],
            'tool': 'rank_coaches', 'args': {'by': 'rate' if by_rate else 'titles', 'competition': label, 'years': years}}


def rank_clubs(graph, data, q, years, limit=10):
    groups, category, label = competition(q)
    names, _ = _names(graph)
    counts = {}
    for t in data['titles']:
        if keep(t, groups, category, years, major_only=True):
            counts.setdefault(t['club'], []).append(t)
    rows = sorted(({'name': club_name(data, names, c), 'count': len(ts), 'in_graph': c in names} for c, ts in counts.items()),
                  key=lambda r: (-r['count'], r['name']))[:limit]
    what = label or 'danh hiệu lớn (không tính siêu cúp)'
    span = f' từ {years[0]} đến {years[1]}' if years and years[0] and years[1] else ''
    body = [f'{i + 1}. **{r["name"]}**: **{r["count"]}**' for i, r in enumerate(rows)]
    return {'answer': f'CLB vô địch **{what}** nhiều nhất{span}:\n' + '\n'.join(body) + '\n\n' + NOTE, 'rows': rows, 'edges': [],
            'tool': 'rank_clubs', 'args': {'competition': label, 'years': years}}


def rank_players(graph, data, q, years, limit=10):
    groups, category, label = competition(q)
    names, _ = _names(graph)
    rows = []
    for p in _STATE['players']:
        n = len(player_titles(data, p, groups, category, years))
        if n:
            rows.append({'name': names[p], 'count': n})
    rows = sorted(rows, key=lambda r: (-r['count'], r['name']))[:limit]
    what = label or 'danh hiệu lớn (không tính siêu cúp)'
    body = [f'{i + 1}. **{r["name"]}**: **{r["count"]}**' for i, r in enumerate(rows)]
    return {'answer': f'Cầu thủ trong đồ thị có nhiều **{what}** nhất (tính theo CLB họ thuộc biên chế khi mùa giải kết thúc):\n'
                      + '\n'.join(body) + '\n\n' + NOTE, 'rows': rows, 'edges': [], 'tool': 'rank_players',
            'args': {'competition': label, 'years': years}}


def compare_coaches(graph, data, people, q, years):
    groups, category, label = competition(q)
    lines, rows = [], []
    for name, qid in people:
        r = coach_record(data, qid, groups, category, years)
        won = r['titles'] if (groups or category) else r['league_titles']
        major = [t for t in r['titles'] if t['category'] in MAJOR]
        rows.append({'name': name, 'count': len(won), 'seasons': len(r['pool']), 'rate': len(won) / len(r['pool']) if r['pool'] else 0,
                     'major': len(major)})
        lines.append(f'- **{name}**: {len(won)} lần {label or "vô địch quốc gia"} / {len(r["pool"])} mùa = '
                     f'**{pct(len(won), len(r["pool"]))}**; tổng {len(major)} danh hiệu lớn.')
    a, b = rows
    if a['rate'] == b['rate']:
        verdict = 'Hai HLV có tỷ lệ bằng nhau.'
    else:
        best = max(rows, key=lambda r: r['rate'])
        verdict = f'**{best["name"]}** có tỷ lệ {label or "vô địch quốc gia"} cao hơn.'
    return {'answer': '\n'.join(lines) + '\n\n' + verdict + '\n\n' + NOTE, 'rows': rows,
            'edges': [], 'tool': 'compare_coaches', 'args': {'competition': label, 'years': years}}


def answer_tenures(graph, data, club, qid, q, years, person=None):
    names, _ = _names(graph)
    rows = [t for t in data['by_club'].get(qid, []) if t['end'] - t['start'] >= 0.02]
    if years:
        rows = [t for t in rows if (not years[0] or t['end'] >= years[0]) and (not years[1] or t['start'] <= years[1] + 1)]
    if person:
        rows = [t for t in rows if t['person'] == person[1]]
        if not rows:
            return {'answer': f'Dữ liệu không ghi nhận **{person[0]}** là HLV trưởng của **{club}**.', 'rows': [], 'edges': [],
                    'tool': 'club_tenures', 'args': {'club': club}}
        total = sum(t['end'] - t['start'] for t in rows)
        spans = '; '.join(f'{_ym(t["start"])} – {"nay" if t.get("open") and t is rows[-1] else _ym(t["end"])}' for t in rows)
        return {'answer': f'**{person[0]}** dẫn dắt **{club}** tổng cộng khoảng **{_dur(total)}** ({spans}).\n\n' + NOTE,
                'rows': [], 'edges': [(person[0], 'HEAD_COACH_OF', club)], 'tool': 'club_tenures', 'args': {'club': club}}
    if not rows:
        return None
    longest = sorted(rows, key=lambda t: -(t['end'] - t['start']))
    durations = [t['end'] - t['start'] for t in rows]
    shortest = re.search(r'ngan nhat|it nhat', q)
    pick = longest[::-1] if shortest else longest
    span = f' giai đoạn {years[0] or ""}–{years[1] or ""}' if years else ''
    lines = [f'**{club}** có **{len({t["person"] for t in rows})} HLV trưởng**{span} trong dữ liệu '
             f'(tính cả HLV tạm quyền), thời gian tại vị trung bình **{_dur(sum(durations) / len(durations))}**.',
             ('Tại vị ngắn nhất:' if shortest else 'Tại vị lâu nhất:')]
    lines += [f'{i + 1}. **{person_name(names, t["person"], t["person_name"])}**: {_dur(t["end"] - t["start"])} '
              f'({_ym(t["start"])} – {"nay" if t.get("open") else _ym(t["end"])})' for i, t in enumerate(pick[:8])]
    out_rows = [{'name': person_name(names, t['person'], t['person_name']), 'years': round(t['end'] - t['start'], 2)} for t in pick[:8]]
    edges = [(r['name'], 'HEAD_COACH_OF', club) for r in out_rows if r['name'] in names.values()]
    return {'answer': lines[0] + '\n\n' + '\n'.join(lines[1:]) + '\n\n' + NOTE, 'rows': out_rows, 'edges': edges, 'tool': 'club_tenures',
            'args': {'club': club, 'years': years}}


def league_groups(data):
    return {c['group'] for c in data['competitions'].values() if c['category'] == 'league'}


def is_caretaker(t):
    return any(re.search(r'caretaker|interim|tạm', r, re.I) for r in t.get('roles') or [])


def tenure_span(rows):
    return '; '.join(f'{_ym(t["start"])} – {"nay" if t.get("open") else _ym(t["end"])}' for t in rows)


def answer_at_club(graph, data, club, club_qid, person, person_qid, q, years):
    """One person and one club: the coach's record there (seasons, titles, rate), else the player's titles there."""
    names, _ = _names(graph)
    groups, category, label = competition(q)
    spells = sorted((t for t in data['by_club'].get(club_qid, []) if t['person'] == person_qid), key=lambda t: t['start'])
    if not spells or (PLAYER_CUE.search(q) and not COACH_CUE.search(q)):
        titles = [t for t in player_titles(data, person_qid, groups, category, years) if t['club'] == club_qid]
        if titles or not spells:
            if not titles:
                return {'answer': f'Mình chưa tìm thấy danh hiệu nào **{person}** giành cùng **{club}**: dữ liệu không ghi nhận '
                                  f'người này là HLV trưởng, hoặc thuộc biên chế CLB vào cuối một mùa {club} vô địch.\n\n' + NOTE,
                        'rows': [], 'edges': [], 'tool': 'person_at_club', 'args': {'person': person, 'club': club}}
            supers = [t for t in data['titles'] if t['club'] == club_qid and t['category'] == 'supercup'
                      and t in player_titles(data, person_qid, {'ENGSC', 'USC'}, None, years)]
            text = (f'**{person}** thuộc biên chế **{club}** khi CLB vô địch **{len(titles)} lần**'
                    + (f' {label}' if label else ' (danh hiệu lớn, không tính siêu cúp)') + f': {breakdown(titles)}.\n\n'
                    + f'Các mùa: {seasons_text(titles, 30)}.'
                    + (f'\n\nNgoài ra có {len(supers)} siêu cúp.' if supers and not label else '')
                    + '\n\n_Tính theo thời gian cầu thủ thuộc biên chế CLB trên Wikidata khi mùa giải kết thúc._')
            return {'answer': text, 'rows': [{'name': f"{t['name']} {t['season']}", 'count': 1} for t in titles],
                    'edges': [(person, 'SQUAD_MEMBER_OF', club)], 'tool': 'player_at_club', 'args': {'person': person, 'club': club}}
    seasons = [s for s in seasons_coached(data, person_qid, years) if s[0] == club_qid]
    titles = [t for t in data['titles'] if t['club'] == club_qid and t['coach'] == person_qid and keep(t, groups, category, years)]
    leagues = groups or league_groups(data)
    pool = [s for s in seasons if any(could_win(data, club_qid, s[1], g) for g in leagues)]
    total = sum(t['end'] - t['start'] for t in spells)
    lines = [f'**{person}** dẫn dắt **{club}** khoảng **{_dur(total)}** ({tenure_span(spells)}), tức **{len(seasons)} mùa giải** '
             f'trọn vẹn tính đến cuối mùa.']
    if groups or category:
        lines.append(f'- Vô địch **{label}**: **{len(titles)} lần**' + (f' ({seasons_text(titles, 20)})' if titles else '') + '.')
        if groups and pool:
            lines.append(f'- Tỷ lệ: {len(titles)}/{len(pool)} mùa = **{pct(len(titles), len(pool))}**.')
    else:
        lt = [t for t in titles if t['category'] == 'league']
        major = [t for t in titles if t['category'] in MAJOR]
        won_seasons = {t['sy'] for t in major}
        lines.append(f'- Vô địch quốc gia: **{len(lt)} lần**' + (f' ({seasons_text(lt, 20)})' if lt else '') + '.')
        lines.append(f'- **Tỷ lệ vô địch quốc gia: {len(lt)}/{len(pool)} mùa = {pct(len(lt), len(pool))}**.')
        lines.append(f'- **{len(major)} danh hiệu lớn** (không tính siêu cúp)' + (f': {breakdown(major, 10)}' if major else '') + '.')
        lines.append(f'- Mùa có ít nhất một danh hiệu lớn: {len(won_seasons)}/{len(seasons)} = **{pct(len(won_seasons), len(seasons))}**.')
        supers = [t for t in titles if t['category'] == 'supercup']
        if supers:
            lines.append(f'- Ngoài ra có {len(supers)} siêu cúp ({breakdown(supers)}).')
    if not seasons:
        lines.append('- Nhiệm kỳ không trùm qua cuối mùa giải nào, nên không tính tỷ lệ theo mùa.')
    rows = [{'name': f"{t['name']} {t['season']}", 'count': 1} for t in sorted(titles, key=lambda t: t['end'])]
    return {'answer': lines[0] + '\n\n' + '\n'.join(lines[1:]) + '\n\n' + NOTE, 'rows': rows,
            'edges': [(person, 'HEAD_COACH_OF', club)], 'tool': 'coach_at_club', 'args': {'person': person, 'club': club}}


def rank_club_coaches(graph, data, club, club_qid, q, years, by_rate, limit=10):
    names, _ = _names(graph)
    groups, category, label = competition(q)
    people = {}
    for t in data['by_club'].get(club_qid, []):
        people.setdefault(t['person'], t['person_name'])
    rows = []
    for person, fallback in people.items():
        seasons = [s for s in seasons_coached(data, person, years) if s[0] == club_qid]
        titles = [t for t in data['titles'] if t['club'] == club_qid and t['coach'] == person and keep(t, groups, category, years, True)]
        won = titles if (groups or category) else [t for t in titles if t['category'] == 'league'] if by_rate else titles
        pool = [s for s in seasons if any(could_win(data, club_qid, s[1], g) for g in (groups or league_groups(data)))]
        if by_rate and len(pool) < 2:
            continue
        if won:
            rows.append({'name': person_name(names, person, fallback), 'count': len(won), 'seasons': len(pool),
                         'major': len(titles), 'rate': len(won) / len(pool) if pool else 0})
    if by_rate:
        rows = sorted(rows, key=lambda r: (-r['rate'], -r['count'], r['name']))[:limit]
        what = f'vô địch {label}' if label else 'vô địch quốc gia'
        head = (f'HLV của **{club}** có **tỷ lệ {what}** cao nhất (chỉ xét người dẫn dắt từ 2 mùa trở lên; '
                f'{len(people) - len(rows)} HLV còn lại chưa giành chức nào hoặc dẫn dắt dưới 2 mùa):')
        body = [f'{i + 1}. **{r["name"]}**: {r["count"]}/{r["seasons"]} mùa = **{pct(r["count"], r["seasons"])}**'
                + ('' if groups or category else f'; {r["major"]} danh hiệu lớn') for i, r in enumerate(rows)]
    else:
        rows = sorted(rows, key=lambda r: (-r['count'], r['name']))[:limit]
        what = label or 'danh hiệu lớn (không tính siêu cúp)'
        head = f'HLV giúp **{club}** giành nhiều **{what}** nhất:'
        body = [f'{i + 1}. **{r["name"]}**: **{r["count"]}** ({r["seasons"]} mùa dẫn dắt)' for i, r in enumerate(rows)]
    if not rows:
        return {'answer': f'Chưa có HLV nào của **{club}** đủ dữ liệu để xếp hạng.\n\n' + NOTE, 'rows': [], 'edges': [],
                'tool': 'rank_club_coaches', 'args': {'club': club}}
    edges = [(r['name'], 'HEAD_COACH_OF', club) for r in rows if r['name'] in names.values()]
    return {'answer': head + '\n' + '\n'.join(body) + '\n\n' + NOTE, 'rows': rows, 'edges': edges,
            'tool': 'rank_club_coaches', 'args': {'club': club, 'by': 'rate' if by_rate else 'titles'}}


def rank_club_players(graph, data, club, club_qid, q, years, limit=10):
    names, _ = _names(graph)
    groups, category, label = competition(q)
    rows = []
    for p in _STATE['players']:
        n = sum(1 for t in player_titles(data, p, groups, category, years) if t['club'] == club_qid)
        if n:
            rows.append({'name': names[p], 'count': n})
    rows = sorted(rows, key=lambda r: (-r['count'], r['name']))[:limit]
    what = label or 'danh hiệu lớn (không tính siêu cúp)'
    body = [f'{i + 1}. **{r["name"]}**: **{r["count"]}**' for i, r in enumerate(rows)]
    return {'answer': f'Cầu thủ (trong đồ thị) giành nhiều **{what}** nhất cùng **{club}**:\n' + '\n'.join(body)
                      + '\n\n_Tính theo thời gian cầu thủ thuộc biên chế CLB trên Wikidata khi mùa giải kết thúc._',
            'rows': rows, 'edges': [(r['name'], 'SQUAD_MEMBER_OF', club) for r in rows], 'tool': 'rank_club_players',
            'args': {'club': club}}


def answer_last(graph, data, q, club=None, person=None):
    """The latest title in scope, and how many seasons have passed since."""
    names, _ = _names(graph)
    groups, category, label = competition(q)
    pool = [t for t in data['titles'] if keep(t, groups, category, None, major_only=True)]
    scope = [t for t in pool if (not club or t['club'] == club[1]) and (not person or t['coach'] == person[1])]
    what = label or 'danh hiệu lớn (không tính siêu cúp)'
    if not club and not person:
        if not (groups or category):
            return None
        latest = max(pool, key=lambda t: t['end'])
        same = [t for t in pool if t['sy'] == latest['sy'] and t['group'] == latest['group']]
        text = (f'Nhà vô địch **{label}** gần nhất trong dữ liệu: ' + ', '.join(
            f'**{club_name(data, names, t["club"])}** ({t["season"]}' + (f', HLV {person_name(names, t["coach"], t["coach_name"])})'
                                                                    if t['coach'] else ')') for t in same) + '.')
        return {'answer': text + '\n\n' + NOTE, 'rows': [{'name': club_name(data, names, t['club'])} for t in same], 'edges': [],
                'tool': 'latest_winner', 'args': {'competition': label}}
    who = f'**{club[0]}**' if club else f'**{person[0]}**'
    if not scope:
        return {'answer': f'Mình chưa tìm thấy lần nào {who} vô địch {what} trong dữ liệu.\n\n' + NOTE, 'rows': [], 'edges': [],
                'tool': 'latest_title', 'args': {}}
    last = max(scope, key=lambda t: t['end'])
    together = [t for t in scope if t['sy'] == last['sy'] and (not club or t['club'] == last['club'])]
    coach = (f', HLV **{person_name(names, last["coach"], last["coach_name"])}**' if club and last['coach'] else
             f' cùng **{club_name(data, names, last["club"])}**' if person else '')
    text = (f'Lần gần nhất {who} vô địch {what} là mùa **{season_label(last["sy"])}**: '
            + ', '.join(f'{t["name"]}' + ('' if '–' in t['season'] else f' {t["season"]}') for t in together) + f'{coach}.')
    # Seasons since then, up to the latest season with a recorded champion of the same competitions.
    relevant = {t['group'] for t in scope} if (groups or category) else {t['group'] for t in pool}
    latest_sy = max(t['sy'] for t in pool if t['group'] in relevant)
    gap = latest_sy - last['sy']
    if gap > 0:
        text += (f' Từ đó đến nay đã **{gap} mùa** chưa vô địch {what} '
                 f'(từ {season_label(last["sy"] + 1)} đến {season_label(latest_sy)}, mùa gần nhất có dữ liệu nhà vô địch).')
    else:
        text += f' Đó cũng là mùa gần nhất có dữ liệu nhà vô địch ({season_label(latest_sy)}).'
    if club and not (groups or category):
        supers = [t for t in data['titles'] if t['club'] == club[1] and t['category'] == 'supercup' and t['end'] > last['end']]
        if supers:
            s_last = max(supers, key=lambda t: t['end'])
            text += f' Sau đó CLB còn giành {s_last["name"]} {s_last["season"]}.'
    return {'answer': text + '\n\n' + NOTE, 'rows': [{'name': f"{t['name']} {t['season']}"} for t in together],
            'edges': [], 'tool': 'latest_title', 'args': {'club': club and club[0], 'person': person and person[0]}}


def answer_trebles(graph, data, q, club=None, limit=15):
    """Seasons with three or more major trophies (two for "cú đúp")."""
    names, _ = _names(graph)
    need = 2 if re.search(r'cu an hai|cu dup|\bdouble\b|\ban hai\b', q) else 4 if re.search(r'cu an bon|an bon', q) else 3
    seasons = {}
    for t in data['titles']:
        if t['category'] in MAJOR and (not club or t['club'] == club[1]):
            seasons.setdefault((t['club'], t['sy']), []).append(t)
    if not club:  # the English game unless the question names another competition
        seasons = {k: v for k, v in seasons.items() if (data['clubs'].get(k[0]) or {}).get('league') == 'ENG1'}
    hits = sorted(((k, v) for k, v in seasons.items() if len(v) >= need), key=lambda kv: -kv[0][1])
    word = {2: 'cú đúp', 3: 'cú ăn ba', 4: 'cú ăn bốn'}[need]
    if not hits:
        return {'answer': f'Mình chưa tìm thấy mùa nào {"**" + club[0] + "** " if club else ""}giành từ {need} danh hiệu lớn trở lên '
                          f'({word}) trong dữ liệu.\n\n' + NOTE, 'rows': [], 'edges': [], 'tool': 'trebles', 'args': {}}
    lines = []
    for (c, sy), ts in hits[:limit]:
        groups_ = {t['category'] for t in ts}
        classic = {'league', 'cup', 'continental'} <= groups_ and any(t['group'] == 'UCL' for t in ts)
        coach = next((person_name(names, t['coach'], t['coach_name']) for t in ts if t['coach']), None)
        lines.append(f'- **{season_label(sy)}**' + ('' if club else f' – **{club_name(data, names, c)}**') + ': '
                     + ', '.join(t['name'] + ('' if '–' in t['season'] else f' {t["season"]}') for t in sorted(ts, key=lambda t: t['end']))
                     + (f' (HLV {coach})' if coach else '') + (' – **ăn ba lịch sử: VĐQG, cúp quốc gia và C1**' if classic else ''))
    head = (f'**{club[0]}** có **{len(hits)} mùa** giành từ {need} danh hiệu lớn trở lên ({word}, không tính siêu cúp):'
            if club else f'Các mùa CLB Anh giành từ {need} danh hiệu lớn trở lên ({word}, không tính siêu cúp), gần nhất trước:')
    return {'answer': head + '\n' + '\n'.join(lines) + '\n\n' + NOTE, 'rows': [{'name': season_label(k[1]), 'count': len(v)} for k, v in hits],
            'edges': [], 'tool': 'trebles', 'args': {'club': club and club[0], 'need': need}}


def best_seasons(graph, data, club, club_qid, q, limit=5):
    names, _ = _names(graph)
    seasons = {}
    for t in data['titles']:
        if t['club'] == club_qid and t['category'] in MAJOR:
            seasons.setdefault(t['sy'], []).append(t)
    top = sorted(seasons.items(), key=lambda kv: (-len(kv[1]), -kv[0]))[:limit]
    lines = [f'{i + 1}. **{season_label(sy)}**: {len(ts)} danh hiệu (' + ', '.join(
        t['name'] + ('' if '–' in t['season'] else f' {t["season"]}') for t in sorted(ts, key=lambda t: t['end'])) + ')'
        for i, (sy, ts) in enumerate(top)]
    return {'answer': f'Những mùa **{club}** giành nhiều danh hiệu lớn nhất (không tính siêu cúp):\n' + '\n'.join(lines) + '\n\n' + NOTE,
            'rows': [{'name': season_label(sy), 'count': len(ts)} for sy, ts in top], 'edges': [], 'tool': 'best_seasons',
            'args': {'club': club}}


def compare_clubs(graph, data, clubs, q, years):
    groups, category, label = competition(q)
    what = label or 'danh hiệu lớn (không tính siêu cúp)'
    rows = []
    for name, qid in clubs[:2]:
        titles = [t for t in data['titles'] if t['club'] == qid and keep(t, groups, category, years, major_only=True)]
        rows.append({'name': name, 'count': len(titles), 'titles': titles})
    a, b = rows
    lines = [f'- **{r["name"]}**: **{r["count"]}** lần' + (f' ({breakdown(r["titles"])})' if not label and r['titles'] else '') for r in rows]
    verdict = ('Hai CLB **bằng nhau**.' if a['count'] == b['count'] else
               f'**{max(rows, key=lambda r: r["count"])["name"]}** nhiều hơn **{abs(a["count"] - b["count"])}** lần.')
    return {'answer': f'Số lần vô địch **{what}**:\n' + '\n'.join(lines) + '\n\n' + verdict + '\n\n' + NOTE,
            'rows': [{'name': r['name'], 'count': r['count']} for r in rows], 'edges': [], 'tool': 'compare_clubs',
            'args': {'competition': label}}


def current_coach(graph, data, club, club_qid):
    names, _ = _names(graph)
    rows = sorted(data['by_club'].get(club_qid, []), key=lambda t: t['start'])
    if not rows:
        return None
    last = rows[-1]
    who = person_name(names, last['person'], last['person_name'])
    role = ' (tạm quyền)' if is_caretaker(last) else ''
    if last.get('open'):
        text = (f'Theo danh sách HLV lấy ngày **{data.get("fetched", "")}**, HLV trưởng hiện tại của **{club}** là **{who}**{role}, '
                f'dẫn dắt từ {_ym(last["start"])}.')
    else:
        text = (f'Theo danh sách HLV lấy ngày **{data.get("fetched", "")}**, HLV trưởng gần nhất của **{club}** là **{who}**{role} '
                f'({_ym(last["start"])} – {_ym(last["end"])}); dữ liệu chưa ghi nhận người kế nhiệm.')
    previous = [t for t in rows[:-1] if not is_caretaker(t)][-3:]
    if previous:
        text += ' Trước đó: ' + ', '.join(f'{person_name(names, t["person"], t["person_name"])} ({_ym(t["start"])} – {_ym(t["end"])})'
                                         for t in reversed(previous)) + '.'
    text += '\n\n_Thông tin hiện tại chỉ đúng đến ngày lấy dữ liệu; cần dựng lại dữ liệu để cập nhật thay đổi mới hơn._'
    return {'answer': text, 'rows': [{'name': who}], 'edges': [(who, 'HEAD_COACH_OF', club)] if who in names.values() else [],
            'tool': 'current_coach', 'args': {'club': club}}


def tenure_count(graph, data, club, club_qid, q, years, after=None):
    names, _ = _names(graph)
    rows = sorted((t for t in data['by_club'].get(club_qid, []) if t['end'] - t['start'] >= 0.01), key=lambda t: t['start'])
    since = ''
    if after:
        own = [t for t in rows if t['person'] == after[1]]
        if not own:
            return {'answer': f'Dữ liệu không ghi nhận **{after[0]}** là HLV trưởng của **{club}**.', 'rows': [], 'edges': [],
                    'tool': 'coach_count', 'args': {'club': club}}
        cut = max(t['end'] for t in own)
        rows = [t for t in rows if t['start'] >= cut - 0.01 and t['person'] != after[1]]
        since = f' kể từ khi **{after[0]}** rời đi ({_ym(cut)})'
    elif years:
        first, last = years[:2]
        rows = [t for t in rows if (not first or t['start'] >= first) and (not last or t['start'] < last + 1)]
        since = f' từ năm {first}' if first and not last else f' giai đoạn {first or ""}–{last or ""}'
    people = list(dict.fromkeys(person_name(names, t['person'], t['person_name']) for t in rows))
    permanent = list(dict.fromkeys(person_name(names, t['person'], t['person_name']) for t in rows if not is_caretaker(t)))
    text = (f'**{club}** đã có **{len(people)} HLV trưởng**{since} (tính cả HLV tạm quyền), trong đó **{len(permanent)} HLV chính thức**.'
            + ('\n\nTheo thứ tự: ' + '; '.join(f'{person_name(names, t["person"], t["person_name"])}'
                                              + (' (tạm quyền)' if is_caretaker(t) else '')
                                              + f' {_ym(t["start"])} – {"nay" if t.get("open") else _ym(t["end"])}' for t in rows[-25:]) + '.'
               + (f' (Danh sách chỉ hiện 25 nhiệm kỳ gần nhất; còn {len(rows) - 25} nhiệm kỳ trước đó.)' if len(rows) > 25 else '')
               if rows else ''))
    return {'answer': text + '\n\n' + NOTE, 'rows': [{'name': n} for n in people], 'edges': [],
            'tool': 'coach_count', 'args': {'club': club}}


def head_coach_check(graph, club, people_names):
    """Names among `people_names` (coaches of `club` read in the news) that the club's head-coach list does not
    contain, or None when there is no list for the club. Used to flag extraction errors such as "MU sacked Gary
    Neville" (he coached Valencia, not United)."""
    data = load()
    if data is None:
        return None
    names, qids = _names(graph)
    club_qid = qids.get(club)
    listed = data['by_club'].get(club_qid) if club_qid else None
    if not listed or len(listed) < 5:
        return None
    known = {t['person'] for t in listed} | {fold(t['person_name']) for t in listed}
    return [n for n in people_names if qids.get(n) not in known and fold(n) not in known]


def _ym(x):
    year = int(x)
    return f'{min(12, int((x - year) * 12 + 1e-6) + 1):02d}/{year}'


def _dur(years):
    if years < 1:
        return f'{max(1, round(years * 12))} tháng'
    return f'{years:.1f} năm'.replace('.', ',')


# --- routing ---------------------------------------------------------------------------------------------------

FUTURE = re.compile(r'\bse\b|mua toi|mua sau|nam toi|nam sau|du doan|du bao|kha nang|co the vo dich|ai co co hoi')


def requested(question):
    q = fold(question)
    if FUTURE.search(q):
        return False  # predictions are not in any data: the scope check answers them

    named = any(re.search(cue, q) for _, cue in COMPETITION_CUES)
    # A competition named without "vô địch" is about winning it only when no other relation is asked
    # ("Kane chơi ở Ngoại hạng Anh cho CLB nào" is a career question).
    other = re.search(r'choi|thi dau|khoac ao|chuyen|cho muon|dan dat|huan luyen|dong doi|ghi ban|tham du|tham gia', q)
    return bool(HONOURS.search(q) or TREBLE.search(q)
                or (named and not other and re.search(r'gianh|doat|nhieu|lan|nao|ai\b|bao nhieu|\d{4}', q))
                or (TENURE.search(q) and (COACH_WORD.search(q) or 'dan dat' in q))
                or (COUNT_COACH.search(q) and HISTORY.search(q))
                or current_coach_question(question))


def current_coach_question(question):
    """"HLV hiện tại của MU là ai?": the head-coach lists are dated, so this one present-tense question has an answer."""
    q = fold(question)
    return bool(CURRENT.search(q) and COACH_WORD.search(q) and not re.search(r'cau thu|doi hinh|ty so|lich dau|phong do|chuyen nhuong', q))


def execute(client, graph, question, params, years=None):
    """Answer an honours or tenure question, or None when it is not one (the usual pipeline continues)."""
    data = load()
    q = fold(question)
    if data is None or not requested(question):
        return None
    names, qids = _names(graph)
    years = season_years(q, years)
    types = {}
    for key, name in (params or {}).items():
        rows = graph.run('MATCH (n:FootballEntity {canonical_name:$n}) RETURN labels(n) AS l, n.qid AS qid LIMIT 1', {'n': name})
        if rows:
            types[key] = ('Club' if 'Club' in rows[0]['l'] else 'Person', rows[0]['qid'], rows[0]['l'])
    people = [(params[k], v[1], v[2]) for k, v in types.items() if v[0] == 'Person' and v[1]]
    clubs = [(params[k], v[1]) for k, v in types.items() if v[0] == 'Club' and v[1]]
    honours = bool(HONOURS.search(q)) or not (TENURE.search(q) or COUNT_COACH.search(q) or CURRENT.search(q))
    tool = None
    person = (people[0][0], people[0][1]) if people else None
    if clubs and CURRENT.search(q) and COACH_WORD.search(q) and not HONOURS.search(q):
        tool = current_coach(graph, data, clubs[0][0], clubs[0][1])
    elif clubs and COUNT_COACH.search(q) and not HONOURS.search(q):
        after = person if person and re.search(r'\bsau\b|ke tu khi|tu khi', q) else None
        tool = tenure_count(graph, data, clubs[0][0], clubs[0][1], q, years, after)
    elif not honours:  # tenure questions
        if clubs:
            tool = answer_tenures(graph, data, clubs[0][0], clubs[0][1], q, years, person)
        elif people:
            r = [t for t in data['tenures'] if t['person'] == people[0][1]]
            if r:
                total = sum(t['end'] - t['start'] for t in r)
                lines = [f'- **{club_name(data, names, t["club"])}**: {_dur(t["end"] - t["start"])} ({_ym(t["start"])} – '
                         f'{"nay" if t.get("open") else _ym(t["end"])})' for t in sorted(r, key=lambda t: t['start'])]
                tool = {'answer': f'**{people[0][0]}** làm HLV trưởng tổng cộng khoảng **{_dur(total)}**:\n' + '\n'.join(lines) + '\n\n' + NOTE,
                        'rows': [], 'edges': [(people[0][0], 'HEAD_COACH_OF', club_name(data, names, t['club'])) for t in r if t['club'] in names],
                        'tool': 'coach_tenures', 'args': {'person': people[0][0]}}
        if tool is None:
            return None
    elif TREBLE.search(q):
        tool = answer_trebles(graph, data, q, clubs[0] if clubs else None)
    elif LAST.search(q) and (clubs or people or competition(q)[0] or competition(q)[1]):
        tool = answer_last(graph, data, q, clubs[0] if clubs else None, person if not clubs else None)
    elif clubs and BEST_SEASON.search(q):
        tool = best_seasons(graph, data, clubs[0][0], clubs[0][1], q)
    elif len(clubs) >= 2:
        tool = compare_clubs(graph, data, clubs, q, years)
    elif clubs and not people and COACH_WORD.search(q) and (MOST.search(q) or RATE.search(q)):
        tool = rank_club_coaches(graph, data, clubs[0][0], clubs[0][1], q, years, by_rate=bool(RATE.search(q)))
    elif clubs and not people and PLAYER_WORD.search(q) and MOST.search(q):
        tool = rank_club_players(graph, data, clubs[0][0], clubs[0][1], q, years)
    elif len(people) >= 2 and not clubs:
        tool = compare_coaches(graph, data, [(p[0], p[1]) for p in people[:2]], q, years)
    elif people and clubs:
        tool = answer_at_club(graph, data, clubs[0][0], clubs[0][1], people[0][0], people[0][1], q, years)
    elif people:
        name, qid, labels = people[0]
        has_tenure = any(t['person'] == qid for t in data['tenures'])
        if PLAYER_CUE.search(q) and not COACH_CUE.search(q):
            tool = answer_player(graph, data, name, qid, q, years)
        elif COACH_CUE.search(q) or not ('Player' in labels or not has_tenure):
            tool = answer_coach(graph, data, name, qid, q, years) or answer_player(graph, data, name, qid, q, years)
        else:
            # Someone who both played and coached, asked without saying which (Rooney, Guardiola): both careers.
            as_player = answer_player(graph, data, name, qid, q, years)
            as_coach = answer_coach(graph, data, name, qid, q, years) if has_tenure else None
            if as_coach and as_player['rows']:
                strip = lambda text: text.replace('\n\n' + NOTE, '')
                tool = {**as_coach, 'answer': '**Khi làm HLV**\n\n' + strip(as_coach['answer']) + '\n\n**Khi là cầu thủ**\n\n'
                        + as_player['answer'] + '\n\n' + NOTE, 'rows': as_coach['rows'] + as_player['rows'],
                        'edges': as_coach['edges'] + as_player['edges'], 'tool': 'person_titles'}
            else:
                tool = as_coach if as_coach and as_coach['rows'] else as_player
    elif clubs:
        tool = answer_club(graph, data, clubs[0][0], clubs[0][1], q, years)
    else:
        groups, category, _ = competition(q)
        if years and (groups or category) and not MOST.search(q):
            tool = answer_winner(graph, data, q, years)
        elif COACH_WORD.search(q) and (RATE.search(q) or MOST.search(q)):
            tool = rank_coaches(graph, data, q, years, by_rate=bool(RATE.search(q)))
        elif PLAYER_WORD.search(q) and MOST.search(q):
            tool = rank_players(graph, data, q, years)
        elif (CLUB_WORD.search(q) or re.search(r'\bai\b|doi nao', q)) and MOST.search(q):
            tool = rank_clubs(graph, data, q, years)
        elif client is not None:
            tool = choose(client, graph, data, question, q, years)
    if tool is None:
        return {'ok': False, 'stage': 'honours', 'route': 'honours', 'message':
                'Mình hiểu đây là câu hỏi về danh hiệu nhưng chưa xác định được đối tượng. Bạn có thể hỏi, ví dụ: '
                '“Tỷ lệ vô địch của Pep Guardiola là bao nhiêu?”, “CLB nào vô địch Ngoại hạng Anh nhiều nhất?”, '
                '“HLV nào có tỷ lệ vô địch cao nhất?” hoặc “Ai vô địch Ngoại hạng Anh mùa 2015-16?”.'}
    return {'ok': True, 'route': 'honours', 'answer_mode': 'computed', **tool, 'answer': markdown_lists(tool['answer'])}


BULLET = re.compile(r'^- ')


def markdown_lists(text):
    """The web page renders a block as a bullet list only when every line of it is "- …" (a numbered list
    instead keeps its heading line in the same block): bullet runs get a blank line before and after."""
    out = []
    for line in text.split('\n'):
        if out and out[-1].strip() and line.strip() and bool(BULLET.match(line)) != bool(BULLET.match(out[-1])):
            out.append('')
        out.append(line)
    return '\n'.join(out)


TOOLS = {'rank_coaches_rate': 'xếp hạng HLV theo tỷ lệ vô địch', 'rank_coaches_titles': 'xếp hạng HLV theo số danh hiệu',
         'rank_clubs': 'xếp hạng CLB theo số lần vô địch', 'rank_players': 'xếp hạng cầu thủ theo số danh hiệu',
         'season_winner': 'đội vô địch một giải trong một mùa', 'unsupported': 'không thuộc các loại trên'}


def choose(client, graph, data, question, q, years):
    """The model classifies a paraphrase that the patterns missed; the computation stays in code."""
    prompt = ('Classify the football question into one tool. Return JSON {"tool": "<name>"} only.\n'
              + '\n'.join(f'{k}: {v}' for k, v in TOOLS.items()))
    try:
        r = client.complete([{'role': 'system', 'content': prompt}, {'role': 'user', 'content': question}],
                            schema={'type': 'object', 'required': ['tool'], 'additionalProperties': False,
                                    'properties': {'tool': {'type': 'string', 'enum': sorted(TOOLS)}}}, temperature=0)
        name = json.loads(r['content'])['tool']
    except Exception:
        return None
    if name == 'rank_coaches_rate':
        return rank_coaches(graph, data, q, years, by_rate=True)
    if name == 'rank_coaches_titles':
        return rank_coaches(graph, data, q, years, by_rate=False)
    if name == 'rank_clubs':
        return rank_clubs(graph, data, q, years)
    if name == 'rank_players':
        return rank_players(graph, data, q, years)
    if name == 'season_winner':
        return answer_winner(graph, data, q, years)
    return None
