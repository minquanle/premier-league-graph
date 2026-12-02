"""Premier League Graph: network overview, node portrait and multi-hop question answering.

Run:  .venv/Scripts/python.exe -m streamlit run app/streamlit_app.py
Needs Neo4j (docker compose up -d) and, for questions, the Qwen3-4B endpoint served from Kaggle.

Design: minimalist, after shadcn/ui and Vercel Geist: white surfaces, a neutral zinc scale, 1px hairline
borders, one teal accent used sparingly, Inter with tight tracking on headings, and Material icons
in the navigation (Streamlit's own recommendation over emoji).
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
ASSETS = Path(__file__).resolve().parent / 'assets'
sys.path.insert(0, str(ROOT / 'src'))
from player_graph.chatbot import portrait  # noqa: E402
from player_graph.chatbot.backend import KaggleClient  # noqa: E402
from player_graph.chatbot.conversation import ConversationService  # noqa: E402
from player_graph.chatbot.query import Graph  # noqa: E402

# zinc scale and one accent
INK, BODY, MUTED, FAINT, LINE, SOFT = '#09090B', '#3F3F46', '#71717A', '#A1A1AA', '#E4E4E7', '#F4F4F5'
ACCENT, ACCENT_D = '#0D9488', '#0F766E'
KIND_COLOR = {'Club': '#18181B', 'Player': ACCENT, 'Coach': '#D97706', 'Agent': '#8B5CF6', 'Person': FAINT}
KIND_VI = {'Club': 'CLB', 'Player': 'Cầu thủ', 'Coach': 'HLV', 'Agent': 'Người đại diện', 'Person': 'Nhân vật'}
REL_VI = {'PLAYS_FOR': 'thi đấu cho', 'MANAGES': 'dẫn dắt', 'TEAMMATE_OF': 'đồng đội', 'PLAYED_UNDER': 'chơi dưới quyền',
          'TRANSFERRED_TO': 'chuyển đến', 'LOANED_TO': 'cho mượn tới', 'CRITICIZES': 'chỉ trích',
          'CONFLICTS_WITH': 'mâu thuẫn', 'APPOINTED_MANAGER_OF': 'được bổ nhiệm HLV',
          'DISMISSED_MANAGER': 'sa thải HLV', 'REPRESENTS': 'đại diện cho', 'EXTENDED_CONTRACT_WITH': 'gia hạn với',
          'NEGOTIATES_TO_SIGN': 'đàm phán chiêu mộ', 'RESIGNED_FROM': 'từ chức', 'TRANSFER_FLOW': 'dòng chuyển nhượng'}
CHECK_VI = {'V0': 'bước nhảy không khớp loại thực thể', 'V1': 'bỏ quên một thực thể trong câu hỏi',
            'V2': 'vai trò không khớp, có thể ngược chiều quan hệ', 'V3': 'câu hỏi nhắc một quan hệ mà kế hoạch không có',
            'V4': 'kế hoạch không trả về kết quả nào', 'V5': 'loại đáp án không khớp với câu hỏi'}
ROUTE_VI = {'analytics': ('Công cụ phân tích mạng', 'PageRank, lõi k-core, cộng đồng hoặc đường đi đồng đội'),
            'global': ('Tóm tắt cộng đồng', 'GraphRAG toàn mạng: trả lời từ tóm tắt các cộng đồng Leiden'),
            'planner': ('Lập kế hoạch nhiều bước', 'GraphRAG cục bộ: Qwen3-4B chọn bước nhảy, code biên dịch Cypher')}
EXAMPLES = ['HLV nào từng huấn luyện các đồng đội của Wayne Rooney?',
            'Có bao nhiêu cầu thủ từng chơi cho cả Arsenal lẫn Chelsea?',
            'Các HLV từng huấn luyện Bukayo Saka đã dẫn dắt những CLB nào?',
            'Trong số cầu thủ từng khoác áo Chelsea, ai từng được José Mourinho huấn luyện?',
            'Mạng đồng đội chia thành những cộng đồng nào?',
            'Harry Kane và Mohamed Salah nối với nhau qua những ai?']

st.set_page_config(page_title='Premier League Graph', page_icon=str(ASSETS / 'icon.svg'), layout='wide')
st.logo(str(ASSETS / 'logo.svg'), icon_image=str(ASSETS / 'icon.svg'))
st.markdown(f'''<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');
html, body, .stApp, [data-testid="stMarkdownContainer"], [data-testid="stSidebar"], button, input, textarea {{
  font-family: 'Inter', system-ui, -apple-system, 'Segoe UI', sans-serif; }}
.stApp {{ background: #FFFFFF; }}
header[data-testid="stHeader"] {{ background: rgba(255,255,255,.85); backdrop-filter: blur(8px); }}
.stDeployButton, [data-testid="stAppDeployButton"], [data-testid="stDecoration"], #MainMenu, footer {{ display: none !important; }}
.block-container {{ max-width: 1180px; padding-top: 2.6rem; padding-bottom: 5rem; }}
section[data-testid="stSidebar"] {{ background: #FAFAFA; border-right: 1px solid {LINE}; }}
h1, h2, h3, h4 {{ color: {INK}; letter-spacing: -0.02em; }}
.ph {{ margin: 0 0 28px 0; }}
.ph .eb {{ font-size: .74rem; font-weight: 600; color: {ACCENT_D}; letter-spacing: .06em; text-transform: uppercase; }}
.ph h1 {{ font-size: 1.85rem; font-weight: 650; margin: .3rem 0 .35rem 0; padding: 0; letter-spacing: -0.025em; }}
.ph p {{ color: {MUTED}; font-size: .97rem; margin: 0; max-width: 720px; line-height: 1.55; }}
.stats {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(128px, 1fr)); gap: 12px; margin: 0 0 8px 0; }}
.stat {{ border: 1px solid {LINE}; border-radius: 12px; padding: 14px 16px; background: #fff; }}
.stat .l {{ font-size: .78rem; color: {MUTED}; font-weight: 500; }}
.stat .v {{ font-size: 1.55rem; font-weight: 650; color: {INK}; letter-spacing: -0.02em; margin-top: 6px;
  font-variant-numeric: tabular-nums; line-height: 1.15; }}
.stat .s {{ font-size: .76rem; color: {FAINT}; margin-top: 3px; }}
.sh {{ display: flex; justify-content: space-between; align-items: baseline; gap: 16px; margin: 40px 0 14px 0;
  padding-bottom: 10px; border-bottom: 1px solid {SOFT}; }}
.sh h3 {{ font-size: 1.02rem; font-weight: 600; margin: 0; padding: 0; }}
.sh span {{ font-size: .84rem; color: {MUTED}; text-align: right; }}
.card {{ border: 1px solid {LINE}; border-radius: 12px; padding: 18px 20px; background: #fff; margin-bottom: 12px; }}
.card h4 {{ font-size: .95rem; font-weight: 600; margin: 0 0 6px 0; padding: 0; }}
.muted {{ color: {MUTED}; font-size: .86rem; line-height: 1.55; }}
.body {{ color: {BODY}; font-size: .9rem; line-height: 1.6; }}
.clamp {{ display: -webkit-box; -webkit-line-clamp: 4; -webkit-box-orient: vertical; overflow: hidden; }}
.badge {{ display: inline-flex; align-items: center; border: 1px solid {LINE}; border-radius: 999px; padding: 2px 10px;
  font-size: .74rem; font-weight: 500; color: {BODY}; background: #fff; margin: 0 6px 6px 0; white-space: nowrap; }}
.badge.solid {{ background: {INK}; color: #fff; border-color: {INK}; }}
.badge.accent {{ background: #F0FDFA; color: {ACCENT_D}; border-color: #CCFBF1; }}
.kv {{ display: flex; justify-content: space-between; gap: 12px; padding: 9px 0; border-bottom: 1px solid {SOFT}; font-size: .88rem; }}
.kv:last-child {{ border-bottom: none; }}
.kv span {{ color: {MUTED}; }} .kv b {{ font-weight: 600; color: {INK}; font-variant-numeric: tabular-nums; text-align: right; }}
.big {{ font-size: 2.4rem; font-weight: 650; letter-spacing: -0.03em; color: {INK}; line-height: 1; font-variant-numeric: tabular-nums; }}
.rank {{ list-style: none; padding: 0; margin: 0; counter-reset: r; }}
.rank li {{ counter-increment: r; display: flex; gap: 10px; padding: 8px 0; border-bottom: 1px solid {SOFT}; font-size: .88rem; }}
.rank li:last-child {{ border-bottom: none; }}
.rank li::before {{ content: counter(r); width: 18px; color: {FAINT}; font-variant-numeric: tabular-nums; }}
.rank li b {{ font-weight: 500; flex: 1; color: {INK}; }} .rank li span {{ color: {MUTED}; font-variant-numeric: tabular-nums; }}
.profile {{ display: flex; gap: 16px; align-items: center; margin-bottom: 24px; }}
.avatar {{ width: 56px; height: 56px; border-radius: 50%; background: {SOFT}; border: 1px solid {LINE}; display: flex;
  align-items: center; justify-content: center; font-weight: 600; color: {INK}; font-size: 1.05rem; flex-shrink: 0; }}
.profile h1 {{ font-size: 1.7rem; font-weight: 650; margin: 0 0 6px 0; padding: 0; letter-spacing: -0.025em; }}
.profile a {{ color: {MUTED}; text-decoration: none; border-bottom: 1px dotted {FAINT}; }}
.quote {{ border-left: 2px solid {ACCENT}; padding: 2px 0 2px 14px; margin: 0 0 18px 0; }}
.quote .q {{ color: {INK}; font-size: .92rem; line-height: 1.6; }}
.quote .m {{ color: {MUTED}; font-size: .78rem; margin-top: 5px; }} .quote .m a {{ color: {MUTED}; }}
.step {{ display: flex; gap: 12px; padding: 11px 0; border-bottom: 1px solid {SOFT}; }}
.step:last-child {{ border-bottom: none; }}
.step .n {{ width: 22px; height: 22px; border-radius: 50%; border: 1px solid {LINE}; font-size: .72rem; display: flex;
  align-items: center; justify-content: center; color: {MUTED}; flex-shrink: 0; margin-top: 1px; }}
.step .t {{ font-size: .88rem; color: {INK}; line-height: 1.55; }} .step .t .muted {{ font-size: .82rem; }}
.step code {{ background: {SOFT}; color: {ACCENT_D}; border-radius: 6px; padding: 1px 6px; font-size: .8rem; }}
.check {{ display: inline-flex; gap: 6px; align-items: center; font-size: .78rem; color: {BODY}; margin: 4px 12px 0 0; }}
.check i {{ width: 6px; height: 6px; border-radius: 50%; background: #10B981; display: inline-block; }}
.check.warn i {{ background: #F59E0B; }}
.status {{ font-size: .8rem; color: {BODY}; display: flex; align-items: center; gap: 8px; padding: 3px 0; }}
.status i {{ width: 7px; height: 7px; border-radius: 50%; display: inline-block; }}
.status i.ok {{ background: #10B981; }} .status i.off {{ background: #F59E0B; }}
.empty {{ text-align: center; padding: 40px 0 26px 0; }}
.empty h2 {{ font-size: 1.65rem; font-weight: 650; letter-spacing: -0.025em; margin: 0 0 8px 0; padding: 0; }}
.empty p {{ color: {MUTED}; margin: 0; }}
.legend {{ display: flex; gap: 16px; flex-wrap: wrap; font-size: .78rem; color: {MUTED}; margin-top: 8px; }}
.legend i {{ display: inline-block; width: 8px; height: 8px; border-radius: 50%; margin-right: 6px; }}
.notice {{ border: 1px solid #FDE68A; background: #FFFBEB; color: #92400E; border-radius: 12px; padding: 12px 16px;
  font-size: .86rem; margin-bottom: 20px; line-height: 1.55; }}
.stButton > button {{ border-radius: 10px; border: 1px solid {LINE}; background: #fff; color: {INK}; font-weight: 500;
  justify-content: flex-start; text-align: left; padding: .55rem .9rem; box-shadow: none; }}
.stButton > button:hover {{ border-color: {FAINT}; background: #FAFAFA; color: {INK}; }}
.stButton > button p {{ font-size: .88rem; }}
[data-testid="stExpander"] details {{ border: 1px solid {LINE}; border-radius: 12px; }}
[data-testid="stExpander"] summary p {{ font-size: .88rem; font-weight: 500; }}
[data-testid="stChatMessage"] {{ background: transparent; padding: .4rem 0; }}
[data-testid="stVerticalBlockBorderWrapper"] {{ border-radius: 12px; }}
[data-baseweb="tab-list"] {{ gap: 20px; }}
[data-baseweb="tab"] p {{ font-size: .9rem; font-weight: 500; }}
</style>''', unsafe_allow_html=True)


# ---------------------------------------------------------------- small building blocks
def md(text):
    st.markdown(text, unsafe_allow_html=True)


def esc(text):
    return html.escape(str(text if text is not None else ''))


def fmt(n):
    return f'{n:,}'.replace(',', '.')


def vn(x, digits=None):
    """Vietnamese decimal comma."""
    text = f'{x:.{digits}f}' if digits is not None else str(x)
    return text.replace('.', ',')


def header(title, desc, eyebrow=''):
    md(f'<div class="ph">' + (f'<div class="eb">{esc(eyebrow)}</div>' if eyebrow else '')
       + f'<h1>{esc(title)}</h1><p>{desc}</p></div>')


def section(title, note=''):
    md(f'<div class="sh"><h3>{esc(title)}</h3><span>{note}</span></div>')


def stats(items):
    md('<div class="stats">' + ''.join(
        f'<div class="stat"><div class="l">{esc(l)}</div><div class="v">{esc(v)}</div>'
        + (f'<div class="s">{esc(s)}</div>' if s else '') + '</div>' for l, v, s in items) + '</div>')


def badges(items, tone=''):
    return ''.join(f'<span class="badge {tone}">{esc(i)}</span>' for i in items)


# ---------------------------------------------------------------- data access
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
    run = g.run('MATCH (n:FootballEntity) RETURN n.dataset_id AS run LIMIT 1')[0]['run']
    return len(nodes), kinds, edges, [r['name'] for r in names], run


def draw(edges, focus=(), height=520):
    """Interactive graph of (source, relation, target) edges; focus nodes are drawn larger."""
    if not edges:
        md('<div class="muted">Không có cạnh nào để vẽ.</div>')
        return
    names = {n for a, _, b in edges for n in (a, b)}
    kinds = portrait.node_kinds(graph(), names)
    net = Network(height=f'{height}px', width='100%', directed=True, bgcolor='#FFFFFF', cdn_resources='remote')
    for n in names:
        kind = kinds.get(n, 'Person')
        big = n in focus
        net.add_node(n, label=n, color={'background': KIND_COLOR[kind], 'border': '#FFFFFF',
                                        'highlight': {'background': KIND_COLOR[kind], 'border': INK}},
                     size=24 if big else 11, borderWidth=3 if big else 2, title=f'{n} · {KIND_VI[kind]}', shape='dot',
                     font={'size': 16 if big else 12, 'color': INK if big else BODY, 'face': 'Inter, Segoe UI, Arial'})
    for a, rel, b in edges:
        undirected = rel == 'TEAMMATE_OF'
        net.add_edge(a, b, title=REL_VI.get(rel, rel), color={'color': '#D4D4D8' if undirected else '#A1A1AA',
                                                              'highlight': ACCENT},
                     arrows='' if undirected else {'to': {'enabled': True, 'scaleFactor': .5}},
                     width=1 if undirected else 1.4, smooth={'type': 'continuous'})
    net.set_options(json.dumps({'physics': {'solver': 'forceAtlas2Based',
                                            'forceAtlas2Based': {'gravitationalConstant': -70, 'springLength': 120},
                                            'stabilization': {'iterations': 300, 'fit': True}},
                                'interaction': {'hover': True, 'tooltipDelay': 60, 'navigationButtons': False}}))
    page = net.generate_html().replace(
        'network = new vis.Network(container, data, options);',
        'network = new vis.Network(container, data, options);'
        # Hidden containers have zero size: fit whenever layout settles or the canvas gets its real size.
        ' function refit() { if (container.clientWidth > 0) network.fit({animation: false}); }'
        ' network.on("stabilized", refit);'
        ' network.once("stabilizationIterationsDone", function () { network.setOptions({physics: false}); refit(); });'
        ' new ResizeObserver(function () { refit(); setTimeout(refit, 700); setTimeout(refit, 2000); }).observe(container);')
    page = page.replace('<body>', '<body style="margin:0"><style>#mynetwork{border:none !important;} .card{border:none !important;}'
                                  'div.vis-tooltip{font-family:Inter,Segoe UI,Arial;font-size:12px;border-radius:8px;'
                                  'border:1px solid #E4E4E7;background:#fff;box-shadow:0 4px 12px rgba(0,0,0,.06)}</style>', 1)
    components.html(page, height=height + 8)
    md('<div class="legend">' + ''.join(f'<span><i style="background:{c}"></i>{KIND_VI[k]}</span>'
                                        for k, c in KIND_COLOR.items() if k != 'Person') + '</div>')


# ---------------------------------------------------------------- shared state
try:
    TOTAL, KINDS, EDGE_COUNTS, ALL_NAMES, RUN = counts()
except Exception:
    TOTAL = None
EXTRACTED = [r for r in EDGE_COUNTS if r['relation'] not in portrait.DERIVED] if TOTAL else []
DERIVED_ROWS = {r['relation']: r['n'] for r in EDGE_COUNTS if r['relation'] in portrait.DERIVED} if TOTAL else {}


# ---------------------------------------------------------------- pages
def page_overview():
    sna, cores = report(f'sna_{RUN}.json'), report(f'cores_{RUN}.json')
    summaries = report(f'community_summaries_{RUN}.json')
    sw = sna['teammate']['small_world'] if sna else None
    t = cores['teammate'] if cores else None
    header('Tổng quan mạng', 'Cầu thủ, huấn luyện viên, người đại diện và câu lạc bộ quanh Ngoại hạng Anh, trích từ '
           'báo chí tiếng Việt và tiếng Anh bằng Qwen3-4B, liên kết với Wikidata.', 'Premier League Graph')
    stats([('Nút', fmt(TOTAL), f'{fmt(KINDS["Club"])} câu lạc bộ'),
           ('Cạnh trích từ báo', fmt(sum(r['n'] for r in EXTRACTED)), f'{len(EXTRACTED)} loại quan hệ'),
           ('Cầu thủ', fmt(KINDS['Player']), f'{fmt(KINDS["Coach"])} HLV · {fmt(KINDS["Agent"])} đại diện'),
           ('Cạnh từ Wikidata', fmt(sum(DERIVED_ROWS.values())), 'mạng chiếu cho SNA'),
           ('Thế giới nhỏ σ', vn(sw['sigma']) if sw else '—', 'σ > 1'),
           ('Lõi k-core', f'k = {t["k_max"]}' if t else '—', f'{fmt(t["main_core"]["size"])} người' if t else '')])

    left, right = st.columns([1.25, 1], gap='large')
    with left:
        section('Quan hệ trích từ báo chí', 'mỗi cạnh có câu bằng chứng')
        frame = pd.DataFrame([{'Quan hệ': REL_VI.get(r['relation'], r['relation']), 'Số cạnh': r['n']} for r in EXTRACTED])
        bars = alt.Chart(frame).mark_bar(cornerRadiusEnd=4, size=14, color=ACCENT).encode(
            x=alt.X('Số cạnh:Q', title=None, axis=None), y=alt.Y('Quan hệ:N', sort='-x', title=None),
            tooltip=['Quan hệ', 'Số cạnh'])
        labels = bars.mark_text(align='left', dx=6, color=MUTED, fontSize=11).encode(text='Số cạnh:Q')
        st.altair_chart((bars + labels).properties(height=360).configure_view(strokeWidth=0)
                        .configure_axis(grid=False, domain=False, ticks=False, labelColor=BODY, labelFontSize=12,
                                        labelFont='Inter', labelPadding=8, labelLimit=220), use_container_width=True)
    with right:
        if sw:
            section('Mạng đồng đội', f'{fmt(sw["nodes"])} người · {fmt(sw["edges"])} cạnh')
            md(f'''<div class="card"><div style="display:flex;justify-content:space-between;align-items:flex-end;margin-bottom:10px">
                <div><div class="muted">Hệ số thế giới nhỏ</div><div class="big">σ {vn(sw["sigma"])}</div></div>
                <span class="badge accent">thế giới nhỏ</span></div>
                <div class="kv"><span>Đường đi trung bình L</span><b>{vn(sw["L"])} · ngẫu nhiên {vn(sw["L_random"])}</b></div>
                <div class="kv"><span>Hệ số phân cụm C</span><b>{vn(sw["C"])} · ngẫu nhiên {vn(sw["C_random"])}</b></div>
                <div class="kv"><span>Bậc trung bình</span><b>{vn(sw["average_degree"])}</b></div>
                <div class="kv"><span>ω (xấp xỉ)</span><b>{vn(sw["omega_approx"])}</b></div></div>''')
            comm = sna['teammate']['communities']
            rows = ''.join(f'<div class="kv"><span>{esc(k.replace("_", " ").title())}</span><b>{v["communities"]} cụm · '
                           f'Q {vn(v["modularity"], 3)}' + (f' · NMI {vn(v["nmi_with_main_club"], 3)}' if 'nmi_with_main_club' in v else '')
                           + '</b></div>' for k, v in comm.items() if isinstance(v, dict) and 'modularity' in v)
            md(f'<div class="card"><h4>Phát hiện cộng đồng</h4>{rows}</div>')
    if DERIVED_ROWS:
        md('<div class="muted">Mạng chiếu từ mốc thời gian sự nghiệp trên Wikidata: '
           + ' · '.join(f'{REL_VI[k]} {fmt(v)}' for k, v in DERIVED_ROWS.items()) + '</div>')

    if summaries:
        groups = summaries['communities']
        section('Cộng đồng', f'{len(groups)} cụm Leiden · tóm tắt do Qwen3-4B viết từ dữ kiện tính trên đồ thị')
        for i in range(0, len(groups), 3):
            cols = st.columns(3, gap='small')
            for col, c in zip(cols, groups[i:i + 3]):
                col.markdown(f'''<div class="card" style="height:224px;overflow:hidden">
                    <div style="display:flex;justify-content:space-between;align-items:center;gap:8px">
                      <h4>{esc(c["title"].replace("Cộng đồng ", ""))}</h4><span class="muted" style="font-size:.76rem">{c["id"]}</span></div>
                    <div style="margin:6px 0 8px 0">{badges([f'{c["size"]} người', f'hạt nhân k = {c["nucleus"]["k"]}'])}</div>
                    <div class="body clamp">{esc(c["summary"])}</div>
                    <div class="muted" style="margin-top:10px;font-size:.78rem;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">{esc(" · ".join(n for n, _ in c["main_clubs"][:3]))}</div>
                    </div>''', unsafe_allow_html=True)

    if sna:
        section('Nhân vật trung tâm', f'lõi chính {t["k_max"]}-core · Spearman(lõi, bậc) {vn(t["core_degree_spearman"])}'
                if t else 'mạng đồng đội')
        central = sna['teammate']['central']
        cols = st.columns(3, gap='small')
        for col, (key, title, f) in zip(cols, [('degree', 'Bậc · số đồng đội', lambda v: f'{v}'),
                                               ('pagerank', 'PageRank', lambda v: vn(v, 4)),
                                               ('betweenness_sampled_300_sources', 'Trung gian', lambda v: vn(v, 4))]):
            items = ''.join(f'<li><b>{esc(n)}</b><span>{f(v)}</span></li>' for n, v in central[key][:8])
            col.markdown(f'<div class="card"><h4>{title}</h4><ol class="rank">{items}</ol></div>', unsafe_allow_html=True)


def page_portrait():
    default = ALL_NAMES.index('Wayne Rooney') if 'Wayne Rooney' in ALL_NAMES else 0
    name = st.selectbox('Tìm cầu thủ, HLV hoặc CLB', ALL_NAMES, index=default, placeholder='Gõ tên để tìm…',
                        label_visibility='collapsed')
    with st.spinner('Đang tính vị trí trong mạng…'):
        info = portrait.entity(graph(), name)
        rels = portrait.relations(graph(), name)
        derived = portrait.derived_counts(graph(), name)
        position = None if info['is_club'] else portrait.social_position(graph(), name)
    roles = info['roles'] or ['Person']
    initials = ''.join(w[0] for w in name.split()[:2]).upper()
    qid = info['qid']
    wiki = f'<a href="https://www.wikidata.org/wiki/{qid}" target="_blank">Wikidata {qid}</a>' if qid else 'chưa có mã Wikidata'
    aliases = ', '.join(a for a in (info['aliases'] or []) if a != name)[:120]
    md(f'''<div class="profile" style="margin-top:18px"><div class="avatar">{esc(initials)}</div><div>
        <h1>{esc(name)}</h1><div>{badges(KIND_VI.get(r, r) for r in roles)}<span class="muted">{wiki}
        {(' · còn gọi là ' + esc(aliases)) if aliases else ''}</span></div></div></div>''')

    if info['is_club']:
        stats([('Người từng thi đấu', fmt(derived.get('players', 0)), ''), ('Quan hệ từ báo', fmt(len(rels)), ''),
               ('CLB chuyển cầu thủ đến', fmt(derived.get('flow_in', 0)), ''),
               ('CLB nhận cầu thủ đi', fmt(derived.get('flow_out', 0)), ''),
               ('Lượt bằng chứng', fmt(sum(r['evidence'] or 0 for r in rels)), '')])
    elif position:
        n, comm = position['people_in_network'], position['community']
        stats([('Đồng đội', position['degree'], f'hạng {position["degree_rank"]} / {fmt(n)}'),
               ('PageRank', vn(position['pagerank'], 5), f'hạng {position["pagerank_rank"]} / {fmt(n)}'),
               ('Chỉ số lõi', f'k = {position["core"]}', 'thuộc lõi chính' if position['in_main_core'] else f'tối đa {position["k_max"]}'),
               ('Cộng đồng', f'#{comm["index"]}' if comm else '—', f'{comm["size"]} người' if comm else ''),
               ('HLV / học trò', f'{derived.get("coaches", 0)} / {derived.get("players_coached", 0)}', '')])
    else:
        md('<div class="notice">Người này không nằm trong mạng đồng đội vì Wikidata không có mốc thời gian sự nghiệp.</div>')

    left, right = st.columns([1.7, 1], gap='large')
    with left:
        section('Mạng quan hệ', 'quan hệ từ báo và 12 đồng đội có PageRank cao nhất')
        with st.container(border=True):
            draw(portrait.ego_edges(graph(), name), focus=(name,), height=470)
    with right:
        if position and position['community']:
            nuc = position['community']['nucleus']
            section('Hạt nhân cộng đồng', f'k = {nuc["k"]}')
            md(f'<div class="card">{badges(nuc["members"])}<div class="muted" style="margin-top:4px">{nuc["size"]} người '
               f'có ít nhất {nuc["k"]} đồng đội cùng trong nhóm: đội hình giữ cộng đồng này lại với nhau.</div></div>')
        by_rel = {}
        for r in rels:
            by_rel[r['relation']] = by_rel.get(r['relation'], 0) + 1
        section('Quan hệ theo loại', f'{len(rels)} cạnh')
        md('<div class="card">' + (''.join(f'<div class="kv"><span>{REL_VI.get(k, k)}</span><b>{v}</b></div>'
                                           for k, v in sorted(by_rel.items(), key=lambda kv: -kv[1]))
                                   or '<div class="muted">Chưa có quan hệ trích từ báo.</div>') + '</div>')

    section('Chi tiết')
    tab_rel, tab_ev = st.tabs(['Quan hệ trích từ báo', 'Bằng chứng mới nhất'])
    with tab_rel:
        if rels:
            st.dataframe(pd.DataFrame([{'Quan hệ': REL_VI.get(r['relation'], r['relation']) + ('' if r['outgoing'] else ' (bị)'),
                                        'Đối tượng': r['other'], 'Bằng chứng': r['evidence'],
                                        'Lần đầu': r['first_seen'], 'Gần nhất': r['last_seen']} for r in rels]),
                         hide_index=True, use_container_width=True, height=320,
                         column_config={'Bằng chứng': st.column_config.ProgressColumn(
                             'Bằng chứng', min_value=0, max_value=max(r['evidence'] or 0 for r in rels) or 1, format='%d')})
        else:
            md('<div class="muted">Chưa có quan hệ trích từ báo.</div>')
    with tab_ev:
        md('<div style="height:8px"></div>')
        for e in portrait.evidence(graph(), name):
            md(f'''<div class="quote"><div class="q">“{esc(e["quote"])}”</div><div class="m">{esc(REL_VI.get(e["relation"], e["relation"]))}
                → {esc(e["other"])} · {esc(e["published"] or "")} · <a href="{esc(e["url"])}" target="_blank">{esc(e["title"] or "bài báo")}</a></div></div>''')


def render_result(result, draw_graph=True):
    if result.get('answer_mode'):
        st.markdown(result.get('answer') or result.get('message', ''))
        for i, choice in enumerate(result.get('choices') or []):
            if st.button(choice, key=f'choice-{result.get("_turn_id")}-{i}'):
                st.session_state.pending = choice
                st.rerun()
        if result.get('sources'):
            with st.expander('Nguồn tham khảo'):
                for source in result['sources']:
                    if source.get('url', '').startswith(('https://', 'http://')):
                        st.markdown(f'[{source.get("id", "Nguồn")}]({source["url"]})')
                        if source.get('quote'):
                            st.caption(source['quote'])
        if result.get('rows') or result.get('parts') or result.get('communities'):
            with st.expander('Xem dữ liệu, bằng chứng và cách tìm câu trả lời'):
                details = {k: v for k, v in result.items() if k != 'answer_mode'}
                render_result(details, draw_graph=draw_graph)
        for i, followup in enumerate(result.get('followups') or []):
            if st.button(followup, key=f'followup-{result.get("_turn_id")}-{i}'):
                st.session_state.pending = followup
                st.rerun()
        return
    if result.get('parts'):
        for i, (part, sub) in enumerate(result['parts']):
            md(f'<div class="muted" style="margin:{"0" if i == 0 else "18px"} 0 6px 0;font-weight:600;color:{INK}">'
               f'{esc(part)}</div>')
            render_result(sub, draw_graph=draw_graph)
        return
    params = result.get('params') or {}
    for note in result.get('notes', []):
        md(f'<div class="notice">{esc(note)}</div>')
    if not result['ok']:
        md(f'<div class="notice">{esc(result.get("message", "Không trả lời được câu hỏi này."))}</div>')
    else:
        total = result.get('total')
        if total and total > len(result.get('rows') or []):
            st.caption(f'{total} kết quả · hiển thị {len(result["rows"])} kết quả đầu theo thứ tự tên')
        st.markdown(result['answer'])
    if draw_graph and result.get('edges'):
        with st.container(border=True):
            draw(result['edges'], focus=tuple(params.values()), height=420)
    route = result.get('route', 'planner')
    title, note = ROUTE_VI.get(route, ROUTE_VI['planner'])
    with st.expander('Cách hệ thống suy luận'):
        ents = badges(params.values(), 'solid') or '<span class="muted">không có · câu hỏi toàn mạng</span>'
        steps = [f'<div class="t">Thực thể nhận diện<div style="margin-top:6px">{ents}</div></div>',
                 f'<div class="t">{esc(title)}<div class="muted">{esc(note)}</div></div>']
        if result.get('tool'):
            steps.append(f'<div class="t">Công cụ <code>{esc(result["tool"])}</code> '
                         f'<span class="muted">{esc(result.get("args") or "")}</span></div>')
        if result.get('communities'):
            steps.append('<div class="t">Tóm tắt dùng làm ngữ cảnh' + ''.join(
                f'<div class="muted" style="margin-top:4px"><b style="color:{INK};font-weight:500">{esc(c["title"])}</b> '
                f'· {c["size"]} người</div>' for c in result['communities']) + '</div>')
        if result.get('plan'):
            hops, previous = [], None
            for s in result.get('trace') or []:
                start = params.get(s['from'], s['from'])
                head = f'<b style="font-weight:500">{esc(start)}</b>' if s['from'] != previous else '<span class="muted">↳</span>'
                previous = s['from']
                hops.append(f'<div style="margin-top:5px">{head} → <code>{esc(s["hop"])}</code> '
                            f'<span class="muted">{esc(s["meaning"])} · {s["count"]} thực thể</span></div>')
            steps.append('<div class="t">Kế hoạch và số thực thể sau mỗi bước' + ''.join(hops) + '</div>')
            checks, fast = result.get('checks') or [], result.get('fast') or {}
            marks = ''.join(f'<span class="check"><i></i>{t}</span>' for t in
                            ['đúng kiểu', 'đủ thực thể', 'đúng vai trò', 'phủ từ khoá', 'có kết quả', 'đúng loại đáp án']) \
                if not checks else ''.join(f'<span class="check warn"><i></i>{p[:2]} {CHECK_VI.get(p[:2], "")}</span>' for p in checks)
            redo = ''
            if result.get('escalated'):
                redo = ('<div class="muted" style="margin-top:6px">Kế hoạch nhanh có lỗi ('
                        + esc('; '.join(f'{p[:2]} {CHECK_VI.get(p[:2], "")}' for p in fast.get('problems') or []))
                        + ') nên được lập lại ở chế độ suy nghĩ.</div>')
            steps.append(f'<div class="t">Kiểm tra tự động<div>{marks}</div>{redo}</div>')
        md(''.join(f'<div class="step"><div class="n">{i + 1}</div>{s}</div>' for i, s in enumerate(steps)))
        if result.get('query'):
            st.code(result['query'], language='cypher')


@st.cache_resource
def conversation_service():
    return ConversationService()


def page_qa():
    llm = client()
    service = conversation_service()
    if 'conversation_id' not in st.session_state:
        st.session_state.conversation_id = service.store.create()['id']
    sessions = service.store.list()
    session_ids = [s['id'] for s in sessions]
    titles = {s['id']: s['title'] for s in sessions}
    if st.session_state.conversation_id not in session_ids:
        st.session_state.conversation_id = session_ids[0] if session_ids else service.store.create()['id']
        st.rerun()
    selector, new_button = st.columns([4, 1])
    with selector:
        selected = st.selectbox('Cuộc trò chuyện đã lưu', session_ids,
                                index=session_ids.index(st.session_state.conversation_id), format_func=lambda x: titles[x])
        if selected != st.session_state.conversation_id:
            st.session_state.conversation_id = selected
            st.rerun()
    if new_button.button('Trò chuyện mới', icon=':material/add:'):
        st.session_state.conversation_id = service.store.create()['id']
        st.rerun()
    saved = service.store.get(st.session_state.conversation_id)
    history = [{'question': t['question'], 'result': {**t['result'], '_turn_id': t['id']}} for t in saved['turns']]
    focus = ', '.join(x['name'] for x in saved['memory'].get('focus', []))
    st.caption(f'Đang nói về {focus} · Ngữ cảnh được lưu trong cuộc trò chuyện này.' if focus else 'Mình nhớ ngữ cảnh trong từng cuộc trò chuyện, kể cả khi bạn tải lại trang.')
    _, mid, _ = st.columns([1, 6, 1])
    with mid:
        if not history:
            md('<div class="empty"><h2>Hỏi về mạng bóng đá</h2><p>Câu hỏi tiếng Việt, đi qua nhiều quan hệ. Mỗi câu '
               'trả lời có thể nối tiếp ngữ cảnh trước đó và kèm nguồn để bạn tìm hiểu thêm.</p></div>')
        if llm is None:
            md('<div class="notice">Mô hình Qwen3-4B chưa bật. Hãy chạy notebook phục vụ trên Kaggle (khoảng 8–10 phút) '
               'rồi bấm <b>Kết nối lại</b> ở thanh bên. Hai trang còn lại vẫn dùng được.</div>')
        if not history:
            cols = st.columns(2, gap='small')
            for i, q in enumerate(EXAMPLES):
                if cols[i % 2].button(q, key=f'ex{i}', use_container_width=True):
                    st.session_state.pending = q
                    st.rerun()
        for i, item in enumerate(history):
            with st.chat_message('user'):
                st.markdown(item['question'])
            with st.chat_message('assistant'):
                render_result(item['result'], draw_graph=i == len(history) - 1)
        if history:
            if st.button('Cuộc hội thoại mới', icon=':material/add:'):
                st.session_state.conversation_id = service.store.create()['id']
                st.rerun()
    question = st.chat_input('Bạn muốn tìm hiểu điều gì? Có thể hỏi tiếp theo câu trước…', max_chars=4000)
    question = question or st.session_state.pop('pending', None)
    if question:
        with mid:
            with st.chat_message('user'):
                st.markdown(question)
            with st.chat_message('assistant'):
                with st.status('Mình đang xem lại ngữ cảnh và tìm thông tin cho bạn…') as status:
                    result = service.respond(question, st.session_state.conversation_id, client=llm, graph=graph)
                    status.update(label='Đã xong', state='complete')
        st.rerun()


def page_about():
    header('Giới thiệu', 'Đồ án cuối kỳ môn Phân tích mạng phương tiện xã hội trong kinh doanh, Nhóm 14, Trường Đại học '
           'Công nghệ – ĐHQGHN. Giảng viên: TS. Trần Mai Vũ.', 'Về dự án')
    stats([('Bài báo', '6.169', 'tiếng Việt và tiếng Anh'), ('Độ chính xác cạnh', '93,1%', 'KTC 95%: 90,8–95,5%'),
           ('Mô hình', 'Qwen3-4B', 'trích xuất và hỏi đáp'), ('Hỏi đáp giữ riêng', '97/100', 'trung vị 1,8 giây')])
    section('Quy trình')
    steps = [('Thu thập', '28.746 bài ứng viên, còn 6.576 bài sạch từ VnExpress, Nhân Dân, Việt Nam News, Bóng Đá+.'),
             ('Gán nhãn', 'Gemini 3 Flash tạo dữ liệu huấn luyện: thực thể, quan hệ, câu bằng chứng nguyên văn.'),
             ('Trích xuất', 'Qwen3-4B fine-tune LoRA trên 2 GPU T4 đọc toàn bộ 6.843 đoạn văn.'),
             ('Liên kết, lọc', 'Wikidata xác định danh tính; bỏ cạnh người–CLB mà lịch sử thi đấu mâu thuẫn.'),
             ('Lưu trữ', 'Neo4j: nút, cạnh, câu bằng chứng, bài báo nguồn và ba mạng chiếu cho SNA.')]
    cols = st.columns(5, gap='small')
    for i, (col, (t, d)) in enumerate(zip(cols, steps)):
        col.markdown(f'<div class="card" style="min-height:200px"><div class="muted" style="font-size:.74rem">0{i + 1}</div>'
                     f'<h4 style="margin-top:6px">{t}</h4><div class="muted">{d}</div></div>', unsafe_allow_html=True)
    section('Nhóm thực hiện')
    md(f'''<div class="card"><div class="kv"><span>Lê Minh Quân · 23020563</span><b>Dữ liệu, gán nhãn, fine-tune Qwen3-4B</b></div>
        <div class="kv"><span>Bùi Huyền Mi · 23020549</span><b>Neo4j, liên kết Wikidata, phân tích mạng, báo cáo</b></div>
        <div class="kv"><span>Mã nguồn và dữ liệu</span><b><a href="https://github.com/minquanle/premier-league-graph"
        target="_blank" style="color:{INK}">github.com/minquanle/premier-league-graph</a></b></div></div>''')


# ---------------------------------------------------------------- navigation and sidebar
nav = st.navigation({'Khám phá': [st.Page(page_overview, title='Tổng quan mạng', icon=':material/space_dashboard:', default=True),
                                  st.Page(page_portrait, title='Chân dung một nút', icon=':material/person_search:', url_path='chan-dung'),
                                  st.Page(page_qa, title='Hỏi đáp đa bước', icon=':material/forum:', url_path='hoi-dap')],
                     'Dự án': [st.Page(page_about, title='Giới thiệu', icon=':material/info:', url_path='gioi-thieu')]})
with st.sidebar:
    st.markdown('<div style="height:12px"></div>', unsafe_allow_html=True)
    if TOTAL is None:
        md('<div class="status"><i class="off"></i>Chưa kết nối Neo4j</div>')
    else:
        md(f'<div class="status"><i class="ok"></i>Neo4j · {fmt(TOTAL)} nút</div>')
        llm_ready = client() is not None
        md(f'<div class="status"><i class="{"ok" if llm_ready else "off"}"></i>Qwen3-4B '
           f'{"sẵn sàng" if llm_ready else "chưa bật"}</div>')
        if not llm_ready and st.button('Kết nối lại', icon=':material/refresh:', use_container_width=True):
            del st.session_state['client']
            st.rerun()
        st.caption(f'Graph: `{RUN}`')
if TOTAL is None:
    header('Chưa kết nối được Neo4j', 'Hãy bật Docker Desktop, chạy <code>docker compose up -d</code> trong thư mục dự án, '
           'rồi tải lại trang.')
    st.stop()
nav.run()
