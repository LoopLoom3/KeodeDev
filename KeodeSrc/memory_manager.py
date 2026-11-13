import os
import sys
import json
import sqlite3
from pathlib import Path
from utils import setup_logger, now_iso, cosine_similarity
import llm_client

logger = setup_logger("memory_manager")

class MemoryManager:
    def __init__(self, memory_db_path="Memory/keode_memory.db", learn_db_path="Memory/keode_learn.db", working_memory_path="Memory/working_memory.md"):
        self.memory_db_path = memory_db_path
        self.learn_db_path = learn_db_path
        self.working_memory_path = working_memory_path
        Path(self.memory_db_path).parent.mkdir(parents=True, exist_ok=True)
        Path(self.learn_db_path).parent.mkdir(parents=True, exist_ok=True)
        self.init_databases()

    def get_memory_conn(self):
        return sqlite3.connect(self.memory_db_path)

    def get_learn_conn(self):
        return sqlite3.connect(self.learn_db_path)

    def init_databases(self):
        with self.get_memory_conn() as conn:
            cur = conn.cursor()
            cur.execute("""
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_id INTEGER,
                msg_id INTEGER,
                sender_id INTEGER,
                text TEXT,
                is_from_me BOOLEAN,
                created_at TEXT
            )""")
            cur.execute("""
            CREATE TABLE IF NOT EXISTS facts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                subject TEXT,
                fact TEXT,
                created_at TEXT
            )""")
            cur.execute("""
            CREATE TABLE IF NOT EXISTS diary (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                date TEXT,
                text TEXT,
                created_at TEXT
            )""")
            cur.execute("""
            CREATE TABLE IF NOT EXISTS web_cache (
                url TEXT PRIMARY KEY,
                content TEXT,
                fetched_at TEXT
            )""")
            cur.execute("""
            CREATE TABLE IF NOT EXISTS initiative_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                action_type TEXT,
                target_id INTEGER,
                details TEXT,
                created_at TEXT
            )""")
            conn.commit()

        with self.get_learn_conn() as conn:
            cur = conn.cursor()
            cur.execute("""
            CREATE TABLE IF NOT EXISTS pairs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                context TEXT,
                reply TEXT,
                rating INTEGER DEFAULT 1,
                created_at TEXT
            )""")
            cur.execute("""
            CREATE TABLE IF NOT EXISTS phrases (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                phrase TEXT,
                tone TEXT
            )""")
            conn.commit()

    def save_message(self, chat_id, msg_id, sender_id, text, is_from_me=False):
        with self.get_memory_conn() as conn:
            cur = conn.cursor()
            cur.execute(
                "INSERT INTO messages (chat_id, msg_id, sender_id, text, is_from_me, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (chat_id, msg_id, sender_id, text, is_from_me, now_iso())
            )
            conn.commit()

    def get_recent_messages(self, chat_id=None, limit=20):
        with self.get_memory_conn() as conn:
            cur = conn.cursor()
            if chat_id:
                cur.execute("SELECT chat_id, msg_id, sender_id, text, is_from_me, created_at FROM messages WHERE chat_id=? ORDER BY id DESC LIMIT ?", (chat_id, limit))
            else:
                cur.execute("SELECT chat_id, msg_id, sender_id, text, is_from_me, created_at FROM messages ORDER BY id DESC LIMIT ?", (limit,))
            rows = cur.fetchall()
            return [{"chat_id": r[0], "msg_id": r[1], "sender_id": r[2], "text": r[3], "is_from_me": bool(r[4]), "created_at": r[5]} for r in reversed(rows)]

    def append_diary(self, text, date_str=None):
        if not text:
            return
        if not date_str:
            date_str = now_iso().split("T")[0]
        with self.get_memory_conn() as conn:
            cur = conn.cursor()
            cur.execute("INSERT INTO diary (date, text, created_at) VALUES (?, ?, ?)", (date_str, text, now_iso()))
            conn.commit()
        diary_file = Path("Memory/diary") / f"{date_str}.md"
        diary_file.parent.mkdir(parents=True, exist_ok=True)
        with open(diary_file, "a", encoding="utf-8") as f:
            f.write(f"[{now_iso()}] {text}\n")

    def get_recent_diary(self, limit=3):
        with self.get_memory_conn() as conn:
            cur = conn.cursor()
            cur.execute("SELECT date, text, created_at FROM diary ORDER BY id DESC LIMIT ?", (limit,))
            rows = cur.fetchall()
            return [{"date": r[0], "text": r[1], "created_at": r[2]} for r in reversed(rows)]

    def get_working_memory(self):
        p = Path(self.working_memory_path)
        if p.exists():
            try:
                with open(p, "r", encoding="utf-8") as f:
                    return f.read().strip()
            except Exception:
                return ""
        return ""

    def save_working_memory(self, text):
        p = Path(self.working_memory_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            f.write(text)

    def cache_web(self, url, content):
        with self.get_memory_conn() as conn:
            cur = conn.cursor()
            cur.execute("INSERT OR REPLACE INTO web_cache (url, content, fetched_at) VALUES (?, ?, ?)", (url, content, now_iso()))
            conn.commit()

    def get_cached_web(self, url):
        with self.get_memory_conn() as conn:
            cur = conn.cursor()
            cur.execute("SELECT content FROM web_cache WHERE url=?", (url,))
            row = cur.fetchone()
            return row[0] if row else None

    def add_learned_pair(self, context, reply, rating=1):
        with self.get_learn_conn() as conn:
            cur = conn.cursor()
            cur.execute("INSERT INTO pairs (context, reply, rating, created_at) VALUES (?, ?, ?, ?)", (context, reply, rating, now_iso()))
            conn.commit()

    def get_fewshot_pairs(self, query=None, limit=3):
        with self.get_learn_conn() as conn:
            cur = conn.cursor()
            cur.execute("SELECT context, reply FROM pairs ORDER BY id DESC LIMIT ?", (limit * 3,))
            rows = cur.fetchall()
            if not rows:
                return []
            if not query:
                return [{"context": r[0], "reply": r[1]} for r in rows[:limit]]
            scored = []
            q_emb = llm_client.fallback_embedding(query)
            for c, r in rows:
                c_emb = llm_client.fallback_embedding(c)
                sim = cosine_similarity(q_emb, c_emb)
                scored.append((sim, c, r))
            scored.sort(key=lambda x: x[0], reverse=True)
            return [{"context": s[1], "reply": s[2]} for s in scored[:limit]]
