"""Premier League Graph web app: a chat-first interface over the graph (FastAPI + static frontend).

Run:  .venv/Scripts/python.exe app/web/server.py            (then open http://127.0.0.1:8600)
Needs Neo4j (docker compose up -d). Questions also need the Qwen3-4B endpoint served from Kaggle;
the app keeps looking for it in the background, so it connects on its own once a session is up.

The API reuses the chatbot package unchanged: linking, routing, planning, checks, answers with
evidence, portraits and network measures. Nothing here generates or alters an answer.
"""
import json
import queue
import sys
import threading
import time
from contextlib import asynccontextmanager
from datetime import date, datetime
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from neo4j.exceptions import Neo4jError
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'src'))
from player_graph.chatbot import pipeline, portrait, progress, paths  # noqa: E402
from player_graph.chatbot.backend import KaggleClient  # noqa: E402
from player_graph.chatbot.linking import link  # noqa: E402
from player_graph.chatbot.query import Graph, fold  # noqa: E402
from player_graph.chatbot.conversation import ConversationService  # noqa: E402
from player_graph.chatbot.memory import ConversationNotFound  # noqa: E402

REL_VI = {'PLAYS_FOR': 'thi đấu cho', 'MANAGES': 'dẫn dắt', 'TEAMMATE_OF': 'đồng đội', 'PLAYED_UNDER': 'chơi dưới quyền',
          'TRANSFERRED_TO': 'chuyển đến', 'LOANED_TO': 'cho mượn tới', 'CRITICIZES': 'chỉ trích',
          'CONFLICTS_WITH': 'mâu thuẫn với', 'APPOINTED_MANAGER_OF': 'được bổ nhiệm HLV',
          'DISMISSED_MANAGER': 'sa thải HLV', 'REPRESENTS': 'đại diện cho', 'EXTENDED_CONTRACT_WITH': 'gia hạn với',
          'NEGOTIATES_TO_SIGN': 'đàm phán chiêu mộ', 'RESIGNED_FROM': 'từ chức khỏi', 'TRANSFER_FLOW': 'dòng chuyển nhượng',
          'HEAD_COACH_OF': 'HLV trưởng', 'SQUAD_MEMBER_OF': 'thuộc biên chế'}
# Edges drawn from Wikidata career data (honours answers) are derived, like the teammate network.
DERIVED_EDGES = {*portrait.DERIVED, 'HEAD_COACH_OF', 'SQUAD_MEMBER_OF'}
CHECK_VI = {'V0': 'kế hoạch sai kiểu', 'V1': 'bỏ sót một thực thể trong câu hỏi',
            'V2': 'vai trò không khớp, có thể ngược chiều quan hệ', 'V3': 'câu hỏi nhắc một quan hệ mà kế hoạch không có',
            'V4': 'kế hoạch không trả về kết quả nào', 'V5': 'loại đáp án không khớp với câu hỏi'}
# One example per kind of answer, each checked against graph student_4b_v2 with the live model.
EXAMPLES = ['Các HLV từng huấn luyện Bukayo Saka đã dẫn dắt những CLB nào?',
            'Trong số cầu thủ từng khoác áo Chelsea, ai từng được José Mourinho huấn luyện?',
            'Những ai từng lên tiếng chỉ trích Manchester United?',
            'Có bao nhiêu cầu thủ từng chơi cho cả Arsenal lẫn Chelsea?',
            'Mạng đồng đội chia thành những cộng đồng nào?',
            'Hạt nhân của mạng đồng đội gồm những ai?',
            'Harry Kane và Mohamed Salah nối với nhau qua những ai?']


class State:
    """One graph connection and one model client for the whole process."""

    def __init__(self):
        self.lock = threading.Lock()
        self._graph = None
        self.client = None
        self.model = 'connecting'
        self.model_checked = 0.0
        self.discovering = False
        self._conversations = None

    def conversations(self):
        with self.lock:
            if self._conversations is None:
                self._conversations = ConversationService()
            return self._conversations

    def graph(self):
        with self.lock:
            if self._graph is None:
                self._graph = Graph()
            return self._graph

    def discover(self, wait_minutes=0.15):
        """Look for the Kaggle endpoint without blocking requests; at most one search at a time."""
        with self.lock:
            if self.discovering:
                return
            self.discovering = True
            if self.client is None:
                self.model = 'connecting'

        def run():
            try:
                client = KaggleClient.discover(wait_minutes=wait_minutes)
            except Exception:
                client = None
            with self.lock:
                self.client = client
                self.model = 'ready' if client else 'offline'
                self.model_checked = time.time()
                self.discovering = False
        threading.Thread(target=run, daemon=True).start()

    def lost_model(self):
        with self.lock:
            self.client, self.model, self.model_checked = None, 'offline', time.time()

    def check_model(self):
        """Revalidate a cached connection without blocking the status request."""
        with self.lock:
            if self.discovering or self.client is None:
                return
            client = self.client
            self.discovering, self.model = True, 'connecting'

        def run():
            healthy = client.healthy()
            with self.lock:
                # A concurrent request may already have invalidated this endpoint.
                if self.client is client:
                    self.client = client if healthy else None
                    self.model = 'ready' if healthy else 'offline'
                self.model_checked = time.time()
                self.discovering = False
        threading.Thread(target=run, daemon=True).start()


STATE = State()


@asynccontextmanager
async def lifespan(_app):
    warm_up()
    yield


app = FastAPI(title='Premier League Graph', docs_url=None, redoc_url=None, lifespan=lifespan)


def clean(value):
    """JSON-safe copy of query results (Neo4j dates, tuples, sets)."""
    if isinstance(value, dict):
        return {str(k): clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [clean(v) for v in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    return str(value)


def kind_of(labels):
    return next((k for k in ('Club', 'Coach', 'Agent', 'Player') if k in labels), 'Person')


def graph_payload(graph, edges, focus=()):
    """Nodes (with their kind) and de-duplicated edges for the drawing component."""
    seen, out = set(), []
    for a, rel, b in edges:
        key = (a, rel, b) if rel != 'TEAMMATE_OF' else (min(a, b), rel, max(a, b))
        if key in seen or a == b:
            continue
        seen.add(key)
        out.append({'from': a, 'to': b, 'rel': rel, 'label': REL_VI.get(rel, rel), 'derived': rel in DERIVED_EDGES})
    names = {n for e in out for n in (e['from'], e['to'])} | set(focus)
    kinds = portrait.node_kinds(graph, names) if names else {}
    nodes = [{'id': n, 'kind': kinds.get(n, 'Person'), 'focus': n in focus} for n in sorted(names)]
    return {'nodes': nodes, 'edges': out}


def analysis_report(name):
    for folder in (ROOT / 'reports', ROOT / 'dataset' / 'analysis'):
        path = folder / name
        if path.exists():
            return json.loads(path.read_text(encoding='utf-8'))
    return None


_CACHE = {}
_MEASURES = threading.Lock()


def measures():
    """Teammate network, PageRank, k-cores and Leiden, built once. Concurrent first requests would each
    pull the 80k-row network at the same time and run past the query timeout, so they queue here."""
    with _MEASURES:
        for attempt in range(3):
            try:
                return portrait.network_measures(STATE.graph())
            except Neo4jError:
                # The library's 12 s query limit is tight on a busy laptop (measured 4-13 s for this pull);
                # Neo4j's page cache makes the next try faster.
                if attempt == 2:
                    raise


def cached(key, build):
    if key not in _CACHE:
        _CACHE[key] = build()
    return _CACHE[key]


def graph_summary():
    g = STATE.graph()

    def build():
        nodes = g.run('''MATCH (n:FootballEntity) RETURN count(n) AS nodes, head(collect(n.dataset_id)) AS run,
            count(CASE WHEN n:Club THEN 1 END) AS clubs, count(CASE WHEN n:Player THEN 1 END) AS players,
            count(CASE WHEN n:Coach THEN 1 END) AS coaches, count(CASE WHEN n:Agent THEN 1 END) AS agents''')[0]
        rels = g.run('MATCH (:FootballEntity)-[r]->(:FootballEntity) RETURN type(r) AS relation, count(*) AS n ORDER BY n DESC')
        articles = g.run('''MATCH (a:SourceArticle) RETURN count(a) AS n,
            min(substring(a.published_at, 0, 4)) AS first, max(substring(a.published_at, 0, 4)) AS last''')[0]
        news = [r for r in rels if r['relation'] not in portrait.DERIVED]
        return {'run': nodes['run'], 'nodes': nodes['nodes'],
                'kinds': {k: nodes[k] for k in ('clubs', 'players', 'coaches', 'agents')},
                'news_edges': sum(r['n'] for r in news), 'edges': sum(r['n'] for r in rels),
                'relations': [{'relation': r['relation'], 'label': REL_VI.get(r['relation'], r['relation']), 'n': r['n'],
                               'derived': r['relation'] in portrait.DERIVED} for r in rels],
                'articles': articles['n'], 'years': [articles['first'], articles['last']]}
    return cached('summary', build)


def warm_up():
    STATE.discover()

    def warm():
        try:
            measures()  # Leiden and PageRank take a few seconds once
        except Exception:
            pass
    threading.Thread(target=warm, daemon=True).start()


@app.get('/api/status')
def status():
    with STATE.lock:
        stale = STATE.model == 'offline' and time.time() - STATE.model_checked > 45
        check_ready = STATE.model == 'ready' and time.time() - STATE.model_checked > 30
    if stale:
        STATE.discover()
    elif check_ready:
        STATE.check_model()
    try:
        graph = {'ok': True, **graph_summary()}
    except Exception as error:
        graph = {'ok': False, 'message': 'Chưa kết nối được Neo4j: ' + str(error)[:160]}
    return {'graph': graph, 'model': {'state': STATE.model}, 'examples': EXAMPLES}


@app.post('/api/model/connect')
def connect():
    STATE.discover(wait_minutes=0.3)
    return {'state': STATE.model}


@app.get('/api/names')
def names():
    g = STATE.graph()

    def build():
        rows = g.run('''MATCH (n:FootballEntity) RETURN n.canonical_name AS name, labels(n) AS labels,
            n.aliases AS aliases, COUNT { (n)--(:FootballEntity) } AS degree ORDER BY degree DESC''')
        return [{'name': r['name'], 'kind': kind_of(r['labels']), 'degree': r['degree'],
                 'key': ' '.join(dict.fromkeys(fold(x) for x in [r['name'], *(r['aliases'] or [])]))} for r in rows]
    return cached('names', build)


@app.get('/api/constellation')
def constellation(size: int = 48, links: int = 3):
    """The most central people of the teammate network, each tied to their most central teammates."""
    g = STATE.graph()

    def build():
        m = measures()
        top = sorted(m['pagerank'], key=lambda n: -m['pagerank'][n])[:size]
        chosen, edges = set(top), []
        for node in top:
            mates = sorted((n for n in m['network'].neighbors(node) if n in chosen), key=lambda n: -m['pagerank'][n])
            edges += [(m['names'][node], 'TEAMMATE_OF', m['names'][n]) for n in mates[:links]]
        payload = graph_payload(g, edges)
        rank = {m['names'][n]: i + 1 for i, n in enumerate(top)}
        for node in payload['nodes']:
            node['rank'] = rank.get(node['id'])
        return {**payload, 'size': size, 'people': m['network'].number_of_nodes()}
    return cached(('constellation', size, links), build)


class PathRequest(BaseModel):
    start: str = Field(min_length=1, max_length=200)
    end: str = Field(min_length=1, max_length=200)


@app.get('/api/path/entities')
def path_entities():
    _, names = paths.entity_network(STATE.graph())
    return sorted(set(names.values()))


@app.post('/api/path')
def find_shortest_path(body: PathRequest):
    try:
        g = STATE.graph()
        result = paths.shortest(g, body.start, body.end)
        for step in result['steps']:
            step['label'] = REL_VI.get(step['rel'], step['rel'])
        result['graph'] = graph_payload(g, result['edges'], focus=(result['start'], result['end']))
        result['path_diagram'] = ({'kind': 'entity_path', 'endpoints': [result['start'], result['end']],
                                   'paths': [{'nodes': [row['name'] for row in result['rows']], 'steps': result['steps']}]}
                                  if result['found'] else None)
        return result
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    except Neo4jError as error:
        raise HTTPException(status_code=503, detail='Chưa kết nối được đồ thị. Bạn thử lại sau nhé.') from error


@app.get('/api/overview')
def overview():
    summary = graph_summary()
    sna = analysis_report(f"sna_{summary['run']}.json")
    cores = analysis_report(f"cores_{summary['run']}.json")
    out = {'summary': summary, 'small_world': None, 'communities': [], 'central': {}, 'core': None}
    if sna:
        t = sna['teammate']
        out['small_world'] = t['small_world']
        out['communities'] = [{'name': k, **v} for k, v in t['communities'].items() if isinstance(v, dict) and 'modularity' in v]
        out['central'] = {k: t['central'][k] for k in ('degree', 'pagerank', 'betweenness_sampled_300_sources') if k in t['central']}
    if cores:
        t = cores['teammate']
        out['core'] = {'k_max': t['k_max'], 'main_core': t['main_core'], 'spearman': t.get('core_degree_spearman'),
                       'nuclei': [{'size': n.get('community_size'), 'k': n.get('nucleus_k'), 'nucleus': n.get('nucleus_size'),
                                   'clubs': [c[0] for c in n.get('main_clubs', [])[:2]], 'members': n.get('nucleus_members', [])[:6]}
                                  for n in t.get('leiden_community_nuclei', [])]}
    return clean(out)


@app.get('/api/entity')
def entity(name: str):
    g = STATE.graph()
    measures()
    info = portrait.entity(g, name)
    if not info:
        return JSONResponse({'ok': False, 'message': f'Không có "{name}" trong đồ thị.'}, status_code=404)
    rels = portrait.relations(g, name)
    kinds = portrait.node_kinds(g, {r['other'] for r in rels})
    position = None if info['is_club'] else portrait.social_position(g, name)
    return clean({
        'ok': True, 'name': info['name'], 'qid': info['qid'], 'aliases': [a for a in (info['aliases'] or []) if a != name][:6],
        'kind': kind_of(info['roles']) if info['roles'] else ('Club' if info['is_club'] else 'Person'),
        'roles': info['roles'], 'is_club': info['is_club'], 'position': position,
        'derived': portrait.derived_counts(g, name),
        'relations': [{**r, 'label': REL_VI.get(r['relation'], r['relation']), 'other_kind': kinds.get(r['other'], 'Person')}
                      for r in rels],
        'evidence': [{**e, 'label': REL_VI.get(e['relation'], e['relation'])} for e in portrait.evidence(g, name)],
        'graph': graph_payload(g, portrait.ego_edges(g, name), focus=(name,)),
    })


class Question(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    params: dict | None = None
    conversation_id: str | None = None


@app.get('/api/conversations')
def conversations():
    return {'conversations': STATE.conversations().store.list()}


@app.post('/api/conversations')
def new_conversation():
    return STATE.conversations().store.create()


@app.get('/api/conversations/{ident}')
def conversation(ident: str):
    try:
        saved = STATE.conversations().store.get(ident)
    except ConversationNotFound as e:
        raise HTTPException(status_code=404, detail=str(e)) from None
    turns = []
    for turn in saved['turns']:
        try:
            raw = turn['result']
            result = present(STATE.graph() if raw.get('params') or raw.get('edges') else None, raw)
        except Exception:
            # Textual history remains accessible even if Neo4j is temporarily unavailable.
            result = {**turn['result'], 'entities': [], 'graph': {'nodes': [], 'edges': []}}
        turns.append({**turn, 'result': clean(result)})
    return {**saved, 'memory': public_memory(saved['memory'], len(turns)), 'turns': turns}


@app.delete('/api/conversations/{ident}')
def delete_conversation(ident: str):
    try:
        STATE.conversations().store.delete(ident)
    except ConversationNotFound as e:
        raise HTTPException(status_code=404, detail=str(e)) from None
    return {'ok': True}


def public_memory(memory, count):
    return {'focus': memory.get('focus', []), 'style': memory.get('style', 'normal'), 'remembered_turns': count}


def entities_of(g, params):
    kinds = portrait.node_kinds(g, set(params.values())) if params else {}
    return [{'key': k, 'name': v, 'kind': kinds.get(v, 'Person')} for k, v in params.items()]


@app.post('/api/link')
def link_question(body: Question):
    """Fast first step, shown before the model is called: entities found and the route taken."""
    question = body.question.strip()
    if not question:
        return {'ok': False, 'message': 'Hãy nhập một câu hỏi.'}
    g = STATE.graph()
    notes = ['Đồ thị lưu quan hệ đã được báo chí ghi nhận theo thời gian, không phải trạng thái hiện tại.'] \
        if any(cue in fold(question) for cue in pipeline.PRESENT_CUES) else []
    try:
        params = link(g, question)
    except ValueError as error:
        return {'ok': False, 'stage': 'linking', 'message': str(error), 'notes': notes}
    return {'ok': True, 'params': params, 'entities': entities_of(g, params),
            'route': pipeline.route(question, params), 'notes': notes}


def answer(body):
    """(HTTP status, payload) for one question: shared by the plain and the streaming endpoints."""
    client = STATE.client
    start = time.monotonic()
    try:
        result = STATE.conversations().respond(body.question, body.conversation_id, client=client,
                                                graph=STATE.graph, params=body.params)
    except ConversationNotFound as e:
        return 404, {'detail': str(e)}
    except ValueError as e:
        return 400, {'detail': str(e)}
    except OSError:
        STATE.lost_model()
        return 503, {'ok': False, 'stage': 'model', 'message': 'Mất kết nối tới mô hình (phiên Kaggle có thể đã kết thúc).'}
    if result.get('model_unavailable'):
        STATE.lost_model()
    try:
        out = present(STATE.graph() if result.get('params') or result.get('edges') else None, result)
    except Exception:
        out = {**result, 'entities': [], 'graph': {'nodes': [], 'edges': []}}
    out['seconds'] = round(time.monotonic() - start, 1)
    return 200, clean(out)


@app.post('/api/ask')
def ask(body: Question):
    status, payload = answer(body)
    if status in (400, 404):
        raise HTTPException(status_code=status, detail=payload['detail'])
    return payload if status == 200 else JSONResponse(payload, status_code=status)


@app.post('/api/ask/stream')
def ask_stream(body: Question):
    """The same answer, preceded by one line per stage as it starts (newline-delimited JSON), so the page can
    say what is happening. If the reader goes away the answer is still finished and saved to the conversation."""
    events, start = queue.Queue(), time.monotonic()
    timings, last = [], {'stage': None, 'at': start}

    def reporter(stage):
        now = time.monotonic()
        if last['stage']:
            timings.append({'stage': last['stage'], 'seconds': round(now - last['at'], 1)})
        last.update(stage=stage, at=now)
        events.put({'stage': stage, 'label': progress.STAGES.get(stage, stage), 'elapsed': round(now - start, 1)})

    def work():
        progress.CURRENT.set(reporter)
        try:
            status, payload = answer(body)
        except Exception:  # never leave the reader waiting
            status, payload = 500, {'ok': False, 'message': 'Máy chủ gặp lỗi khi trả lời câu hỏi này.'}
        if last['stage']:
            timings.append({'stage': last['stage'], 'seconds': round(time.monotonic() - last['at'], 1)})
        if status == 200:
            payload['timings'] = timings
        events.put({'status': status, 'result': payload})

    threading.Thread(target=work, daemon=True).start()

    def lines():
        while True:
            event = events.get()
            yield json.dumps(event, ensure_ascii=False, default=str) + '\n'
            if 'result' in event:
                return
    return StreamingResponse(lines(), media_type='application/x-ndjson', headers={'Cache-Control': 'no-cache'})


def present(g, result):
    out = shape(g, result)
    if result.get('route') == 'compound':
        # A compound question is answered part by part; the canvas draws all parts together.
        out['parts'] = [shape(g, r) for _, r in result['parts']]
        params = result.get('params') or {}
        edges = [e for _, r in result['parts'] for e in (r.get('edges') or [])]
        out['graph'] = graph_payload(g, edges, focus=tuple(params.values()))
    return out


def path_diagram(result):
    """Ordered, edge-verified paths for the answer diagram; never infer edges from prose."""
    if not result.get('ok'):
        return None
    edges = result.get('edges') or []
    def step(a, b):
        for start, rel, end in edges:
            if (start, end) == (a, b) or (rel == 'TEAMMATE_OF' and (start, end) == (b, a)):
                return {'from': a, 'to': b, 'rel': rel, 'label': REL_VI.get(rel, rel),
                        'derived': rel in portrait.DERIVED}
        return None
    candidates = []
    kind = 'path'
    if result.get('tool') in ('path_between', 'constrained_path'):
        candidates = [[r['name'] for r in result.get('rows') or [] if r.get('name')]]
    else:
        chains = (result.get('plan') or {}).get('chains') or []
        params = result.get('params') or {}
        if len(chains) == 2 and all(c.get('hops') == ['teammates'] for c in chains):
            a, b = (params.get(c.get('from')) for c in chains)
            if a and b and a != b:
                candidates = [[a, r['name'], b] for r in result.get('rows') or [] if r.get('name')]
                kind = 'shared_teammates'
    paths = []
    for names in candidates:
        if len(names) < 2 or len(names) != len(set(names)):
            continue
        steps = [step(a, b) for a, b in zip(names, names[1:])]
        if all(steps):
            paths.append({'nodes': names, 'steps': steps})
    if not paths:
        return None
    return {'kind': kind, 'endpoints': [paths[0]['nodes'][0], paths[0]['nodes'][-1]],
            'paths': paths[:8], 'available': len(paths), 'constraints': result.get('args') or {}}


def shape(g, result):
    """The fields the page renders for one answered question (or one part of a compound question)."""
    params = result.get('params') or {}
    fast = result.get('fast') or {}
    attempts = result.get('attempts') or []
    out = {k: result.get(k) for k in ('ok', 'stage', 'message', 'question', 'notes', 'route', 'tool', 'args', 'rows',
                                      'answer', 'total', 'trace', 'plan', 'query', 'checks', 'escalated', 'packets',
                                      'conversation_id', 'resolved_question', 'answer_mode', 'sources', 'followups', 'choices', 'memory', 'model_unavailable')}
    out.update({
        'params': params, 'entities': entities_of(g, params),
        'fast_problems': fast.get('problems') or [],
        'check_labels': {p[:2]: CHECK_VI.get(p[:2], p) for p in (result.get('checks') or []) + (fast.get('problems') or [])},
        'model_calls': len(attempts), 'thinking': any(a.get('thinking') for a in attempts),
        'graph': graph_payload(g, result.get('edges') or [], focus=tuple(params.values())),
        'path_diagram': path_diagram(result),
        # Global questions (GraphRAG global search): the community summaries the answer cites as [C1], [C2], ...
        'communities': [{k: c.get(k) for k in ('id', 'title', 'size')} | {'nucleus': c['nucleus']['members'][:6],
                         'nucleus_size': c['nucleus']['size'], 'nucleus_k': c['nucleus']['k']}
                        for c in result.get('communities') or []],
    })
    return out


app.mount('/static', StaticFiles(directory=HERE / 'static'), name='static')
try:  # vis-network ships inside pyvis (already an app dependency); served locally, no CDN needed
    import pyvis
    app.mount('/vendor/vis', StaticFiles(directory=Path(pyvis.__file__).parent / 'lib' / 'vis-9.1.2'), name='vis')
except ImportError:
    pass


@app.get('/')
def index():
    return FileResponse(HERE / 'static' / 'index.html', headers={'Cache-Control': 'no-cache'})


if __name__ == '__main__':
    import uvicorn
    uvicorn.run(app, host='127.0.0.1', port=8600)
