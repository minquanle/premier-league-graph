"""Club honours and head-coach tenures from Wikidata, for questions such as "tỷ lệ vô địch của HLV X".

The news graph holds who played for or managed which club, not who won what. This module adds two tables:
- titles: the winner (P1346) of every season (P3450) of a fixed list of major competitions;
- tenures: head-coach periods (P6087 with start/end dates) of every person in the graph, without assistant,
  youth or other non-head roles and without national teams.

A title is credited to the coach in charge of the winning club when the season ended (the final, or the last
round of a league). `python -m player_graph.honours` refreshes data/cache/honours.json; the chatbot only reads it.
"""
from __future__ import annotations

import json
import re
import time
from datetime import date

import requests

from .common import DATA, read_jsonl

OUT = DATA / "cache/honours.json"
SPARQL = "https://query.wikidata.org/sparql"
HEADERS = {"User-Agent": "PlayerGraphStudentProject/0.3 (university course project)"}

# qid: (group, category, Vietnamese name). Items of one group are one title per year (the Premier League and the
# old First Division are both "vô địch Anh"). Categories: league, cup, league_cup, continental, world, supercup.
COMPETITIONS = {
    "Q9448": ("ENG1", "league", "Ngoại hạng Anh"),
    # The English top flight before the Premier League (1992); the same items later name the second tier.
    "Q754839": ("ENG1OLD", "league", "Hạng Nhất Anh (trước 1992)"),
    "Q213347": ("ENG1OLD", "league", "Hạng Nhất Anh (trước 1992)"),  # season items of the whole Football League
    "Q324867": ("ESP1", "league", "La Liga"),
    "Q15804": ("ITA1", "league", "Serie A"),
    "Q82595": ("GER1", "league", "Bundesliga"),
    "Q15805431": ("GER1", "league", "Bundesliga"),            # German championship, before 1963
    "Q13394": ("FRA1", "league", "Ligue 1"),
    "Q167541": ("NED1", "league", "Eredivisie"),
    "Q182994": ("POR1", "league", "Primeira Liga"),
    "Q14377162": ("SCO1", "league", "VĐQG Scotland"),
    "Q187304": ("SCO1", "league", "VĐQG Scotland"),
    "Q843012": ("SCO1", "league", "VĐQG Scotland"),
    "Q2261276": ("SCO1", "league", "VĐQG Scotland"),
    "Q485568": ("TUR1", "league", "VĐQG Thổ Nhĩ Kỳ"),
    "Q182165": ("RUS1", "league", "VĐQG Nga"),
    "Q206073": ("UKR1", "league", "VĐQG Ukraine"),
    "Q216022": ("BEL1", "league", "VĐQG Bỉ"),
    "Q235114": ("GRE1", "league", "VĐQG Hy Lạp"),
    "Q219592": ("AUT1", "league", "VĐQG Áo"),
    "Q255633": ("KSA1", "league", "VĐQG Ả Rập Xê Út"),
    "Q206813": ("BRA1", "league", "VĐQG Brazil"),
    "Q11151": ("FACUP", "cup", "FA Cup"),
    "Q11152": ("EFLCUP", "league_cup", "Cúp Liên đoàn Anh"),
    "Q483794": ("ESPCUP", "cup", "Cúp Nhà vua Tây Ban Nha"),
    "Q169918": ("ITACUP", "cup", "Coppa Italia"),
    "Q150880": ("GERCUP", "cup", "DFB-Pokal"),
    "Q212412": ("FRACUP", "cup", "Cúp Quốc gia Pháp"),
    "Q476539": ("FRALCUP", "league_cup", "Cúp Liên đoàn Pháp"),
    "Q216858": ("NEDCUP", "cup", "Cúp Quốc gia Hà Lan"),
    "Q29224": ("PORCUP", "cup", "Cúp Quốc gia Bồ Đào Nha"),
    "Q308822": ("SCOCUP", "cup", "Cúp Quốc gia Scotland"),
    "Q864672": ("SCOLCUP", "league_cup", "Cúp Liên đoàn Scotland"),
    "Q752145": ("TURCUP", "cup", "Cúp Quốc gia Thổ Nhĩ Kỳ"),
    "Q18756": ("UCL", "continental", "Champions League"),
    "Q715496": ("UEL", "continental", "Europa League"),       # UEFA Cup, before 2009
    "Q18760": ("UEL", "continental", "Europa League"),
    "Q59365764": ("UECL", "continental", "Conference League"),
    "Q40241": ("CWC", "continental", "Cúp C2 châu Âu"),
    "Q223366": ("FCWC", "world", "FIFA Club World Cup"),
    "Q182473": ("FCWC", "world", "Cúp Liên lục địa"),         # Intercontinental Cup, the Club World Cup's predecessor
    "Q484028": ("USC", "supercup", "Siêu cúp châu Âu"),
    "Q189188": ("ENGSC", "supercup", "Siêu cúp Anh"),
    "Q485997": ("ESPSC", "supercup", "Siêu cúp Tây Ban Nha"),
    "Q19618": ("ITASC", "supercup", "Siêu cúp Italy"),
    "Q653544": ("FRASC", "supercup", "Siêu cúp Pháp"),
    "Q1127062": ("PORSC", "supercup", "Siêu cúp Bồ Đào Nha"),
}
ASSISTANT = re.compile(r"assistant|youth|under-|u-?\d\d|reserve|goalkeep|fitness|physical|technical director|"
                       r"sporting director|analyst|scout|director of football|academy|first-team coach", re.I)
WOMEN = re.compile(r"W\.?F\.?C\.?$|\bwomen|ladies|f[ée]minin|femenino|femminile|frauen|\bdames\b", re.I)


def _sparql(query, retries=4):
    for attempt in range(retries):
        try:
            r = requests.post(SPARQL, data={"query": query, "format": "json"}, headers=HEADERS, timeout=180)
            if r.status_code == 200:
                return r.json()["results"]["bindings"]
        except requests.RequestException:
            pass
        time.sleep(5 * (attempt + 1))
    raise RuntimeError("Wikidata SPARQL failed")


def _qid(b, key):
    return b[key]["value"].rsplit("/", 1)[-1] if key in b else None


def _fraction(value):
    """'2004-05-16T00:00:00Z' -> 2004.37 (year plus elapsed months, as in derived.py)."""
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", value or "")
    return int(m.group(1)) + (int(m.group(2)) - 1) / 12 + (int(m.group(3)) - 1) / 365 if m else None


def season_end(label, end=None, point=None):
    """End of a season as a fractional year: its end date, else its date, else from the label."""
    for value in (end, point):
        if _fraction(value):
            return _fraction(value)
    m = re.search(r"(\d{4})\s*[–\-/]\s*(\d{2,4})\b", label or "")
    if m:
        first, second = int(m.group(1)), m.group(2)
        year = int(second) if len(second) == 4 else first // 100 * 100 + int(second) + (100 if int(second) < first % 100 else 0)
        return year + 4.5 / 12  # mid-May
    m = re.search(r"\b(1[89]\d{2}|20\d{2})\b", label or "")
    return int(m.group(1)) + 11 / 12 if m else None


def season_year(label, end):
    """Year in which the season ends: 2014–15 -> 2015 even for a League Cup final played in March 2015."""
    m = re.search(r"(\d{4})\s*[–\-/]\s*(\d{2,4})\b", label or "")
    if m:
        first, second = int(m.group(1)), m.group(2)
        return int(second) if len(second) == 4 else first // 100 * 100 + int(second) + (100 if int(second) < first % 100 else 0)
    m = re.search(r"\b(1[89]\d{2}|20\d{2})\b", label or "")
    return int(m.group(1)) if m else int(end)


def season_name(label, end):
    m = re.search(r"\d{4}\s*[–\-/]\s*\d{2,4}|\b\d{4}\b", label or "")
    return m.group(0).replace(" ", "").replace("-", "–") if m else str(int(end))


def fetch_titles():
    values = " ".join("wd:" + q for q in COMPETITIONS)
    rows = _sparql("""SELECT ?season ?seasonLabel ?comp ?winner ?winnerLabel ?end ?point WHERE {
        VALUES ?comp { %s }
        ?season wdt:P3450 ?comp ; p:P1346 ?st . ?st ps:P1346 ?winner .
        FILTER NOT EXISTS { ?st pq:P642 ?of } FILTER NOT EXISTS { ?st pq:P1352 ?rank FILTER(?rank != 1) }
        FILTER NOT EXISTS { ?st pq:P2501 ?result FILTER(?result != wd:Q852061) }  # runner-up / third place listed too
        OPTIONAL { ?season wdt:P582 ?end } OPTIONAL { ?season wdt:P585 ?point }
        SERVICE wikibase:label { bd:serviceParam wikibase:language "en". } }""" % values)
    best = {}
    for b in rows:
        comp, winner = _qid(b, "comp"), _qid(b, "winner")
        label = b.get("seasonLabel", {}).get("value", "")
        end = season_end(label, b.get("end", {}).get("value"), b.get("point", {}).get("value"))
        winner_name = b.get("winnerLabel", {}).get("value", "")
        # Some season items also list the women's champion; every competition here is a men's one.
        if not end or not winner or end > date.today().year + 1 or WOMEN.search(winner_name):
            continue
        group, category, name = COMPETITIONS[comp]
        if group == "ENG1OLD" and end > 1992.6:
            continue  # after 1992 the First Division / Football League champion is a second-tier winner
        year = season_year(label, end)
        key = (group, year)
        # One winner per competition and year; the first competition of a group in COMPETITIONS wins a clash.
        rank = list(COMPETITIONS).index(comp)
        if key not in best or rank < best[key]["rank"]:
            best[key] = {"rank": rank, "competition": comp, "group": group, "category": category, "name": name,
                         "season": season_name(label, end), "year": year, "end": round(end, 3), "club": winner,
                         "club_name": b.get("winnerLabel", {}).get("value", winner)}
    return sorted(({k: v for k, v in t.items() if k != "rank"} for t in best.values()), key=lambda t: (t["group"], t["end"]))


SIDE_TEAM = re.compile(r"reserves|academy|youth|\bU-?\d{2}\b|under-\d{2}|\bB$|\bII$|Castilla|Atl[eè]tic$|Primavera|women|ladies", re.I)
NOT_CLUB = re.compile(r"national|reserve|youth|under-|women|female|futsal|beach", re.I)


def _spells(rows, person_key, club_key):
    """Statements -> spells; one statement may come back once per role or class, so they are merged by key."""
    spells = {}
    for b in rows:
        key = (b[person_key]["value"], b[club_key]["value"], b.get("start", {}).get("value", ""))
        s = spells.setdefault(key, {"person": _qid(b, person_key), "person_name": b.get(person_key + "Label", {}).get("value", ""),
                                    "club": _qid(b, club_key), "club_name": b.get(club_key + "Label", {}).get("value", ""),
                                    "start": _fraction(b.get("start", {}).get("value")),
                                    "end": _fraction(b.get("end", {}).get("value")), "roles": set(), "classes": set()})
        if "roleLabel" in b:
            s["roles"].add(b["roleLabel"]["value"])
        if "instLabel" in b:
            s["classes"].add(b["instLabel"]["value"])
    return [s for s in spells.values() if s["start"] and not any(ASSISTANT.search(r) for r in s["roles"])]


def fetch_tenures(person_qids, club_qids, batch=200):
    """Head-coach spells. The club's own list (P286) is preferred: person-side statements (P6087) hold more
    mistakes (one says Mourinho coached Barcelona in 2013-2016) and gaps (his second Chelsea spell). A club
    without any P286 list falls back on the person-side statements."""
    person_side = []
    for i in range(0, len(person_qids), batch):
        values = " ".join("wd:" + q for q in person_qids[i:i + batch])
        person_side += _spells(_sparql("""SELECT ?p ?pLabel ?team ?teamLabel ?start ?end ?roleLabel ?instLabel WHERE {
            VALUES ?p { %s }
            ?p p:P6087 ?st . ?st ps:P6087 ?team .
            OPTIONAL { ?st pq:P580 ?start } OPTIONAL { ?st pq:P582 ?end }
            OPTIONAL { { ?st pq:P2868 ?role } UNION { ?st pq:P39 ?role } }
            OPTIONAL { ?team wdt:P31 ?inst }
            SERVICE wikibase:label { bd:serviceParam wikibase:language "en". } }""" % values), "p", "team")
        time.sleep(1)
    # Also everyone whose own item says they coached one of the clubs (caretakers such as Di Matteo at Chelsea
    # in 2012 are often missing from the club's list and from the graph).
    for i in range(0, len(club_qids), batch):
        values = " ".join("wd:" + q for q in club_qids[i:i + batch])
        person_side += _spells(_sparql("""SELECT ?p ?pLabel ?team ?teamLabel ?start ?end ?roleLabel ?instLabel WHERE {
            VALUES ?team { %s }
            ?p p:P6087 ?st . ?st ps:P6087 ?team .
            OPTIONAL { ?st pq:P580 ?start } OPTIONAL { ?st pq:P582 ?end }
            OPTIONAL { { ?st pq:P2868 ?role } UNION { ?st pq:P39 ?role } }
            OPTIONAL { ?team wdt:P31 ?inst }
            SERVICE wikibase:label { bd:serviceParam wikibase:language "en". } }""" % values), "p", "team")
        time.sleep(1)
    unique = {}
    for s in person_side:
        key = (s["person"], s["club"], s["start"])
        if key in unique:
            unique[key]["roles"] |= s["roles"]
            unique[key]["classes"] |= s["classes"]
        else:
            unique[key] = s
    person_side = [s for s in unique.values() if not any(NOT_CLUB.search(c) for c in s["classes"])
                   and not any(ASSISTANT.search(r) for r in s["roles"])]
    clubs = sorted(set(club_qids) | {s["club"] for s in person_side})
    club_side = []
    for i in range(0, len(clubs), batch):
        values = " ".join("wd:" + q for q in clubs[i:i + batch])
        club_side += _spells(_sparql("""SELECT ?p ?pLabel ?team ?teamLabel ?start ?end ?roleLabel WHERE {
            VALUES ?team { %s }
            ?team p:P286 ?st . ?st ps:P286 ?p .
            OPTIONAL { ?st pq:P580 ?start } OPTIONAL { ?st pq:P582 ?end }
            OPTIONAL { { ?st pq:P2868 ?role } UNION { ?st pq:P39 ?role } }
            SERVICE wikibase:label { bd:serviceParam wikibase:language "en". } }""" % values), "p", "team")
        time.sleep(1)
    for s in club_side:
        s["source"] = "P286"
    by_club = {}
    for s in club_side:
        by_club.setdefault(s["club"], []).append(s)

    def overlap(a, b):
        return min(a["end"] or a["start"] + 1, b["end"] or b["start"] + 1) - max(a["start"], b["start"])
    kept = []
    for s in person_side:
        listed = by_club.get(s["club"], [])
        # Already on the club's list, or contradicted by it (another head coach at the same time): dropped.
        if any(o["person"] == s["person"] and overlap(o, s) > -0.5 for o in listed):
            continue
        if any(o["person"] != s["person"] and overlap(o, s) > 0.25 for o in listed):
            continue
        kept.append({**s, "source": "P6087"})
    # Reserve, academy and youth sides are not first-team head-coach jobs (club-side lists include them too).
    spells = [s for s in club_side + kept if not SIDE_TEAM.search(s["club_name"])]
    for s in spells:
        s["roles"], s["classes"] = sorted(s["roles"]), sorted(s["classes"])
    return close_open_ends(spells)


def close_open_ends(spells):
    """A spell without an end lasts until the club's next coach starts; the latest one is still running."""
    today = date.today().year + (date.today().month - 1) / 12
    by_club = {}
    for s in spells:
        by_club.setdefault(s["club"], []).append(s)
    for rows in by_club.values():
        rows.sort(key=lambda s: s["start"])
        for i, s in enumerate(rows):
            if s["end"] is None:
                later = [r["start"] for r in rows[i + 1:] if r["start"] > s["start"] and r["person"] != s["person"]]
                s["end"] = later[0] if later else today
                s["open"] = not later
    return spells


LEAGUE_OF_COUNTRY = {"Q29": "ESP1", "Q38": "ITA1", "Q183": "GER1", "Q142": "FRA1", "Q55": "NED1", "Q45": "POR1",
                     "Q43": "TUR1", "Q159": "RUS1", "Q212": "UKR1", "Q31": "BEL1", "Q41": "GRE1", "Q40": "AUT1",
                     "Q851": "KSA1", "Q155": "BRA1", "Q22": "SCO1", "Q21": "ENG1", "Q25": "ENG1"}
SCOTTISH = re.compile(r"scottish|scotland", re.I)


def fetch_clubs(club_qids, batch=200):
    """{club: {name, league}}: the national top league a club plays in, from its country (P17). British clubs
    (country United Kingdom) are Scottish when their league (P118) or location says so, else English."""
    clubs = {}
    for i in range(0, len(club_qids), batch):
        values = " ".join("wd:" + q for q in club_qids[i:i + batch])
        for b in _sparql("""SELECT ?c ?cLabel ?country ?leagueLabel ?placeLabel WHERE { VALUES ?c { %s }
                OPTIONAL { ?c wdt:P17 ?country } OPTIONAL { ?c wdt:P118 ?league }
                OPTIONAL { ?c wdt:P131 ?place }
                SERVICE wikibase:label { bd:serviceParam wikibase:language "en". } }""" % values):
            c = clubs.setdefault(_qid(b, "c"), {"name": b.get("cLabel", {}).get("value", ""), "league": None, "hints": ""})
            country = _qid(b, "country")
            c["hints"] += " " + b.get("leagueLabel", {}).get("value", "") + " " + b.get("placeLabel", {}).get("value", "")
            if country == "Q145":
                c["league"] = c["league"] or "ENG1"
            elif country in LEAGUE_OF_COUNTRY:
                c["league"] = LEAGUE_OF_COUNTRY[country]
        time.sleep(1)
    for c in clubs.values():
        if c["league"] == "ENG1" and SCOTTISH.search(c.pop("hints")):
            c["league"] = "SCO1"
        c.pop("hints", None)
    return clubs


# Wikipedia keeps complete, dated manager lists for these clubs (Wikidata misses Docherty, Atkinson, Sexton at
# Manchester United, Di Matteo at Chelsea, Houllier at Liverpool...). For them the list replaces Wikidata's.
MANAGER_PAGES = {
    "Q18656": "List_of_Manchester_United_F.C._managers",
    "Q1130849": "List_of_Liverpool_F.C._managers",
    "Q9616": "List_of_Chelsea_F.C._managers",
    "Q9617": "List_of_Arsenal_F.C._managers",
    "Q50602": "List_of_Manchester_City_F.C._managers",
    "Q18741": "List_of_Tottenham_Hotspur_F.C._managers",
}
WIKIPEDIA = "https://en.wikipedia.org/api/rest_v1/page/html/"


def _fold(text):
    import unicodedata
    text = unicodedata.normalize("NFD", str(text).lower().replace("&", " and "))
    text = re.sub(r"[^a-z0-9 ]", "", "".join(c for c in text if unicodedata.category(c) != "Mn"))
    return " ".join(text.split())


def _wikipedia_tables(title):
    import io
    import pandas as pd
    html = requests.get(WIKIPEDIA + title, headers=HEADERS, timeout=60).text
    # A shared Community Shield is marked by a superscript "&": keep it as text before dropping footnotes.
    html = re.sub(r"<sup[^>]*>\s*&amp;\s*</sup>", " SHARED", html)
    html = re.sub(r"<sup[^>]*>.*?</sup>", "", html, flags=re.S)  # footnote and player-manager markers
    tables = pd.read_html(io.StringIO(html))
    for t in tables:  # two-row headers ("Record / Pld") -> their first row
        if isinstance(t.columns, pd.MultiIndex):
            t.columns = [c[0] for c in t.columns]
    return tables


def _date(text):
    """'10 October 1903' / 'September 1903' / '1889' -> fractional year; 'present' -> None."""
    import pandas as pd
    text = re.sub(r"\[.*?\]", "", str(text)).strip()
    if not text or text.lower() in ("present", "nan", "–", "-"):
        return None
    if re.fullmatch(r"\d{4}", text):
        return float(text)
    try:
        d = pd.to_datetime(text, dayfirst=True)
    except (ValueError, TypeError):
        return None
    return d.year + (d.month - 1) / 12 + (d.day - 1) / 365


def fetch_wikipedia_managers(club, title, people):
    """Dated head-coach spells of one club from its Wikipedia list; `people` maps folded names to Wikidata QIDs."""
    tables = [t for t in _wikipedia_tables(title)
              if any(str(c).startswith(("Manager", "Name")) for c in t.columns) and "From" in t.columns and "To" in t.columns]
    if not tables:
        return []
    table = max(tables, key=len)
    name_col = next(c for c in table.columns if str(c).startswith(("Manager", "Name")))
    spells = []
    # Names standing alone in other rows let a joint spell ("Roy Evans Gérard Houllier") be split in two.
    alone = {_fold(re.sub(r"\s*\(.*?\)|[†‡*§#]", "", str(n)).strip()): re.sub(r"\s*\(.*?\)|[†‡*§#]", "", str(n)).strip()
             for n in table[name_col]}
    for _, row in table.iterrows():
        raw = str(row[name_col])
        role = "caretaker" if re.search(r"caretaker|interim", raw, re.I) else ""
        name = re.sub(r"\s*\((?:caretaker|interim|player-manager|joint)[^)]*\)", "", raw, flags=re.I).strip()
        name = re.sub(r"\s*\(\d\)|[†‡*§#]", "", name).strip()  # "(2)" second spell, footnote symbols
        start, end = _date(row["From"]), _date(row["To"])
        if not start or name.lower() == "nan" or (end and end < start):
            continue
        open_ = end is None and str(row["To"]).strip().lower().startswith("present")
        words = name.split()
        joint = next(([" ".join(words[:i]), " ".join(words[i:])] for i in range(2, len(words) - 1)
                      if _fold(" ".join(words[:i])) in alone and _fold(" ".join(words[i:])) in alone), None)
        for person in joint or [name]:
            qid = people.get(_fold(person))
            spells.append({"person": qid or "wp:" + person, "person_name": person, "club": club, "club_name": "",
                           "start": round(start, 4), "end": round(end, 4) if end else None,
                           "roles": (["joint"] if joint else []) + ([role] if role else []),
                           "classes": [], "source": "Wikipedia", "open": open_})
    return spells


def fetch_community_shield(club_names):
    """FA Community Shield winners from Wikipedia; a shared Shield (drawn, marked '&') counts for both clubs."""
    table = next(t for t in _wikipedia_tables("List_of_FA_Community_Shield_matches")
                 if {"Year", "Winners", "Runners-up", "Score"} <= set(t.columns))
    titles, seen = [], set()
    for _, row in table.iterrows():
        year = re.match(r"\d{4}", str(row["Year"]))
        if not year:
            continue
        year = int(year.group())
        shared = "SHARED" in str(row["Score"])
        for side in ("Winners", "Runners-up") if shared else ("Winners",):
            club = club_names.get(_fold(re.sub(r"[‡†*]", "", str(row[side]))))
            if club and (club, year) not in seen:
                seen.add((club, year))
                titles.append({"competition": "Q189188", "group": "ENGSC", "category": "supercup", "name": "Siêu cúp Anh",
                               "season": str(year) + (" (chia sẻ)" if shared else ""), "year": year,
                               "end": round(year + 7.3 / 12, 3), "club": club, "club_name": str(row[side])})
    return titles


def apply_wikipedia(data):
    """Replace the manager lists of MANAGER_PAGES clubs and the Community Shield winners with Wikipedia's."""
    people = {}
    for e in read_jsonl(DATA / "graph/student_4b_v2/entities.jsonl"):
        if e.get("entity_type") == "Person" and e.get("qid"):
            for n in [e["canonical_name"], *(e.get("aliases") or [])]:
                people.setdefault(_fold(n), e["qid"])
    for t in data["tenures"]:
        if not str(t["person"]).startswith("wp:"):
            people.setdefault(_fold(t["person_name"]), t["person"])
    for club, title in MANAGER_PAGES.items():
        spells = []
        for attempt in range(3):
            try:
                spells = fetch_wikipedia_managers(club, title, people)
                break
            except (ImportError, ValueError, requests.RequestException) as error:
                print("Wikipedia managers failed:", title, type(error).__name__)
                time.sleep(5 * (attempt + 1))
        if len(spells) >= 10:  # a parsed list, not a stray table
            name = next((t["club_name"] for t in data["tenures"] if t["club"] == club), "")
            data["tenures"] = [t for t in data["tenures"] if t["club"] != club] + [{**s, "club_name": name} for s in spells]
            print("Wikipedia managers:", title, len(spells))
        time.sleep(1)
    club_names = {}
    for qid, c in data["clubs"].items():
        if c.get("league") == "ENG1":
            folded = _fold(c["name"])
            club_names[folded] = qid
            club_names[re.sub(r"\b(?:a ?f ?c|f ?c)\b", "", folded).strip()] = qid
    shields = fetch_community_shield(club_names)
    if len(shields) > 50:
        data["titles"] = [t for t in data["titles"] if t["group"] != "ENGSC"] + shields
        print("Wikipedia Community Shield titles:", len(shields))
    data["source"] += "; Wikipedia manager lists and FA Community Shield matches"
    return data


def build():
    run = DATA / "graph/student_4b_v2/entities.jsonl"
    entities = list(read_jsonl(run))
    people = sorted({e["qid"] for e in entities if e.get("entity_type") == "Person" and e.get("qid")})
    clubs = sorted({e["qid"] for e in entities if e.get("entity_type") == "Club" and e.get("qid")})
    titles = fetch_titles()
    # Every club that won something can need its coach list, even outside the graph (Porto, Bayern...).
    data = {"fetched": date.today().isoformat(), "source": "Wikidata P1346/P3450, P286 and P6087",
            "competitions": {q: dict(zip(("group", "category", "name"), v)) for q, v in COMPETITIONS.items()},
            "titles": titles, "tenures": fetch_tenures(people, sorted(set(clubs) | {t["club"] for t in titles}))}
    data["clubs"] = fetch_clubs(sorted({t["club"] for t in data["tenures"]} | {t["club"] for t in titles}))
    apply_wikipedia(data)
    data["tenures"] = close_open_ends(data["tenures"])
    OUT.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return data


if __name__ == "__main__":
    d = build()
    print(len(d["titles"]), "titles,", len(d["tenures"]), "head-coach tenures ->", OUT)
