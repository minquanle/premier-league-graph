"""Premier League Graph: network overview, node portrait and multi-hop question answering.

Run:  .venv/Scripts/python.exe -m streamlit run app/streamlit_app.py
Needs Neo4j (docker compose up -d) and, for questions, the Qwen3-4B endpoint served from Kaggle.
"""
import html
import json
import sys
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st
import streamlit.components.v1 as components
from pyvis.network import Network

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from player_graph.chatbot import portrait  # noqa: E402
from player_graph.chatbot.backend import KaggleClient  # noqa: E402
from player_graph.chatbot.pipeline import ask  # noqa: E402
from player_graph.chatbot.query import Graph  # noqa: E402

NAVY, TEAL, TEAL_D, MINT, INK = '#0E2A47', '#17938A', '#0F6F68', '#D6F0EA', '#3E5266'
KIND_COLOR = {'Club': NAVY, 'Player': TEAL, 'Coach': '#E07A1F', 'Agent': '#7C5CBF', 'Person': '#8A9AAB'}
KIND_VI = {'Club': 'CLB', 'Player': 'Cầu thủ', 'Coach': 'HLV', 'Agent': 'Người đại diện', 'Person': 'Nhân vật'}
REL_COLOR = {'PLAYS_FOR': '#7CC9BE', 'MANAGES': '#F2B27A', 'TEAMMATE_OF': '#C9D6DF', 'PLAYED_UNDER': '#F4D58D',
             'TRANSFERRED_TO': '#5FB8D9', 'LOANED_TO': '#9ED8EA', 'CRITICIZES': '#E88A8A', 'CONFLICTS_WITH': '#D96C6C',
             'APPOINTED_MANAGER_OF': '#8FD19E', 'DISMISSED_MANAGER': '#E8A1C4', 'REPRESENTS': '#B9A3E3',
             'EXTENDED_CONTRACT_WITH': '#B7DA7A', 'NEGOTIATES_TO_SIGN': '#F0D77A', 'RESIGNED_FROM': '#C8CDD3',
             'TRANSFER_FLOW': '#8ED9CF'}
REL_VI = {'PLAYS_FOR': 'thi đấu cho', 'MANAGES': 'dẫn dắt', 'TEAMMATE_OF': 'đồng đội', 'PLAYED_UNDER': 'chơi dưới quyền',
          'TRANSFERRED_TO': 'chuyển đến', 'LOANED_TO': 'cho mượn tới', 'CRITICIZES': 'chỉ trích',
          'CONFLICTS_WITH': 'mâu thuẫn', 'APPOINTED_MANAGER_OF': 'được bổ nhiệm HLV',
          'DISMISSED_MANAGER': 'sa thải HLV', 'REPRESENTS': 'đại diện cho', 'EXTENDED_CONTRACT_WITH': 'gia hạn với',
          'NEGOTIATES_TO_SIGN': 'đàm phán chiêu mộ', 'RESIGNED_FROM': 'từ chức', 'TRANSFER_FLOW': 'dòng chuyển nhượng'}
CHECK_VI = {'V0': 'bước nhảy không khớp loại thực thể', 'V1': 'bỏ quên một thực thể trong câu hỏi',
            'V2': 'vai trò không khớp, có thể ngược chiều quan hệ', 'V3': 'câu hỏi nhắc một quan hệ mà kế hoạch không có',
            'V4': 'kế hoạch không trả về kết quả nào', 'V5': 'loại đáp án không khớp với câu hỏi'}
ROUTE_VI = {'analytics': ('Công cụ phân tích mạng', 'PageRank, lõi k-core, cộng đồng, đường đi đồng đội'),
            'global': ('Tóm tắt cộng đồng · GraphRAG toàn mạng', 'trả lời từ tóm tắt các cộng đồng Leiden'),
            'planner': ('Lập kế hoạch nhiều bước · GraphRAG cục bộ', 'Qwen3-4B chọn bước nhảy, code biên dịch Cypher')}
EXAMPLES = ['HLV nào từng huấn luyện các đồng đội của Wayne Rooney?',
            'Trong số cầu thủ từng khoác áo Chelsea, ai từng được José Mourinho huấn luyện?',
            'Có bao nhiêu cầu thủ từng chơi cho cả Arsenal lẫn Chelsea?',
            'Các HLV từng huấn luyện Bukayo Saka đã dẫn dắt những CLB nào?',
            'Mạng đồng đội chia thành những cộng đồng nào?',
            'Hạt nhân của mạng đồng đội gồm những ai?',
            'Harry Kane và Mohamed Salah nối với nhau qua những ai?',
            'Cộng đồng nào xoay quanh Liverpool và ai là hạt nhân?']

st.set_page_config(page_title='Premier League Graph', page_icon='⚽', layout='wide', initial_sidebar_state='expanded')
st.markdown(f'''<style>
@import url('https://fonts.googleapis.com/css2?family=Be+Vietnam+Pro:wght@400;500;600;700&family=Montserrat:wght@700;800&display=swap');
html, body, [class*="css"], .stMarkdown, .stText, button, input, textarea {{ font-family: 'Be Vietnam Pro', sans-serif; }}
.block-container {{ padding-top: 1.4rem; padding-bottom: 3rem; max-width: 1400px; }}
header[data-testid="stHeader"] {{ background: transparent; }}
.stDeployButton, #MainMenu, footer {{ display: none !important; }}
h1, h2, h3 {{ color: {NAVY}; }}
section[data-testid="stSidebar"] {{ background: #FBFDFC; border-right: 1px solid #DCEFEA; }}
section[data-testid="stSidebar"] [role="radiogroup"] label {{ padding: 10px 12px; border-radius: 12px; margin-bottom: 4px; width: 100%; }}
section[data-testid="stSidebar"] [role="radiogroup"] label:hover {{ background: {MINT}; }}
section[data-testid="stSidebar"] [role="radiogroup"] label p {{ font-size: 1.02rem; font-weight: 600; color: {NAVY}; }}
.brand {{ display:flex; gap:12px; align-items:center; margin: 4px 0 18px 0; }}
.brand .logo {{ width:44px; height:44px; border-radius:14px; background: linear-gradient(135deg, {NAVY}, {TEAL}); color:#fff;
  display:flex; align-items:center; justify-content:center; font-size:22px; }}
.brand b {{ font-family:'Montserrat',sans-serif; font-size:1.12rem; color:{NAVY}; display:block; line-height:1.15; }}
.brand span {{ font-size:.8rem; color:{INK}; }}
.pill {{ display:flex; align-items:center; gap:8px; padding:8px 12px; border-radius:12px; font-size:.86rem; margin-bottom:8px; }}
.pill.ok {{ background:#E3F5EF; color:{TEAL_D}; }} .pill.off {{ background:#FDF1E4; color:#9A4A0B; }}
.pill i {{ width:9px; height:9px; border-radius:50%; display:inline-block; }}
.pill.ok i {{ background:{TEAL}; }} .pill.off i {{ background:#E07A1F; }}
.hero {{ background: linear-gradient(120deg, {NAVY} 0%, #134E6F 55%, {TEAL} 100%); color:#F3FAF8; border-radius:24px;
  padding: 28px 34px; margin-bottom: 22px; box-shadow: 0 10px 30px rgba(14,42,71,.15); }}
.hero h1 {{ font-family:'Montserrat',sans-serif; color:#fff; font-size:2.05rem; margin:0 0 6px 0; padding:0; }}
.hero p {{ margin:0; font-size:1.02rem; color:#D7ECEA; max-width: 900px; }}
.hero .tags {{ margin-top:14px; display:flex; flex-wrap:wrap; gap:8px; }}
.hero .tags span {{ background: rgba(255,255,255,.14); border:1px solid rgba(255,255,255,.25); border-radius:999px; padding:4px 12px; font-size:.82rem; }}
.kpis {{ display:grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap:14px; margin: 4px 0 22px 0; }}
.kpi {{ background:#fff; border:1px solid #DCEFEA; border-radius:18px; padding:16px 18px; box-shadow: 0 4px 14px rgba(14,42,71,.05); }}
.kpi .v {{ font-family:'Montserrat',sans-serif; font-size:1.75rem; font-weight:800; color:{NAVY}; line-height:1.1; }}
.kpi .l {{ font-size:.86rem; color:{INK}; margin-top:4px; }}
.kpi .s {{ font-size:.78rem; color:{TEAL_D}; font-weight:600; margin-top:6px; }}
.sec {{ display:flex; align-items:baseline; gap:12px; margin: 26px 0 12px 0; }}
.sec h2 {{ font-family:'Montserrat',sans-serif; font-size:1.35rem; margin:0; padding:0; }}
.sec span {{ color:{INK}; font-size:.9rem; }}
.card {{ background:#fff; border:1px solid #DCEFEA; border-radius:18px; padding:18px 20px; box-shadow: 0 4px 14px rgba(14,42,71,.05); margin-bottom:14px; }}
.card h4 {{ margin:0 0 6px 0; color:{NAVY}; font-size:1.02rem; }}
.card .muted {{ color:{INK}; font-size:.88rem; }}
.chip {{ display:inline-block; background:{MINT}; color:{TEAL_D}; border-radius:999px; padding:3px 11px; font-size:.8rem; font-weight:600; margin:2px 4px 2px 0; }}
.chip.navy {{ background:{NAVY}; color:#fff; }}
.big {{ font-family:'Montserrat',sans-serif; font-size:2.3rem; font-weight:800; color:{TEAL}; line-height:1; }}
.cmp {{ display:flex; justify-content:space-between; font-size:.9rem; padding:6px 0; border-bottom:1px dashed #DCEFEA; }}
.rank ol {{ margin:0; padding-left: 1.3rem; }} .rank li {{ padding:3px 0; color:{NAVY}; }} .rank li span {{ color:{INK}; font-size:.85rem; }}
.profile {{ display:flex; gap:18px; align-items:center; }}
.avatar {{ width:72px; height:72px; border-radius:50%; background: linear-gradient(135deg, {NAVY}, {TEAL}); color:#fff;
  display:flex; align-items:center; justify-content:center; font-family:'Montserrat',sans-serif; font-weight:800; font-size:1.5rem; flex-shrink:0; }}
.profile h2 {{ margin:0; font-family:'Montserrat',sans-serif; font-size:1.7rem; color:{NAVY}; padding:0; }}
.quote {{ background:#fff; border:1px solid #DCEFEA; border-left:4px solid {TEAL}; border-radius:14px; padding:12px 16px; margin-bottom:10px; }}
.quote .q {{ color:{NAVY}; font-size:.95rem; }} .quote .m {{ color:{INK}; font-size:.8rem; margin-top:6px; }}
.answer {{ background: linear-gradient(135deg, #E9F7F3, #F7FCFB); border:1px solid #BCE2DA; border-radius:18px; padding:16px 20px; }}
.step {{ position:relative; padding: 8px 12px 8px 22px; border-left: 3px solid {TEAL}; margin: 6px 0 6px 8px; background:#fff; border-radius:0 12px 12px 0; }}
.step b {{ color:{NAVY}; }} .step code {{ background:{MINT}; color:{TEAL_D}; }}
.okbadge {{ display:inline-block; background:#E3F5EF; color:{TEAL_D}; border-radius:8px; padding:2px 9px; font-size:.8rem; margin:2px 4px 2px 0; }}
.warnbadge {{ display:inline-block; background:#FDF1E4; color:#9A4A0B; border-radius:8px; padding:2px 9px; font-size:.8rem; margin:2px 4px 2px 0; }}
.legend span {{ display:inline-block; margin-right:16px; font-size:.84rem; color:{INK}; }}
.legend i {{ display:inline-block; width:11px; height:11px; border-radius:50%; margin-right:6px; vertical-align:-1px; }}
div[data-testid="stChatMessage"] {{ background: transparent; }}
.stButton > button {{ border-radius: 12px; border: 1px solid #BCE2DA; background:#fff; color:{NAVY}; text-align:left; }}
.stButton > button:hover {{ border-color:{TEAL}; color:{TEAL_D}; background:#F0FAF7; }}
</style>''', unsafe_allow_html=True)


def md(text):
    st.markdown(text, unsafe_allow_html=True)


def esc(text):
    return html.escape(str(text if text is not None else ''))


def hero(title, subtitle, tags=()):
    md(f'<div class="hero"><h1>{title}</h1><p>{subtitle}</p>'
       + ('<div class="tags">' + ''.join(f'<span>{esc(t)}</span>' for t in tags) + '</div>' if tags else '') + '</div>')


def section(title, note=''):
    md(f'<div class="sec"><h2>{title}</h2><span>{note}</span></div>')


def kpis(items):
    md('<div class="kpis">' + ''.join(
        f'<div class="kpi"><div class="v">{esc(v)}</div><div class="l">{esc(l)}</div>'
        + (f'<div class="s">{esc(s)}</div>' if s else '') + '</div>' for v, l, s in items) + '</div>')


def fmt(n):
    return f'{n:,}'.replace(',', '.')


def vn(x, digits=None):
    """Vietnamese decimal comma."""
    text = f'{x:.{digits}f}' if digits is not None else str(x)
    return text.replace('.', ',')


@st.cache_resource
def graph():
    return Graph()


def client():
    # Look for the endpoint once per session (False = not found); the sidebar button looks again.
    if 'client' not in st.session_state:
        try:
            st.session_state.client = KaggleClient.discover(wait_minutes=0.1)
        except Exception:
            st.session_state.client = False
    return st.session_state.client or None


@st.cache_data
def report(name):
    path = ROOT / 'reports' / name
    return json.loads(path.read_text(encoding='utf-8')) if path.exists() else None


@st.cache_data(ttl=3600)
def counts():
    g = graph()
    nodes = g.run('''MATCH (n:FootballEntity) RETURN [l IN labels(n) WHERE l IN ['Club','Player','Coach','Agent']] AS labels''')
    edges = g.run('''MATCH (:FootballEntity)-[r]->(:FootballEntity) RETURN type(r) AS relation, count(*) AS n ORDER BY n DESC''')
    names = g.run('MATCH (n:FootballEntity) RETURN n.canonical_name AS name ORDER BY name')
    kinds = {k: sum(k in r['labels'] for r in nodes) for k in ('Club', 'Player', 'Coach', 'Agent')}
    return len(nodes), kinds, edges, [r['name'] for r in names]


def legend():
    md('<div class="legend">' + ''.join(f'<span><i style="background:{c}"></i>{KIND_VI[k]}</span>'
                                        for k, c in KIND_COLOR.items() if k != 'Person') + '</div>')


def draw(edges, focus=(), height=540):
    """Interactive graph of (source, relation, target) edges; focus nodes are drawn larger."""
    if not edges:
        md('<div class="card muted">Không có cạnh nào để vẽ.</div>')
        return
    names = {n for a, _, b in edges for n in (a, b)}
    kinds = portrait.node_kinds(graph(), names)
    net = Network(height=f'{height}px', width='100%', directed=True, bgcolor='#FFFFFF', cdn_resources='remote')
    for n in names:
        kind = kinds.get(n, 'Person')
        big = n in focus
        net.add_node(n, label=n, color={'background': KIND_COLOR[kind], 'border': '#FFFFFF'}, size=30 if big else 14,
                     borderWidth=4 if big else 2, title=f'{n} · {KIND_VI[kind]}', shape='dot',
                     font={'size': 18 if big else 13, 'color': NAVY, 'face': 'Be Vietnam Pro, Arial'})
    for a, rel, b in edges:
        undirected = rel == 'TEAMMATE_OF'
        net.add_edge(a, b, title=REL_VI.get(rel, rel), color=REL_COLOR.get(rel, '#C9D6DF'),
                     arrows='' if undirected else 'to', width=1 if undirected else 2.2, smooth={'type': 'continuous'})
    net.set_options(json.dumps({'physics': {'solver': 'forceAtlas2Based',
                                            'forceAtlas2Based': {'gravitationalConstant': -65, 'springLength': 115},
                                            'stabilization': {'iterations': 300, 'fit': True}},
                                'interaction': {'hover': True, 'tooltipDelay': 80, 'navigationButtons': False}}))
    page = net.generate_html().replace(
        'network = new vis.Network(container, data, options);',
        'network = new vis.Network(container, data, options);'
        # Hidden containers have zero size: fit whenever layout settles or the canvas gets its real size.
        ' function refit() { if (container.clientWidth > 0) network.fit({animation: false}); }'
        ' network.on("stabilized", refit);'
        ' network.once("stabilizationIterationsDone", function () { network.setOptions({physics: false}); refit(); });'
        ' new ResizeObserver(function () { refit(); setTimeout(refit, 700); setTimeout(refit, 2000); }).observe(container);')
    page = page.replace('<body>', '<body style="margin:0"><style>#mynetwork{border:1px solid #DCEFEA !important;'
                                  'border-radius:16px;}</style>', 1)
    components.html(page, height=height + 16)
    legend()


# ---------------------------------------------------------------- sidebar
with st.sidebar:
    md('<div class="brand"><div class="logo">⚽</div><div><b>Premier League Graph</b>'
       '<span>Mạng xã hội bóng đá từ báo chí</span></div></div>')
    page = st.radio('Điều hướng', ['📊  Tổng quan mạng', '🧑  Chân dung một nút', '💬  Hỏi đáp đa bước', 'ℹ️  Giới thiệu'],
                    label_visibility='collapsed', key='page')
    st.divider()
    try:
        total, kinds, edge_counts, all_names = counts()
        md(f'<div class="pill ok"><i></i>Neo4j · {fmt(total)} nút · {fmt(sum(r["n"] for r in edge_counts))} cạnh</div>')
    except Exception:
        md('<div class="pill off"><i></i>Chưa kết nối Neo4j</div>')
        st.error('Hãy bật Docker rồi chạy `docker compose up -d`, sau đó tải lại trang.')
        st.stop()
    llm = client()
    if llm:
        md('<div class="pill ok"><i></i>Qwen3-4B đã sẵn sàng</div>')
    else:
        md('<div class="pill off"><i></i>Qwen3-4B chưa bật (Kaggle)</div>')
        if st.button('↻ Thử kết nối lại', use_container_width=True):
            del st.session_state['client']
            st.rerun()
    RUN = graph().run('MATCH (n:FootballEntity) RETURN n.dataset_id AS run LIMIT 1')[0]['run']
    st.caption(f'Graph đang nạp: `{RUN}`')

extracted = [r for r in edge_counts if r['relation'] not in portrait.DERIVED]
derived_rows = {r['relation']: r['n'] for r in edge_counts if r['relation'] in portrait.DERIVED}


# ---------------------------------------------------------------- overview
def page_overview():
    sna, cores = report(f'sna_{RUN}.json'), report(f'cores_{RUN}.json')
    summaries = report(f'community_summaries_{RUN}.json')
    hero('Tổng quan mạng', 'Mạng cầu thủ, huấn luyện viên, người đại diện và câu lạc bộ quanh Ngoại hạng Anh, '
         'trích từ báo chí tiếng Việt và tiếng Anh bằng Qwen3-4B, liên kết Wikidata.',
         ['Qwen3-4B', 'Wikidata', 'Neo4j', 'Leiden · PageRank · k-core', 'GraphRAG'])
    sw = sna['teammate']['small_world'] if sna else None
    kpis([(fmt(total), 'nút trong đồ thị', f'{fmt(kinds["Club"])} CLB'),
          (fmt(sum(r['n'] for r in extracted)), 'cạnh trích từ báo', f'{len(extracted)} loại quan hệ'),
          (fmt(kinds['Player']), 'cầu thủ', f'{fmt(kinds["Coach"])} HLV · {fmt(kinds["Agent"])} người đại diện'),
          (fmt(sum(derived_rows.values())), 'cạnh suy ra từ Wikidata', 'đồng đội · HLV · chuyển nhượng'),
          (vn(sw['sigma']) if sw else '—', 'σ thế giới nhỏ', 'σ > 1: thế giới nhỏ'),
          (str(cores['teammate']['k_max']) if cores else '—', 'k lớn nhất (k-core)',
           f'lõi chính {fmt(cores["teammate"]["main_core"]["size"])} người' if cores else '')])

    left, right = st.columns([1.15, 1], gap='large')
    with left:
        section('Quan hệ trích từ báo chí', 'mỗi cạnh có câu bằng chứng')
        frame = pd.DataFrame([{'Quan hệ': REL_VI.get(r['relation'], r['relation']), 'Số cạnh': r['n']} for r in extracted])
        chart = alt.Chart(frame).mark_bar(cornerRadiusEnd=6, color=TEAL).encode(
            x=alt.X('Số cạnh:Q', title=None), y=alt.Y('Quan hệ:N', sort='-x', title=None),
            tooltip=['Quan hệ', 'Số cạnh']).properties(height=380)
        text = chart.mark_text(align='left', dx=4, color=NAVY, fontSize=12).encode(text='Số cạnh:Q')
        st.altair_chart((chart + text).configure_view(strokeWidth=0).configure_axis(grid=False, labelColor=INK,
                                                                                    labelFontSize=12),
                        use_container_width=True)
        md(''.join(f'<span class="chip">{REL_VI[k]} · {fmt(v)}</span>' for k, v in derived_rows.items())
           + '<div class="muted" style="font-size:.82rem;margin-top:6px;color:#3E5266">Ba mạng chiếu dựng từ mốc thời '
             'gian sự nghiệp trên Wikidata, dùng cho phân tích mạng xã hội.</div>')
    with right:
        if sw:
            section('Mạng đồng đội là mạng thế giới nhỏ', f'{fmt(sw["nodes"])} người · {fmt(sw["edges"])} cạnh')
            md(f'''<div class="card"><div style="display:flex;gap:26px;align-items:center">
                <div><div class="big">σ = {vn(sw["sigma"])}</div><div class="muted">ω ≈ {vn(sw["omega_approx"])}</div></div>
                <div style="flex:1">
                  <div class="cmp"><span>Đường đi trung bình L</span><b>{vn(sw["L"])} <span class="muted">/ ngẫu nhiên {vn(sw["L_random"])}</span></b></div>
                  <div class="cmp"><span>Hệ số phân cụm C</span><b>{vn(sw["C"])} <span class="muted">/ ngẫu nhiên {vn(sw["C_random"])}</span></b></div>
                  <div class="cmp" style="border:none"><span>Bậc trung bình</span><b>{vn(sw["average_degree"])}</b></div>
                </div></div>
                <div class="muted" style="margin-top:10px">Hai cầu thủ bất kỳ cách nhau trung bình chỉ khoảng
                {vn(sw["L"], 1)} bước, trong khi độ phân cụm cao gấp khoảng {sw["C"] / sw["C_random"]:.0f} lần mạng ngẫu nhiên.</div></div>''')
            comm = sna['teammate']['communities']
            rows = ''.join(f'<div class="cmp"><span>{esc(k.replace("_", " ").title())}</span><b>{v["communities"]} cụm · '
                           f'Q = {vn(v["modularity"], 3)} · NMI = {vn(v["nmi_with_main_club"], 3) if "nmi_with_main_club" in v else "—"}</b></div>'
                           for k, v in comm.items() if isinstance(v, dict) and 'modularity' in v)
            md(f'<div class="card"><h4>Phát hiện cộng đồng</h4>{rows}<div class="muted" style="margin-top:8px">'
               'NMI so với CLB chính của từng cầu thủ: cụm Leiden và Louvain khớp với đội bóng.</div></div>')

    section('Các cộng đồng', 'tóm tắt do Qwen3-4B viết từ dữ kiện tính trên đồ thị')
    if summaries:
        groups = summaries['communities']
        for i in range(0, len(groups), 2):
            cols = st.columns(2, gap='medium')
            for col, c in zip(cols, groups[i:i + 2]):
                clubs = ''.join(f'<span class="chip">{esc(n)} · {k}</span>' for n, k in c['main_clubs'][:3])
                col.markdown(f'''<div class="card"><div style="display:flex;justify-content:space-between;align-items:center">
                    <h4>[{c["id"]}] {esc(c["title"])}</h4><span class="chip navy">{c["size"]} người · k = {c["nucleus"]["k"]}</span></div>
                    <div style="margin:4px 0 8px 0">{clubs}</div><div style="font-size:.92rem;color:{NAVY}">{esc(c["summary"])}</div>
                    <div class="muted" style="margin-top:8px">Hạt nhân: {esc(", ".join(c["nucleus"]["members"][:5]))}</div></div>''',
                             unsafe_allow_html=True)
    elif cores:
        st.dataframe(pd.DataFrame([{'Kích thước': n.get('community_size'), 'k hạt nhân': n.get('nucleus_k'),
                                    'CLB chính': ', '.join(c[0] for c in n.get('main_clubs', [])[:2]),
                                    'Tiêu biểu': ', '.join(n.get('nucleus_members', [])[:5])}
                                   for n in cores['teammate'].get('leiden_community_nuclei', [])]), hide_index=True)

    if sna:
        t = cores['teammate'] if cores else None
        section('Lõi mạng và nhân vật trung tâm', f'lõi {t["k_max"]}-core · Spearman(core, bậc) = '
                f'{vn(t["core_degree_spearman"])}' if t else '')
        central = sna['teammate']['central']
        cols = st.columns(3, gap='medium')
        for col, (key, title, fmt_v) in zip(cols, [('degree', 'Bậc (số đồng đội)', lambda v: f'{v}'),
                                                   ('pagerank', 'PageRank', lambda v: vn(v, 4)),
                                                   ('betweenness_sampled_300_sources', 'Trung gian (betweenness)',
                                                    lambda v: vn(v, 4))]):
            items = ''.join(f'<li>{esc(n)} <span>· {fmt_v(v)}</span></li>' for n, v in central[key][:8])
            col.markdown(f'<div class="card rank"><h4>{title}</h4><ol>{items}</ol></div>', unsafe_allow_html=True)


# ---------------------------------------------------------------- portrait
def page_portrait():
    default = all_names.index('Wayne Rooney') if 'Wayne Rooney' in all_names else 0
    name = st.selectbox('🔍 Tìm một cầu thủ, HLV hoặc CLB (gõ vài chữ cái để tìm nhanh)', all_names, index=default)
    info = portrait.entity(graph(), name)
    rels = portrait.relations(graph(), name)
    derived = portrait.derived_counts(graph(), name)
    roles = info['roles'] or ['Person']
    initials = ''.join(w[0] for w in name.split()[:2]).upper()
    chips = ''.join(f'<span class="chip">{KIND_VI.get(r, r)}</span>' for r in roles)
    qid = info['qid']
    wiki = f'<a href="https://www.wikidata.org/wiki/{qid}" target="_blank">Wikidata {qid}</a>' if qid else 'chưa có mã Wikidata'
    aliases = ', '.join((info['aliases'] or [])[:6])
    md(f'''<div class="card"><div class="profile"><div class="avatar">{esc(initials)}</div><div>
        <h2>{esc(name)}</h2><div style="margin-top:6px">{chips} <span class="muted">· {wiki}</span></div>
        <div class="muted" style="margin-top:4px">Tên khác: {esc(aliases) or "—"}</div></div></div></div>''')

    position = None if info['is_club'] else portrait.social_position(graph(), name)
    if info['is_club']:
        kpis([(fmt(derived.get('players', 0)), 'người từng thi đấu', ''), (fmt(len(rels)), 'quan hệ trích từ báo', ''),
              (fmt(derived.get('flow_in', 0)), 'CLB chuyển cầu thủ đến', ''),
              (fmt(derived.get('flow_out', 0)), 'CLB nhận cầu thủ đi', ''),
              (fmt(sum(r['evidence'] or 0 for r in rels)), 'lượt bằng chứng', '')])
    elif position:
        n = position['people_in_network']
        comm = position['community']
        kpis([(position['degree'], 'đồng đội (bậc)', f'hạng {position["degree_rank"]}/{fmt(n)}'),
              (vn(position['pagerank'], 5), 'PageRank', f'hạng {position["pagerank_rank"]}/{fmt(n)}'),
              (position['core'], 'chỉ số lõi k', 'thuộc lõi chính' if position['in_main_core'] else f'k tối đa {position["k_max"]}'),
              (f'#{comm["index"]}' if comm else '—', 'cộng đồng Leiden', f'{comm["size"]} người' if comm else ''),
              (f'{derived.get("coaches", 0)} / {derived.get("players_coached", 0)}', 'HLV đã dẫn dắt / học trò', '')])
    else:
        md('<div class="card muted">Nhân vật này không nằm trong mạng đồng đội (Wikidata không có mốc thời gian sự nghiệp).</div>')

    left, right = st.columns([1.6, 1], gap='large')
    with left:
        section('Mạng quan hệ xung quanh', 'quan hệ từ báo và 12 đồng đội có PageRank cao nhất')
        draw(portrait.ego_edges(graph(), name), focus=(name,))
    with right:
        if position and position['community']:
            nuc = position['community']['nucleus']
            section('Hạt nhân cộng đồng', f'lõi k = {nuc["k"]} trong cộng đồng')
            md('<div class="card">' + ''.join(f'<span class="chip">{esc(m)}</span>' for m in nuc['members'])
               + f'<div class="muted" style="margin-top:8px">{nuc["size"]} người có ít nhất {nuc["k"]} đồng đội cùng '
                 'thuộc hạt nhân: đội hình đã giữ cộng đồng này lại với nhau.</div></div>')
        section('Tóm lược quan hệ', f'{len(rels)} cạnh trích từ báo')
        by_rel = {}
        for r in rels:
            by_rel[r['relation']] = by_rel.get(r['relation'], 0) + 1
        md('<div class="card">' + (''.join(f'<div class="cmp"><span>{REL_VI.get(k, k)}</span><b>{v}</b></div>'
                                           for k, v in sorted(by_rel.items(), key=lambda kv: -kv[1]))
                                   or '<span class="muted">Chưa có quan hệ trích từ báo.</span>') + '</div>')

    tab_rel, tab_ev = st.tabs(['Quan hệ trích từ báo', 'Bằng chứng mới nhất'])
    with tab_rel:
        if rels:
            st.dataframe(pd.DataFrame([{'Quan hệ': REL_VI.get(r['relation'], r['relation']) + ('' if r['outgoing'] else ' (bị)'),
                                        'Đối tượng': r['other'], 'Số bằng chứng': r['evidence'],
                                        'Lần đầu': r['first_seen'], 'Gần nhất': r['last_seen']} for r in rels]),
                         hide_index=True, use_container_width=True, height=320,
                         column_config={'Số bằng chứng': st.column_config.ProgressColumn(
                             'Số bằng chứng', min_value=0, max_value=max(r['evidence'] or 0 for r in rels) or 1, format='%d')})
        else:
            md('<div class="card muted">Chưa có quan hệ trích từ báo.</div>')
    with tab_ev:
        for e in portrait.evidence(graph(), name):
            md(f'''<div class="quote"><div class="q">“{esc(e["quote"])}”</div><div class="m">
                <b>{esc(REL_VI.get(e["relation"], e["relation"]))} → {esc(e["other"])}</b> · {esc(e["published"] or "")} ·
                <a href="{esc(e["url"])}" target="_blank">{esc(e["title"] or "bài báo")}</a></div></div>''')


# ---------------------------------------------------------------- question answering
def render_result(result, draw_graph=True):
    params = result.get('params') or {}
    for note in result.get('notes', []):
        st.info(note)
    if not result['ok']:
        st.error(result.get('message', 'Không trả lời được câu hỏi này.'))
    else:
        total = result.get('total')
        with st.container(border=True):
            if total and total > len(result.get('rows') or []):
                st.caption(f'Có {total} kết quả, hiển thị {len(result["rows"])} kết quả đầu (theo thứ tự tên).')
            st.markdown(result['answer'])
    route = result.get('route', 'planner')
    title, note = ROUTE_VI.get(route, ROUTE_VI['planner'])
    with st.expander('🔎 Hệ thống đã suy luận như thế nào', expanded=False):
        ents = ''.join(f'<span class="chip navy">{esc(v)}</span>' for v in params.values()) or '<span class="muted">không có (câu hỏi toàn mạng)</span>'
        md(f'<div class="step"><b>① Thực thể nhận diện</b><br>{ents}</div>'
           f'<div class="step"><b>② Hướng xử lý: {title}</b><br><span class="muted">{note}</span></div>')
        if result.get('tool'):
            md(f'<div class="step"><b>③ Công cụ</b> <code>{esc(result["tool"])}</code> {esc(result.get("args") or "")}</div>')
        if result.get('communities'):
            md('<div class="step"><b>③ Tóm tắt cộng đồng dùng làm ngữ cảnh</b><br>' + ''.join(
                f'<div style="margin-top:6px"><b>[{c["id"]}] {esc(c["title"])}</b> · {c["size"]} người · '
                f'<span class="muted">{esc(c["summary"])}</span></div>' for c in result['communities']) + '</div>')
        if result.get('plan'):
            steps, previous = [], None
            for step in result.get('trace') or []:
                start = params.get(step['from'], step['from'])
                head = f'<b>{esc(start)}</b>' if step['from'] != previous else '↳'
                previous = step['from']
                steps.append(f'<div style="margin-top:4px">{head} → <code>{esc(step["hop"])}</code> '
                             f'<span class="muted">({esc(step["meaning"])})</span>: <b>{step["count"]}</b> thực thể · '
                             f'<span class="muted">vd. {esc(", ".join(step["sample"][:3]))}</span></div>')
            md('<div class="step"><b>③ Kế hoạch và số thực thể sau mỗi bước</b>' + ''.join(steps) + '</div>')
            checks, fast = result.get('checks') or [], result.get('fast') or {}
            badges = ''.join(f'<span class="okbadge">✓ {t}</span>' for t in
                             ['đúng kiểu', 'dùng đủ thực thể', 'đúng vai trò', 'phủ từ khoá', 'có kết quả', 'đúng loại đáp án']) \
                if not checks else ''.join(f'<span class="warnbadge">⚠ {p[:2]} {CHECK_VI.get(p[:2], "")}</span>' for p in checks)
            esc_note = ''
            if result.get('escalated'):
                esc_note = ('<div class="muted" style="margin-top:6px">Kế hoạch nhanh bị phát hiện lỗi ('
                            + esc('; '.join(f'{p[:2]} {CHECK_VI.get(p[:2], "")}' for p in fast.get('problems') or []))
                            + ') nên đã lập lại bằng chế độ suy nghĩ.</div>')
            md(f'<div class="step"><b>④ Kiểm tra tự động</b><br>{badges}{esc_note}</div>')
            st.code(result.get('query') or '', language='cypher')
    if draw_graph and result.get('edges'):
        st.markdown('**Đồ thị con giải thích câu trả lời**')
        draw(result['edges'], focus=tuple(params.values()), height=460)


def page_qa():
    hero('Hỏi đáp đa bước', 'Đặt câu hỏi bằng tiếng Việt. Qwen3-4B lập kế hoạch đi qua các quan hệ, hệ thống kiểm tra '
         'tự động rồi trả lời kèm bằng chứng từ báo và đồ thị con giải thích.',
         ['Lập kế hoạch bước nhảy', 'Kiểm tra V0–V5', 'Suy nghĩ khi cần', 'Tóm tắt cộng đồng'])
    history = st.session_state.setdefault('history', [])
    if llm is None:
        md('<div class="card"><h4>Mô hình Qwen3-4B chưa bật</h4><div class="muted">Phần hỏi đáp cần server trên Kaggle. '
           'Bật notebook phục vụ (khoảng 8–10 phút), rồi bấm “Thử kết nối lại” ở thanh bên. Các trang Tổng quan và '
           'Chân dung vẫn dùng được.</div></div>')
    if not history:
        md('<div class="sec"><h2>Thử một câu hỏi mẫu</h2><span>bấm để hỏi ngay</span></div>')
        cols = st.columns(2, gap='small')
        for i, q in enumerate(EXAMPLES):
            if cols[i % 2].button(q, key=f'ex{i}', use_container_width=True, disabled=llm is None):
                st.session_state.pending = q
                st.rerun()
    for i, item in enumerate(history):
        with st.chat_message('user', avatar='🧑'):
            st.markdown(item['question'])
        with st.chat_message('assistant', avatar='⚽'):
            render_result(item['result'], draw_graph=i == len(history) - 1)
    question = st.chat_input('Ví dụ: Các HLV từng huấn luyện Bukayo Saka đã dẫn dắt những CLB nào?', disabled=llm is None)
    question = question or st.session_state.pop('pending', None)
    if question and llm is not None:
        with st.chat_message('user', avatar='🧑'):
            st.markdown(question)
        with st.chat_message('assistant', avatar='⚽'):
            with st.status('Đang liên kết thực thể, lập kế hoạch và truy vấn đồ thị…', expanded=False) as status:
                result = ask(llm, graph(), question)
                status.update(label='Đã xong', state='complete')
        history.append({'question': question, 'result': result})
        st.session_state.history = history[-6:]
        st.rerun()
    if history and st.button('🗑  Xoá hội thoại'):
        st.session_state.history = []
        st.rerun()


# ---------------------------------------------------------------- about
def page_about():
    hero('Giới thiệu hệ thống', 'Đồ án cuối kỳ môn Phân tích mạng phương tiện xã hội trong kinh doanh · Nhóm 14 · '
         'Trường Đại học Công nghệ – ĐHQGHN.', ['Lê Minh Quân · 23020563', 'Bùi Huyền Mi · 23020549', 'GV: TS. Trần Mai Vũ'])
    steps = [('1', 'Thu thập', '28.746 bài ứng viên → 6.576 bài sạch từ VnExpress, Nhân Dân, Việt Nam News, Bóng Đá+.'),
             ('2', 'Gán nhãn', 'Gemini 3 Flash tạo dữ liệu huấn luyện: thực thể, quan hệ, câu bằng chứng nguyên văn.'),
             ('3', 'Trích xuất', 'Qwen3-4B fine-tune bằng LoRA trên 2 GPU T4 đọc toàn bộ 6.843 đoạn văn.'),
             ('4', 'Liên kết & lọc', 'Wikidata xác định danh tính; bỏ cạnh người–CLB mà lịch sử thi đấu mâu thuẫn.'),
             ('5', 'Neo4j', 'Nút, cạnh, câu bằng chứng và bài báo nguồn; ba mạng chiếu cho phân tích mạng xã hội.')]
    cols = st.columns(5, gap='small')
    for col, (n, t, d) in zip(cols, steps):
        col.markdown(f'<div class="card" style="min-height:190px"><span class="chip navy">{n}</span><h4 style="margin-top:8px">'
                     f'{t}</h4><div class="muted">{d}</div></div>', unsafe_allow_html=True)
    section('Hướng dẫn sử dụng')
    md('<div class="card"><div class="cmp"><span><b>📊 Tổng quan mạng</b></span><span>số liệu toàn mạng, thế giới nhỏ, '
       'cộng đồng, lõi, nhân vật trung tâm</span></div><div class="cmp"><span><b>🧑 Chân dung một nút</b></span>'
       '<span>chọn một người hoặc CLB để xem vị trí trong mạng, mạng ego và bằng chứng</span></div>'
       '<div class="cmp" style="border:none"><span><b>💬 Hỏi đáp đa bước</b></span><span>hỏi bằng tiếng Việt; '
       'xem đường suy luận và đồ thị con</span></div></div>')
    md('<div class="muted">Mã nguồn và dữ liệu: <a href="https://github.com/minquanle/premier-league-graph" '
       'target="_blank">github.com/minquanle/premier-league-graph</a></div>')


{'📊': page_overview, '🧑': page_portrait, '💬': page_qa, 'ℹ️': page_about}[page.split()[0]]()
