"""Stress benchmark v4, run through the web API exactly as a user would ask.

    .venv/Scripts/python.exe scripts/benchmark_chatbot_v4.py [--base http://127.0.0.1:8600] [--only id,id]

Same harness as v3 (fresh conversation per group, deleted afterwards; gold answers from reference Cypher at
run time) with more checks: subset matching for long lists, result limits, honest refusals accepted where the
graph has no operation for the question, no-rows checks for hallucination traps, and comparison counts.
Writes reports/chatbot_benchmark_v4_<date>.json with full answers so the manual items can be graded.
"""
import argparse
import json
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
sys.path.insert(0, str(ROOT / 'scripts'))
from player_graph.chatbot.query import Graph  # noqa: E402
from benchmark_chatbot_v3 import call, one_of  # noqa: E402

DEFAULT_LIMIT = 20


def answer_of(result):
    return result.get('answer') or result.get('message') or ''


def row_names(result):
    return [r['name'] for r in result.get('rows') or [] if isinstance(r, dict) and r.get('name')]


def refused(result):
    return result.get('ok') is False or result.get('route') == 'clarification'


def check(expect, result, graph):
    """(passed, problems, detail) for one turn."""
    problems, detail = [], {}
    answer = answer_of(result)
    low = answer.lower()
    if result.get('http') and result.get('http') >= 500:
        return False, [f"HTTP {result['http']}"], detail
    honest_refusal = expect.get('or_refuse') and refused(result)
    if 'ok' in expect and result.get('ok') is not expect['ok']:
        problems.append(f"ok={result.get('ok')} instead of {expect['ok']}")
    if 'route' in expect and not one_of(result.get('route'), expect['route']):
        problems.append(f"route {result.get('route')!r} instead of {expect['route']!r}")
    if 'stage' in expect and not (result.get('ok') is False and one_of(result.get('stage'), expect['stage'])):
        problems.append(f"stage {result.get('stage')!r} (ok={result.get('ok')}) instead of {expect['stage']!r}")
    if 'tool' in expect and not one_of(result.get('tool'), expect['tool']):
        problems.append(f"tool {result.get('tool')!r} instead of {expect['tool']!r}")
    if not honest_refusal:
        for text in expect.get('contains', []):
            if text.lower() not in low:
                problems.append(f'answer lacks {text!r}')
    if expect.get('contains_any') and not any(t.lower() in low for t in expect['contains_any']):
        problems.append(f"answer has none of {expect['contains_any']!r}")
    for text in expect.get('not_contains', []):
        if text.lower() in low:
            problems.append(f'answer contains {text!r}')
    resolved = result.get('resolved_question') or ''
    if 'resolved_contains' in expect and expect['resolved_contains'] not in resolved:
        problems.append(f'resolved to {resolved!r}')
    if 'resolved_not_contains' in expect and expect['resolved_not_contains'] in resolved:
        problems.append(f'resolved to {resolved!r}')
    if expect.get('no_rows') and not refused(result) and row_names(result):
        problems.append(f'listed {len(row_names(result))} entities: {row_names(result)[:5]}')
    if 'cypher' in expect and not honest_refusal:
        gold = graph.run(expect['cypher'], timeout=60)
        if 'contains_from_cypher' in expect:
            top = gold[0][expect['contains_from_cypher']] if gold else None
            detail['gold'] = top
            if top and top.lower() not in low:
                problems.append(f'answer lacks the top entity {top!r}')
        elif gold and 'count' in gold[0]:
            rows = result.get('rows') or []
            got = rows[0].get('count') if len(rows) == 1 else None
            detail.update(gold=gold[0]['count'], got=got)
            if got != gold[0]['count']:
                problems.append(f"count {got} instead of {gold[0]['count']}")
        else:
            want, got = {r['name'] for r in gold}, set(row_names(result))
            detail.update(gold=len(want), got=len(got), missing=sorted(want - got)[:10], extra=sorted(got - want)[:10])
            if 'limit' in expect:
                if len(got) != expect['limit'] or not got <= want:
                    problems.append(f"{len(got)} rows ({len(got - want)} wrong) instead of {expect['limit']} correct ones")
            elif len(want) > DEFAULT_LIMIT and not expect.get('all'):
                if not got <= want or len(got) != DEFAULT_LIMIT:
                    problems.append(f'{len(got)} rows, {len(got - want)} not in the {len(want)} gold names')
            elif want != got:
                problems.append(f'rows differ: {len(want - got)} missing, {len(got - want)} extra')
    if 'cypher_compare' in expect and not honest_refusal:
        gold = [graph.run(c, timeout=60)[0]['count'] for c in expect['cypher_compare']]
        got = [r.get('count') for r in result.get('rows') or []]
        detail.update(gold=gold, got=got)
        if got != gold:
            problems.append(f'compare counts {got} instead of {gold}')
    return not problems, problems, detail


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--base', default='http://127.0.0.1:8600')
    parser.add_argument('--only', default='', help='comma-separated group ids')
    parser.add_argument('--config', default='configs/chatbot_benchmark_v4.json')
    args = parser.parse_args()
    status = call(args.base, '/api/status')
    if (status.get('model') or {}).get('state') != 'ready':
        sys.exit('The model is not connected (start the Kaggle session, then retry).')
    config = json.loads((ROOT / args.config).read_text(encoding='utf-8'))
    groups = [g for g in config['groups'] if not args.only or g['id'] in args.only.split(',')]
    graph, records = Graph(), []
    try:
        for group in groups:
            conversation = call(args.base, '/api/conversations', {})['id']
            try:
                for turn in group['turns']:
                    start = time.monotonic()
                    try:
                        result = call(args.base, '/api/ask', {'question': turn['question'], 'conversation_id': conversation})
                    except Exception as error:  # a crash or timeout is a result too
                        result = {'ok': False, 'http': 599, 'message': f'{type(error).__name__}: {error}'}
                    seconds = round(time.monotonic() - start, 1)
                    passed, problems, detail = check(turn['expect'], result, graph)
                    records.append({'group': group['id'], 'category': group['category'], 'question': turn['question'],
                                    'passed': passed, 'problems': problems, 'seconds': seconds, **detail,
                                    'manual': turn['expect'].get('manual'), 'ok': result.get('ok'),
                                    'route': result.get('route'), 'stage': result.get('stage'), 'tool': result.get('tool'),
                                    'resolved_question': result.get('resolved_question'),
                                    'rows': row_names(result)[:30], 'answer': answer_of(result)[:2500]})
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
               'seconds_p90': times[int(len(times) * 0.9)] if times else None,
               'seconds_max': times[-1] if times else None}
    out = ROOT / 'reports' / f"chatbot_benchmark_v4_{datetime.now():%Y%m%d_%H%M}.json"
    out.write_text(json.dumps({'run': datetime.now().isoformat(timespec='seconds'), 'summary': summary, 'records': records},
                              ensure_ascii=False, indent=1), encoding='utf-8')
    print(f"\n{summary['passed']}/{summary['total']} passed · median {summary['seconds_median']}s · p90 {summary['seconds_p90']}s")
    for category, c in sorted(by_category.items()):
        print(f"  {category:20} {c['passed']}/{c['total']}")
    print('report:', out.relative_to(ROOT))


if __name__ == '__main__':
    main()
