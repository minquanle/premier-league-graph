"""Bounded simple teammate paths with explicit, independently checked constraints."""
import re
import networkx as nx

from .query import fold
from .linking import link
from .analytics import _teammate_network


def requested(question):
    q=fold(question)
    return bool(re.search(r'bat buoc|tranh|khong(?: duoc)?(?: di)? qua|(?:qua|dung)\s+\d+\s+(?:nguoi|cau thu|buoc)',q) and re.search(r'duong|tu .+ den|ket noi|noi voi',q))


def search(network, start, end, *, exact=None, required=(), avoided=(), max_edges=6, budget=200000):
    required, avoided=set(required),set(avoided)
    if start in avoided or end in avoided or required & avoided:
        raise ValueError('Cầu thủ bắt buộc hoặc điểm đầu/cuối không thể đồng thời nằm trong danh sách cần tránh.')
    if start==end:
        raise ValueError('Bạn hãy chọn hai cầu thủ khác nhau làm điểm đầu và điểm cuối.')
    graph=nx.subgraph_view(network,filter_node=lambda n:n not in avoided)
    if any(n not in graph for n in [start,end,*required]): return None
    distances={n:dict(nx.single_source_shortest_path_length(graph,n,cutoff=max_edges)) for n in {end,*required}}
    visits=0
    def dfs(path, remaining):
        nonlocal visits
        visits+=1
        if visits>budget: raise TimeoutError('Đã đạt giới hạn tìm kiếm; mình chưa thể kết luận không có đường phù hợp.')
        node=path[-1]
        missing=required-set(path)
        if distances[end].get(node,max_edges+1)>remaining: return None
        if any(distances[r].get(node,max_edges+1)+distances[end].get(r,max_edges+1)>remaining for r in missing): return None
        if remaining==0: return path if node==end and not missing else None
        if node==end: return None
        for neighbor in sorted(graph[node],key=str):
            if neighbor not in path:
                result=dfs(path+[neighbor],remaining-1)
                if result: return result
        return None
    for length in ([exact] if exact is not None else range(1,max_edges+1)):
        result=dfs([start],length)
        if result:return result
    return None


def execute(graph, question):
    if not requested(question): return None
    def failure(message):return {'ok':False,'route':'clarification','stage':'path','message':message}
    q=fold(question)
    # Split before linking so a third named person cannot be mistaken for an endpoint.
    marker=r'bat buoc(?: phai)?(?: di)? qua|phai di qua(?! nhung| ai)|khong(?: duoc)?(?: di)? qua|tranh'
    parts=re.split('('+marker+')',q)
    try:
        endpoints=link(graph,parts[0])
        if len(endpoints)!=2:return failure('Bạn hãy nêu rõ hai cầu thủ ở đầu và cuối đường đi, rồi thêm điều kiện bắt buộc qua hoặc tránh ở phía sau.')
        from .agent import param_types
        if any(t!='Person' for t in param_types(graph,endpoints).values()):return failure('Đường đồng đội cần hai cầu thủ làm điểm đầu và cuối.')
        required=[];avoided=[]
        for i in range(1,len(parts),2):
            found=link(graph,parts[i+1])
            if not found or any(t!='Person' for t in param_types(graph,found).values()):return failure('Mình chưa nhận diện được cầu thủ trong điều kiện bắt buộc qua hoặc tránh. Bạn viết tên đầy đủ nhé.')
            (avoided if re.search(r'khong|tranh',parts[i]) else required).extend(found.values())
        count=re.search(r'(?:qua\s+)?dung\s+(\d+)\s+(nguoi|cau thu|buoc)|qua\s+(\d+)\s+(nguoi|cau thu)\s+trung gian',q)
        exact=None
        if count:
            n=int(count.group(1) or count.group(3));unit=count.group(2) or count.group(4)
            exact=n if unit=='buoc' else n+1
            if not 1<=exact<=6:return failure('Mình hỗ trợ tối đa 5 người trung gian, tương ứng 6 bước kết nối. Bạn chọn số trong phạm vi này nhé.')
        network,names=_teammate_network(graph)
        ids={name:node for node,name in names.items()}
        start,end=list(endpoints.values())
        if any(n not in ids for n in [start,end,*required,*avoided]):return failure('Có cầu thủ chưa có trong mạng đồng đội; mình chưa thể kiểm tra đủ các điều kiện này.')
        path=search(network,ids[start],ids[end],exact=exact,required=[ids[n] for n in required],avoided=[ids[n] for n in avoided])
        rows=[{'name':names[n],'count':i} for i,n in enumerate(path or [])]
        condition=(f'đúng {exact-1} người trung gian' if exact else 'ngắn nhất trong phạm vi tối đa 6 bước')
        if required:condition+='; bắt buộc qua '+', '.join(required)
        if avoided:condition+='; tránh '+', '.join(avoided)
        answer=('Đường đồng đội '+condition+': **'+' → '.join(r['name'] for r in rows)+'**.' if path else 'Mình không tìm thấy đường đồng đội đáp ứng điều kiện '+condition+' trong mạng dữ liệu hiện có.')
        answer+='\n\nMỗi liên kết được suy ra từ thời gian cùng CLB trong Wikidata. Đây là kết quả trong kho dữ liệu hiện có.'
        return {'ok':True,'route':'analytics','tool':'constrained_path','params':endpoints,'args':{'exact_edges':exact,'required':required,'avoided':avoided},'rows':rows,'answer':answer,'edges':[(a['name'],'TEAMMATE_OF',b['name']) for a,b in zip(rows,rows[1:])]}
    except (ValueError,TimeoutError) as error:return failure(str(error))
