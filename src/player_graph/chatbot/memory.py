"""Local, conversation-scoped memory. No credentials or model reasoning are stored."""
import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID, uuid4

DEFAULT_PATH = Path(__file__).resolve().parents[3] / 'data/chatbot/conversations.sqlite3'


class ConversationNotFound(LookupError):
    pass


class ConversationStore:
    def __init__(self, path=DEFAULT_PATH):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._guard = threading.Lock()
        self._locks = {}
        with self._db() as db:
            db.executescript('''
                CREATE TABLE IF NOT EXISTS conversations (
                    id TEXT PRIMARY KEY, title TEXT NOT NULL, updated TEXT NOT NULL,
                    memory TEXT NOT NULL DEFAULT '{}'
                );
                CREATE TABLE IF NOT EXISTS turns (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, conversation_id TEXT NOT NULL,
                    question TEXT NOT NULL, result TEXT NOT NULL, created TEXT NOT NULL,
                    FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS turns_by_conversation ON turns(conversation_id,id);
            ''')

    @contextmanager
    def _db(self):
        db = sqlite3.connect(self.path, timeout=30)
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA foreign_keys=ON')
        try:
            with db:
                yield db
        finally:
            db.close()

    def lock(self, conversation_id):
        self._validate_id(conversation_id)
        with self._guard:
            return self._locks.setdefault(conversation_id, threading.RLock())

    @staticmethod
    def _validate_id(value):
        try:
            if str(UUID(value)) != value:
                raise ValueError()
        except (ValueError, TypeError, AttributeError):
            raise ConversationNotFound('Không tìm thấy cuộc trò chuyện này.') from None

    def create(self):
        ident, stamp = str(uuid4()), datetime.now(timezone.utc).isoformat()
        with self._db() as db:
            db.execute('INSERT INTO conversations(id,title,updated) VALUES (?,?,?)',
                       (ident, 'Cuộc trò chuyện mới', stamp))
        return self.get(ident)

    def list(self):
        with self._db() as db:
            return [dict(r) for r in db.execute('''SELECT c.id,c.title,c.updated,count(t.id) AS turn_count
                FROM conversations c LEFT JOIN turns t ON t.conversation_id=c.id
                GROUP BY c.id ORDER BY c.updated DESC LIMIT 50''')]

    def get(self, ident):
        self._validate_id(ident)
        with self._db() as db:
            row = db.execute('SELECT * FROM conversations WHERE id=?', (ident,)).fetchone()
            if row is None:
                raise ConversationNotFound('Cuộc trò chuyện đã được xóa hoặc không còn tồn tại.')
            turns = db.execute('''SELECT id,question,result,created FROM (
                SELECT * FROM turns WHERE conversation_id=? ORDER BY id DESC LIMIT 100
                ) ORDER BY id''', (ident,)).fetchall()
        return {'id': row['id'], 'title': row['title'], 'updated': row['updated'],
                'memory': json.loads(row['memory']),
                'turns': [{**dict(t), 'result': json.loads(t['result'])} for t in turns]}

    def append(self, ident, question, result, memory):
        stamp = datetime.now(timezone.utc).isoformat()
        with self.lock(ident), self._db() as db:
            if not db.execute('SELECT 1 FROM conversations WHERE id=?', (ident,)).fetchone():
                raise ConversationNotFound('Cuộc trò chuyện không còn tồn tại.')
            first = not db.execute('SELECT 1 FROM turns WHERE conversation_id=? LIMIT 1', (ident,)).fetchone()
            db.execute('INSERT INTO turns(conversation_id,question,result,created) VALUES (?,?,?,?)',
                       (ident, question, json.dumps(result, ensure_ascii=False, default=str), stamp))
            if first:
                db.execute('UPDATE conversations SET title=? WHERE id=?', (question[:72], ident))
            db.execute('UPDATE conversations SET updated=?,memory=? WHERE id=?',
                       (stamp, json.dumps(memory, ensure_ascii=False, default=str), ident))

    def delete(self, ident):
        with self.lock(ident), self._db() as db:
            if not db.execute('DELETE FROM conversations WHERE id=?', (ident,)).rowcount:
                raise ConversationNotFound('Cuộc trò chuyện không còn tồn tại.')
