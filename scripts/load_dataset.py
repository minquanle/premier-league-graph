"""Load the published dataset/ CSVs into Neo4j, in the shape the web and Streamlit apps read.

python scripts/load_dataset.py [run name, default student_4b_v2]
It replaces every graph already loaded (all nodes that carry a dataset_id). Evidence sentences are not published
(copyright), so each (edge, source article) pair becomes an ExtractionAssertion without evidence_text, linked to its
real SourceArticle: answers cite article links, never quotes. The full build (data/graph/<run>) loads with
`player_graph.cli import-neo4j` instead and keeps the sentences.
"""
import csv
import sys
from collections import defaultdict
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / 'src'))
from neo4j import GraphDatabase  # noqa: E402
from player_graph.graph import person_roles, settings  # noqa: E402

RUN = sys.argv[1] if len(sys.argv) > 1 else 'student_4b_v2'
D = root / 'dataset' / 'graph'


def rows(path):
    with open(path, encoding='utf-8', newline='') as f:
        return list(csv.DictReader(f))


def split(v):
    return [x for x in (v or '').split('|') if x]


def batches(items, n=2000):
    for i in range(0, len(items), n):
        yield items[i:i + n]


nodes = rows(D / 'nodes.csv')
edges = rows(D / 'edges.csv')
articles = rows(D / 'articles.csv')
sources = defaultdict(list)
for r in rows(D / 'edge_sources.csv'):
    sources[r['relation_id']].append(r['article_id'])

cfg = settings()
with GraphDatabase.driver(cfg['NEO4J_URI'], auth=(cfg['NEO4J_USERNAME'], cfg['NEO4J_PASSWORD'])) as driver:
    driver.verify_connectivity()
    with driver.session(database='neo4j') as s:
        for label, key in [('FootballEntity', 'entity_id'), ('SourceArticle', 'article_id')]:
            s.run(f'CREATE CONSTRAINT {label.lower()}_id IF NOT EXISTS FOR (n:{label}) REQUIRE n.{key} IS UNIQUE').consume()
        s.run('MATCH (n) WHERE n.dataset_id IS NOT NULL CALL (n) { DETACH DELETE n } IN TRANSACTIONS OF 5000 ROWS').consume()

        art = [{'article_id': a['article_id'], 'canonical_url': a['url'], 'title': a['title'], 'source': a['source'],
                'language': a['language'], 'published_at': a['published'] or None} for a in articles]
        for b in batches(art):
            s.run('UNWIND $rows AS row MERGE (a:SourceArticle {article_id: row.article_id}) SET a += row, a.dataset_id=$d',
                  rows=b, d=RUN).consume()

        for kind in ['Person', 'Club']:
            props = [{'entity_id': n['entity_id'], 'canonical_name': n['name'], 'entity_type': n['type'],
                      'qid': n['wikidata_qid'] or None, 'aliases': split(n['aliases']), 'roles': split(n['roles'])}
                     for n in nodes if n['type'] == kind]
            for b in batches(props):
                s.run(f'UNWIND $rows AS row MERGE (n:FootballEntity:{kind} {{entity_id: row.entity_id}}) '
                      'SET n += row, n.dataset_id=$d', rows=b, d=RUN).consume()
        # Same rule as import_neo4j: roles from the edges a person takes part in; people with none fall back to
        # the roles column (stand-in for the Wikidata P106 cache, which is not published).
        edge_roles = person_roles([{'subject_id': e['subject_id'], 'object_id': e['object_id'],
                                    'relation_type': e['relation']} for e in edges])
        for role in ['Player', 'Coach', 'Agent']:
            ids = [n['entity_id'] for n in nodes if n['type'] == 'Person'
                   and role in (edge_roles.get(n['entity_id']) or set(split(n['roles'])))]
            s.run(f'UNWIND $ids AS id MATCH (n:Person {{entity_id: id}}) SET n:{role}', ids=ids).consume()

        by_type = defaultdict(list)
        for e in edges:
            by_type[e['relation']].append({
                'relation_id': e['relation_id'], 'subject_id': e['subject_id'], 'object_id': e['object_id'],
                'relation_type': e['relation'], 'evidence_count': int(e['evidence_count']),
                'languages': split(e['languages']), 'first_publication': e['first_seen'] or None,
                'last_publication': e['last_seen'] or None, 'article_ids': sources.get(e['relation_id'], []),
                'assertion_ids': [e['relation_id'] + '|' + a for a in sources.get(e['relation_id'], [])]})
        for kind, items in by_type.items():
            for b in batches(items):
                s.run(f'''UNWIND $rows AS row
                    MATCH (s:FootballEntity {{entity_id: row.subject_id}}), (o:FootballEntity {{entity_id: row.object_id}})
                    MERGE (s)-[r:{kind} {{relation_id: row.relation_id}}]->(o) SET r += row, r.dataset_id=$d''',
                      rows=b, d=RUN).consume()

        pairs = [{'assertion_id': rid + '|' + aid, 'article_id': aid} for rid, aids in sources.items() for aid in aids]
        s.run('CREATE CONSTRAINT extractionassertion_id IF NOT EXISTS FOR (n:ExtractionAssertion) REQUIRE n.assertion_id IS UNIQUE').consume()
        for b in batches(pairs, 5000):
            s.run('''UNWIND $rows AS row MATCH (a:SourceArticle {article_id: row.article_id})
                MERGE (x:ExtractionAssertion {assertion_id: row.assertion_id})
                SET x.assertion_status = 'reported', x.dataset_id = $d
                MERGE (x)-[:EVIDENCED_BY]->(a)''', rows=b, d=RUN).consume()

        for kind, name in [('TEAMMATE_OF', 'teammate_of'), ('PLAYED_UNDER', 'played_under'), ('TRANSFER_FLOW', 'transfer_flow')]:
            items = []
            for r in rows(D / 'derived' / f'{name}.csv'):
                row = {'subject_id': r['subject_id'], 'object_id': r['object_id']}
                if 'years_together' in r:
                    row['years_together'] = float(r['years_together'])
                    row['clubs'] = split(r['clubs'])
                else:
                    row['moves'] = int(r['moves'])
                items.append(row)
            for b in batches(items, 5000):
                s.run(f'''UNWIND $rows AS row
                    MATCH (s:FootballEntity {{entity_id: row.subject_id}}), (o:FootballEntity {{entity_id: row.object_id}})
                    CREATE (s)-[r:{kind}]->(o) SET r = row, r.dataset_id=$d''', rows=b, d=RUN).consume()

        check = s.run('''MATCH (n:FootballEntity) WITH count(n) AS nodes
            MATCH (:FootballEntity)-[r]->(:FootballEntity) RETURN nodes, type(r) AS rel, count(r) AS n ORDER BY n DESC''').data()
        print('nodes', check[0]['nodes'] if check else 0, '(csv', len(nodes), ')')
        for c in check:
            print(f"  {c['rel']}: {c['n']}")
