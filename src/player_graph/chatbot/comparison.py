"""Compare independently computed relation counts, never an intersection count."""
import re

from . import agent, aggregation
from .query import fold


def detect(question):
    q = fold(question)
    return bool(re.search(r'so sanh|chenh lech|ai .*hon|(?:nhieu|it).*hon|ben nao|doi nao .*hon', q))


def answer(result):
    rows = result['rows']
    unit = aggregation.METRICS[result['args']['metric']][3]
    counts = '; '.join(f'**{r["name"]}**: **{r["count"]} {unit}**' for r in rows)
    first, second = rows
    if first['count'] == second['count']:
        conclusion = 'Hai bên bằng nhau về số lượng được ghi nhận.'
    else:
        winner = min(rows, key=lambda r:r['count']) if result['args']['prefer_fewer'] else max(rows, key=lambda r:r['count'])
        direction = 'ít hơn' if result['args']['prefer_fewer'] else 'nhiều hơn'
        conclusion = f'Vì vậy, **{winner["name"]}** có {direction} **{abs(first["count"]-second["count"])} {unit}**.'
    return f'Theo dữ liệu đang có, {counts}.\n\n{conclusion}\n\nSố lượng này được tính riêng cho từng bên từ các quan hệ trong kho dữ liệu, có thể chưa bao phủ toàn bộ sự nghiệp.'


def execute(graph, question, params):
    if not detect(question):
        return None
    q = fold(question)
    if 'dong doi' in q:
        metric = 'teammates'
    elif re.search(r'clb|cau lac bo|doi bong',q) and re.search(r'dan dat|huan luyen',q):
        metric = 'clubs_managed'
    elif re.search(r'clb|cau lac bo|doi bong',q) and re.search(r'choi|thi dau|khoac ao',q):
        metric = 'clubs_played_for'
    elif 'cau thu' in q and re.search(r'huan luyen|dan dat',q):
        metric = 'players_coached'
    elif 'cau thu' in q:
        metric = 'players_at_club'
    else:
        return {'ok':False,'stage':'comparison','message':'Mình chưa có phép so sánh phù hợp cho chỉ tiêu này. Bạn muốn so số đồng đội, số CLB hay số cầu thủ?'}
    types = agent.param_types(graph,params) if params else {}
    kind = 'Club' if metric=='players_at_club' else 'Person'
    names = list(dict.fromkeys(params.values()))
    if len(names)!=2 or any(types.get(k)!=kind for k in params):
        return {'ok':False,'stage':'comparison','message':'Bạn muốn so sánh hai cầu thủ hoặc hai CLB nào? Bạn viết rõ hai tên để mình đếm riêng từng bên nhé.'}
    pattern = aggregation.METRICS[metric][1]
    query = f'''UNWIND $names AS name
        MATCH (entity:{kind} {{canonical_name:name}})
        OPTIONAL MATCH {pattern}
        WHERE related <> entity
        RETURN entity.canonical_name AS name, count(DISTINCT related.canonical_name) AS count'''
    found = {r['name']:r for r in graph.run(query,{'names':names})}
    if set(found)!=set(names):
        raise ValueError('Missing comparison entity')
    result = {'ok':True,'route':'analytics','tool':'compare_counts','query':query,
              'args':{'metric':metric,'prefer_fewer':bool(re.search(r'it.*hon',q))},
              'params':params,'rows':[found[n] for n in names],'edges':[]}
    result['answer']=answer(result)
    return result
