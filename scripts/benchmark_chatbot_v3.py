"""End-to-end conversation benchmark v3, run through the web API exactly as a user would ask.

    .venv/Scripts/python.exe scripts/benchmark_chatbot_v3.py [--base http://127.0.0.1:8600] [--only id,id]

Needs the web server (app/web/server.py) with Neo4j and the Qwen3-4B endpoint connected. Each group of
configs/chatbot_benchmark_v3.json runs in a fresh conversation that is deleted afterwards. Gold answers
for retrieval questions are computed from the graph by their reference Cypher at run time. The report is
written to reports/chatbot_benchmark_v3.json (one file per run date; earlier runs are kept).
"""
import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from player_graph.chatbot.query import Graph  # noqa: E402


def call(base, path, body=None, method=None):
    request = urllib.request.Request(base + path, data=json.dumps(body).encode() if body is not None else None,
                                     method=method or ('POST' if body is not None else 'GET'),
                                     headers={'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(request, timeout=600) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as error:
        return {'ok': False, 'http': error.code, **json.loads(error.read() or b'{}')}


def one_of(value, expected):
    return value in (expected if isinstance(expected, list) else [expected])


def check(expect, result, graph):
    """(passed, problems, detail) for one turn."""
    problems, detail = [], {}
    answer = result.get('answer') or result.get('message') or ''
    if 'route' in expect and not one_of(result.get('route'), expect['route']):
        problems.append(f"route {result.get('route')!r} instead of {expect['route']!r}")
    if 'stage' in expect and not (result.get('ok') is False and one_of(result.get('stage'), expect['stage'])):
        problems.append(f"stage {result.get('stage')!r} (ok={result.get('ok')}) instead of {expect['stage']!r}")
    if 'tool' in expect and result.get('tool') != expect['tool']:
        problems.append(f"tool {result.get('tool')!r} instead of {expect['tool']!r}")
    for text in expect.get('contains', []):
        if text.lower() not in answer.lower():
            problems.append(f'answer lacks {text!r}')
    for text in expect.get('not_contains', []):
        if text.lower() in answer.lower():
            problems.append(f'answer contains {text!r}')
    if 'resolved_contains' in expect and expect['resolved_contains'] not in (result.get('resolved_question') or ''):
        problems.append(f"resolved to {result.get('resolved_question')!r}")
    if 'cypher' in expect:
        gold = graph.run(expect['cypher'], timeout=60)
        rows = result.get('rows') or []
        if gold and 'count' in gold[0]:
            got = rows[0].get('count') if len(rows) == 1 else None
            detail.update(gold=gold[0]['count'], got=got)
            if got != gold[0]['count']:
                problems.append(f"count {got} instead of {gold[0]['count']}")
        else:
            want, got = {r['name'] for r in gold}, {r['name'] for r in rows if r.get('name')}
            detail.update(gold=len(want), got=len(got), missing=sorted(want - got)[:10], extra=sorted(got - want)[:10])
            if want != got:
                problems.append(f'rows differ: {len(want - got)} missing, {len(got - want)} extra')
    return not problems, problems, detail


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--base', default='http://127.0.0.1:8600')
    parser.add_argument('--only', default='', help='comma-separated group ids')
    args = parser.parse_args()
    status = call(args.base, '/api/status')
    if (status.get('model') or {}).get('state') != 'ready':
        sys.exit('The model is not connected (start the Kaggle session, then retry).')
    config = json.loads((ROOT / 'configs/chatbot_benchmark_v3.json').read_text(encoding='utf-8'))
    groups = [g for g in config['groups'] if not args.only or g['id'] in args.only.split(',')]
    graph, records = Graph(), []
    try:
        for group in groups:
            conversation = call(args.base, '/api/conversations', {})['id']
            try:
                for turn in group['turns']:
                    start = time.monotonic()
                    result = call(args.base, '/api/ask', {'question': turn['question'], 'conversation_id': conversation})
                    seconds = round(time.monotonic() - start, 1)
                    passed, problems, detail = check(turn['expect'], result, graph)
                    records.append({'group': group['id'], 'category': group['category'], 'question': turn['question'],
                                    'passed': passed, 'problems': problems, 'seconds': seconds, **detail,
                                    'route': result.get('route'), 'stage': result.get('stage'),
                                    'answer': (result.get('answer') or result.get('message') or '')[:500]})
                    print(f"{'PASS' if passed else 'FAIL'} {seconds:6.1f}s  [{group['id']}] {turn['question']}"
                          + ''.join(f'\n        - {p}' for p in problems), flush=True)
            finally:
                call(args.base, f'/api/conversations/{conversation}', method='DELETE')
    finally:
        graph.close()
    by_category = {}
    for r in records:
        c = by_category.setdefault(r['category'], {'passed': 0, 'total': 0})
        c['total'] += 1
        c['passed'] += r['passed']
    times = sorted(r['seconds'] for r in records)
    summary = {'passed': sum(r['passed'] for r in records), 'total': len(records), 'by_category': by_category,
               'seconds_median': times[len(times) // 2] if times else None,
               'seconds_p90': times[int(len(times) * 0.9)] if times else None}
    out = ROOT / 'reports' / f"chatbot_benchmark_v3_{datetime.now():%Y%m%d_%H%M}.json"
    out.write_text(json.dumps({'run': datetime.now().isoformat(timespec='seconds'), 'summary': summary, 'records': records},
                              ensure_ascii=False, indent=1), encoding='utf-8')
    print(f"\n{summary['passed']}/{summary['total']} passed · median {summary['seconds_median']}s · p90 {summary['seconds_p90']}s")
    for category, c in sorted(by_category.items()):
        print(f"  {category:15} {c['passed']}/{c['total']}")
    print('report:', out.relative_to(ROOT))


if __name__ == '__main__':
    main()
