"""Summarise each Leiden community of the teammate network with Qwen3-4B (GraphRAG global search).

Needs Neo4j and the Kaggle endpoint. Writes reports/community_summaries_<run>.json.

    python scripts/community_summaries.py
"""
import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from player_graph.chatbot import communities  # noqa: E402
from player_graph.chatbot.backend import KaggleClient  # noqa: E402
from player_graph.chatbot.query import Graph  # noqa: E402


def main():
    graph = Graph()
    run = graph.run('MATCH (n:FootballEntity) RETURN n.dataset_id AS run LIMIT 1')[0]['run']
    client = KaggleClient.discover(wait_minutes=5)
    sheets = communities.facts(graph)
    out = []
    for sheet in sheets:
        out.append(communities.summarize(client, sheet))
        print(out[-1]['id'], out[-1]['size'], out[-1]['title'])
    communities.path(run).write_text(json.dumps({'run': run, 'created_at': datetime.now().isoformat(timespec='seconds'),
                                                 'model': client.model, 'communities': out},
                                                ensure_ascii=False, indent=1), encoding='utf-8')
    print(communities.path(run))


if __name__ == '__main__':
    main()
