import os
import sqlite3
import json
import time
import asyncio
import threading
from pathlib import Path
from datetime import datetime, timedelta

import llm_client
from utils import (
    log, now_ts, now_iso, date_str, month_str, load_json, save_json,
    pack_vec, unpack_vec, ROOT, DIARY_DIR, SUMMARIES_DIR, tokenize, STOPWORDS,
)

MEM_DB = ROOT / "Memory" / "keode_memory.db"
LEARN_DB = ROOT / "Memory" / "keode_learn.db"
WORKING_MD = ROOT / "Memory" / "working_memory.md"

MEMORY_SCHEMA = """
CREATE TABLE IF NOT EXISTS messages (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  chat_id INTEGER NOT NULL,
  user_id INTEGER,
  username TEXT,
  text TEXT,
  is_group INTEGER DEFAULT 0,
  is_from_me INTEGER DEFAULT 0,
  msg_id INTEGER,
  ts INTEGER NOT NULL,
  embedding BLOB,
  compressed INTEGER DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_msg_chat_ts ON messages(chat_id, ts);
CREATE INDEX IF NOT EXISTS idx_msg_user ON messages(user_id);
CREATE INDEX IF NOT EXISTS idx_msg_compressed ON messages(compressed, ts);

CREATE TABLE IF NOT EXISTS facts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER,
  fact TEXT NOT NULL,
  source_msg_id INTEGER,
  confidence REAL DEFAULT 1.0,
  ts INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_facts_user ON facts(user_id, confidence DESC);

CREATE TABLE IF NOT EXISTS mood_log (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  mood TEXT NOT NULL,
  reason TEXT,
  ts INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS web_cache (
  url TEXT PRIMARY KEY,
  content TEXT,
  ts INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS initiative_log (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  chat_id INTEGER,
  reason TEXT,
  ts INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS trust_log (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER,
  delta INTEGER,
  new_value INTEGER,
  reason TEXT,
  ts INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS intimacy_log (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER,
  delta INTEGER,
  new_value INTEGER,
  reason TEXT,
  ts INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS profiles (
  user_id INTEGER PRIMARY KEY,
  first_seen INTEGER,
  last_seen INTEGER,
  msg_count INTEGER DEFAULT 0,
  scandal_count INTEGER DEFAULT 0,
  name TEXT,
  username TEXT
);

CREATE TABLE IF NOT EXISTS summaries (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  chat_id INTEGER,
  span_from INTEGER,
  span_to INTEGER,
  text TEXT,
  ts INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS diary (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  date TEXT NOT NULL,
  time TEXT,
  chat_id INTEGER,
  username TEXT,
  text TEXT,
  mood TEXT,
  promises TEXT,
  ts INTEGER NOT NULL
);
"""

LEARN_SCHEMA = """
CREATE TABLE IF NOT EXISTS pairs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  context TEXT,
  response TEXT,
  score REAL,
  embedding BLOB,
  ts INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS phrases (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  phrase TEXT UNIQUE,
  count INTEGER DEFAULT 1,
  ts INTEGER
);
CREATE TABLE IF NOT EXISTS mistakes (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  original TEXT,
  corrected TEXT,
  reason TEXT,
  ts INTEGER
);
CREATE TABLE IF NOT EXISTS style_examples (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  text TEXT,
  score REAL,
  source TEXT,
  ts INTEGER
);
"""


class MemoryManager:
    def __init__(self, settings=None, config=None):
        self.settings = settings or {}
        self.config = config or {}
        self._lock = threading.RLock()
        MEM_DB.parent.mkdir(parents=True, exist_ok=True)
        self.mem = sqlite3.connect(str(MEM_DB), check_same_thread=False, timeout=20)
        self.mem.row_factory = sqlite3.Row
        self.mem.executescript(MEMORY_SCHEMA)
        self.mem.commit()
        self.learn = sqlite3.connect(str(LEARN_DB), check_same_thread=False, timeout=20)
        self.learn.row_factory = sqlite3.Row
        self.learn.executescript(LEARN_SCHEMA)
        self.learn.commit()
        DIARY_DIR.mkdir(parents=True, exist_ok=True)
        (DIARY_DIR / "raw").mkdir(parents=True, exist_ok=True)
        (DIARY_DIR / "compressed").mkdir(parents=True, exist_ok=True)
        SUMMARIES_DIR.mkdir(parents=True, exist_ok=True)
        if not WORKING_MD.exists():
            WORKING_MD.write_text("# рабочее\n- (пусто)\n", encoding="utf-8")
        self._embed_enabled = True
        log("INFO", f"memory ready: {MEM_DB.name}, {LEARN_DB.name}", "MEM")

    def close(self):
        with self._lock:
            try:
                self.mem.close()
            except Exception:
                pass
            try:
                self.learn.close()
            except Exception:
                pass

    # ---------- messages ----------

    def store_message(self, msg):
        chat_id = msg.get("chat_id")
        if chat_id is None:
            return None
        text = (msg.get("text") or "")[:6000]
        vec = None
        if self._embed_enabled and text and len(text) > 8:
            try:
                loop = asyncio.new_event_loop()
                vec = loop.run_until_complete(llm_client.embed_or_tfidf(text))
                loop.close()
            except Exception:
                vec = None
        blob = pack_vec(vec) if isinstance(vec, list) else (json.dumps(vec) if isinstance(vec, dict) else None)
        with self._lock:
            cur = self.mem.execute(
                "INSERT INTO messages (chat_id,user_id,username,text,is_group,is_from_me,msg_id,ts,embedding) "
                "VALUES (?,?,?,?,?,?,?,?,?)",
                (chat_id, msg.get("user_id"), msg.get("username"), text,
                 1 if msg.get("is_group") else 0, 1 if msg.get("is_from_me") else 0,
                 msg.get("msg_id"), int(msg.get("ts") or now_ts()), blob),
            )
            self.mem.commit()
            uid = msg.get("user_id")
            if uid and not msg.get("is_from_me"):
                self._touch_profile(uid, msg.get("username"))
            return cur.lastrowid

    def _touch_profile(self, user_id, username=None):
        ts = now_ts()
        row = self.mem.execute("SELECT first_seen FROM profiles WHERE user_id=?", (user_id,)).fetchone()
        if row is None:
            self.mem.execute(
                "INSERT INTO profiles (user_id,first_seen,last_seen,msg_count,username) VALUES (?,?,?,?,?)",
                (user_id, ts, ts, 1, username),
            )
        else:
            self.mem.execute(
                "UPDATE profiles SET last_seen=?, msg_count=msg_count+1, username=COALESCE(?, username) WHERE user_id=?",
                (ts, username, user_id),
            )
        self.mem.commit()

    def get_recent(self, chat_id=None, limit=20):
        with self._lock:
            if chat_id is None:
                rows = self.mem.execute(
                    "SELECT * FROM messages ORDER BY ts DESC, id DESC LIMIT ?", (limit,)).fetchall()
            else:
                rows = self.mem.execute(
                    "SELECT * FROM messages WHERE chat_id=? AND compressed=0 ORDER BY ts DESC, id DESC LIMIT ?",
                    (chat_id, limit)).fetchall()
        return [dict(r) for r in reversed(rows)]

    def search_messages(self, query, chat_id=None, limit=10):
        if not query:
            return []
        with self._lock:
            rows = self.mem.execute(
                "SELECT * FROM messages WHERE compressed=0 AND text IS NOT NULL ORDER BY ts DESC LIMIT 4000"
            ).fetchall()
        if not rows:
            return []
        try:
            loop = asyncio.new_event_loop()
            qvec = loop.run_until_complete(llm_client.embed_or_tfidf(query))
            loop.close()
        except Exception:
            qvec = llm_client.tfidf_vec(query)
        scored = []
        for r in rows:
            blob = r["embedding"]
            stored = unpack_vec(blob) if isinstance(blob, bytes) else None
            if stored is None and isinstance(blob, str):
                try:
                    stored = json.loads(blob)
                except Exception:
                    stored = None
            if stored is None:
                stored = llm_client.tfidf_vec(r["text"] or "")
            sim = llm_client.similarity(qvec, stored)
            if chat_id is not None and r["chat_id"] == chat_id:
                sim += 0.12
            if sim > 0.05:
                scored.append((sim, dict(r)))
        scored.sort(key=lambda x: x[0], reverse=True)
        out = []
        for sim, row in scored[:limit]:
            row["_score"] = round(sim, 4)
            out.append(row)
        return out

    def last_message(self, chat_id, from_me=None):
        with self._lock:
            q = "SELECT * FROM messages WHERE chat_id=?"
            args = [chat_id]
            if from_me is not None:
                q += " AND is_from_me=?"
                args.append(1 if from_me else 0)
            q += " ORDER BY ts DESC LIMIT 1"
            row = self.mem.execute(q, args).fetchone()
        return dict(row) if row else None

    def compress_old_messages(self, days=7, keep=200):
        cutoff = now_ts() - days * 86400
        with self._lock:
            rows = self.mem.execute(
                "SELECT * FROM messages WHERE ts < ? AND compressed=0 ORDER BY ts LIMIT 300", (cutoff,)
            ).fetchall()
        if len(rows) < 20:
            return 0
        chunks = [dict(r) for r in rows]
        parts = [f"[{datetime.fromtimestamp(c['ts']).strftime('%d.%m %H:%M')}] "
                 f"{'я' if c['is_from_me'] else c.get('username') or c.get('user_id')}: {c['text']}" for c in chunks]
        text = "\n".join(parts[-600:])
        try:
            loop = asyncio.new_event_loop()
            summary = loop.run_until_complete(llm_client.summarize(
                text,
                "сожми переписку в 5-10 строк. сохрани факты о людях, обещания, конфликты, договорённости. "
                "формат: markdown списком. без воды."))
            loop.close()
        except Exception as exc:
            log("WARN", f"summary llm failed: {exc}", "MEM")
            summary = text[:1200]
        if not summary:
            return 0
        with self._lock:
            ids = [c["id"] for c in chunks]
            ph = ",".join("?" * len(ids))
            self.mem.execute(
                "INSERT INTO summaries (chat_id,span_from,span_to,text,ts) VALUES (?,?,?,?,?)",
                (None, ids[0], ids[-1], summary, now_ts()),
            )
            self.mem.execute(f"UPDATE messages SET compressed=1 WHERE id IN ({ph})", ids)
            self.mem.commit()
        month_file = SUMMARIES_DIR / f"{month_str()}.md"
        with open(month_file, "a", encoding="utf-8") as f:
            f.write(f"\n## сводка {date_str()} ({len(chunks)} сообщений)\n{summary}\n")
        log("INFO", f"compressed {len(chunks)} messages -> {month_file.name}", "MEM")
        return len(chunks)

    # ---------- facts ----------

    def store_fact(self, user_id, fact, source_msg_id=None, confidence=1.0):
        if not fact:
            return None
        fact = str(fact).strip()[:500]
        with self._lock:
            dup = self.mem.execute(
                "SELECT id FROM facts WHERE user_id=? AND fact=? AND ts > ?",
                (user_id, fact, now_ts() - 86400 * 30)).fetchone()
            if dup:
                return dup["id"]
            cur = self.mem.execute(
                "INSERT INTO facts (user_id,fact,source_msg_id,confidence,ts) VALUES (?,?,?,?,?)",
                (user_id, fact, source_msg_id, confidence, now_ts()))
            self.mem.commit()
            return cur.lastrowid

    def get_facts(self, user_id=None, limit=10):
        with self._lock:
            if user_id is None:
                rows = self.mem.execute(
                    "SELECT * FROM facts ORDER BY confidence DESC, ts DESC LIMIT ?", (limit,)).fetchall()
            else:
                rows = self.mem.execute(
                    "SELECT * FROM facts WHERE user_id=? ORDER BY confidence DESC, ts DESC LIMIT ?",
                    (user_id, limit)).fetchall()
        return [dict(r) for r in rows]

    def extract_facts(self, messages, user_id=None):
        if not messages:
            return []
        lines = "\n".join([f"- {m.get('text', '')[:200]}" for m in messages[:40]])
        try:
            loop = asyncio.new_event_loop()
            out = loop.run_until_complete(llm_client.chat_completion(
                [
                    {"role": "system", "content": "вытащи устойчивые факты о людях (имена, город, работа, вкусы, дата, "
                                                  "привычки, обещания). верни JSON массив строк. если ничего — []"},
                    {"role": "user", "content": lines},
                ],
                json_mode=True, temperature=0.2))
            loop.close()
        except Exception:
            return []
        try:
            data = json.loads((out or {}).get("content") or "[]")
        except Exception:
            return []
        facts = data if isinstance(data, list) else []
        saved = []
        for f in facts:
            if isinstance(f, str) and len(f) > 4:
                saved.append(self.store_fact(user_id, f))
        return saved

    # ---------- diary ----------

    def append_diary(self, text, mood=None, chat_id=None, username=None, promises=None):
        if not text:
            return None
        d = date_str()
        t = datetime.now().strftime("%H:%M")
        with self._lock:
            cur = self.mem.execute(
                "INSERT INTO diary (date,time,chat_id,username,text,mood,promises,ts) VALUES (?,?,?,?,?,?,?,?)",
                (d, t, chat_id, username, str(text)[:1000], mood or self.config.get("mood"),
                 json.dumps(promises, ensure_ascii=False) if promises else None, now_ts()))
            self.mem.commit()
        path = DIARY_DIR / f"{d}.md"
        header = f"\n## {t} | chat: {chat_id or '-'} | user: {username or '-'}\n"
        body = str(text).strip()
        extra = f"\n**эмоция:** {mood or self.config.get('mood')}"
        if promises:
            extra += f"\n**обещания:** {', '.join(promises) if isinstance(promises, list) else promises}"
        try:
            with open(path, "a", encoding="utf-8") as f:
                f.write(header + body + extra + "\n")
        except Exception as exc:
            log("WARN", f"diary file write failed: {exc}", "DIARY")
        return cur.lastrowid

    def read_diary(self, date=None, limit=20):
        with self._lock:
            if date:
                rows = self.mem.execute(
                    "SELECT * FROM diary WHERE date=? ORDER BY ts DESC LIMIT ?", (date, limit)).fetchall()
            else:
                rows = self.mem.execute("SELECT * FROM diary ORDER BY ts DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in reversed(rows)]

    def diary_days(self, days=3):
        since = now_ts() - days * 86400
        with self._lock:
            rows = self.mem.execute("SELECT * FROM diary WHERE ts>=? ORDER BY ts", (since,)).fetchall()
        return [dict(r) for r in rows]

    def diary_file_text(self, date):
        p = DIARY_DIR / f"{date}.md"
        return p.read_text(encoding="utf-8") if p.exists() else ""

    # ---------- trust / intimacy ----------

    def adjust_trust(self, user_id, delta, reason="", config=None):
        delta = int(max(-30, min(30, delta)))
        cfg = config if config is not None else self.config
        tmap = cfg.setdefault("trust", {})
        key = str(user_id)
        cur = int(tmap.get(key, 40))
        new = max(0, min(100, cur + delta))
        tmap[key] = new
        with self._lock:
            self.mem.execute(
                "INSERT INTO trust_log (user_id,delta,new_value,reason,ts) VALUES (?,?,?,?,?)",
                (user_id, delta, new, reason, now_ts()))
            self.mem.commit()
        log("INFO", f"trust {user_id}: {cur} -> {new} ({reason or 'no reason'})", "MEM")
        return new

    def adjust_intimacy(self, user_id, delta, reason="", config=None):
        delta = int(max(-20, min(20, delta)))
        cfg = config if config is not None else self.config
        imap = cfg.setdefault("intimacy", {})
        key = str(user_id)
        cur = int(imap.get(key, 10))
        new = max(0, min(100, cur + delta))
        imap[key] = new
        with self._lock:
            self.mem.execute(
                "INSERT INTO intimacy_log (user_id,delta,new_value,reason,ts) VALUES (?,?,?,?,?)",
                (user_id, delta, new, reason, now_ts()))
            self.mem.commit()
        log("INFO", f"intimacy {user_id}: {cur} -> {new} ({reason or 'no reason'})", "MEM")
        return new

    def profile(self, user_id, config=None):
        with self._lock:
            p = self.mem.execute("SELECT * FROM profiles WHERE user_id=?", (user_id,)).fetchone()
            tl = self.mem.execute("SELECT * FROM trust_log WHERE user_id=? ORDER BY ts DESC LIMIT 5", (user_id,)).fetchall()
            il = self.mem.execute("SELECT * FROM intimacy_log WHERE user_id=? ORDER BY ts DESC LIMIT 5", (user_id,)).fetchall()
        cfg = config or self.config
        return {
            "user_id": user_id,
            "profile": dict(p) if p else None,
            "trust": (cfg.get("trust") or {}).get(str(user_id)),
            "intimacy": (cfg.get("intimacy") or {}).get(str(user_id)),
            "trust_log": [dict(r) for r in tl],
            "intimacy_log": [dict(r) for r in il],
            "facts": self.get_facts(user_id, limit=10),
            "friend": self.should_friend(user_id, config=cfg),
        }

    def should_friend(self, user_id, config=None):
        th = (self.settings.get("thresholds") or {})
        need_trust = th.get("trust_friend", 60)
        need_days = th.get("friendship_days", 14)
        cfg = config or self.config
        trust = int((cfg.get("trust") or {}).get(str(user_id), 0))
        with self._lock:
            p = self.mem.execute("SELECT * FROM profiles WHERE user_id=?", (user_id,)).fetchone()
        if not p:
            return False
        age_days = (now_ts() - (p["first_seen"] or now_ts())) / 86400
        return trust >= need_trust and age_days >= need_days and (p["scandal_count"] or 0) == 0

    def log_scandal(self, user_id):
        with self._lock:
            self._touch_profile(user_id)
            self.mem.execute("UPDATE profiles SET scandal_count=scandal_count+1 WHERE user_id=?", (user_id,))
            self.mem.commit()

    def log_mood(self, mood, reason=""):
        with self._lock:
            self.mem.execute("INSERT INTO mood_log (mood,reason,ts) VALUES (?,?,?)", (mood, reason, now_ts()))
            self.mem.commit()
        self.config["mood"] = mood

    def log_initiative(self, chat_id, reason):
        with self._lock:
            self.mem.execute("INSERT INTO initiative_log (chat_id,reason,ts) VALUES (?,?,?)", (chat_id, reason, now_ts()))
            self.mem.commit()

    def initiative_today(self):
        midnight = int(datetime.now().replace(hour=0, minute=0, second=0, microsecond=0).timestamp())
        with self._lock:
            row = self.mem.execute("SELECT COUNT(*) c FROM initiative_log WHERE ts>=?", (midnight,)).fetchone()
        return row["c"] if row else 0

    # ---------- web cache ----------

    def web_cached(self, url, ttl_hours=24):
        with self._lock:
            row = self.mem.execute("SELECT * FROM web_cache WHERE url=?", (url,)).fetchone()
        if not row:
            return None
        if now_ts() - row["ts"] > ttl_hours * 3600:
            return None
        return row["content"]

    def web_put(self, url, content):
        with self._lock:
            self.mem.execute("INSERT OR REPLACE INTO web_cache (url,content,ts) VALUES (?,?,?)",
                             (url, (content or "")[:40000], now_ts()))
            self.mem.commit()

    # ---------- learning ----------

    def add_pair(self, context, response, score=0.5):
        if not context or not response:
            return None
        try:
            loop = asyncio.new_event_loop()
            vec = loop.run_until_complete(llm_client.embed_or_tfidf(context))
            loop.close()
        except Exception:
            vec = None
        blob = pack_vec(vec) if isinstance(vec, list) else (json.dumps(vec) if isinstance(vec, dict) else None)
        with self._lock:
            dup = self.learn.execute(
                "SELECT id FROM pairs WHERE context=? AND response=?", (context[:500], response[:500])).fetchone()
            if dup:
                self.learn.execute("UPDATE pairs SET score=MAX(score,?) WHERE id=?", (score, dup["id"]))
                self.learn.commit()
                return dup["id"]
            cur = self.learn.execute(
                "INSERT INTO pairs (context,response,score,embedding,ts) VALUES (?,?,?,?,?)",
                (context[:500], response[:500], score, blob, now_ts()))
            self.learn.commit()
            return cur.lastrowid

    def get_fewshot(self, query, k=5):
        with self._lock:
            rows = self.learn.execute("SELECT * FROM pairs ORDER BY score DESC, ts DESC LIMIT 800").fetchall()
        if not rows:
            return []
        try:
            loop = asyncio.new_event_loop()
            qvec = loop.run_until_complete(llm_client.embed_or_tfidf(query or ""))
            loop.close()
        except Exception:
            qvec = llm_client.tfidf_vec(query or "")
        scored = []
        for r in rows:
            blob = r["embedding"]
            stored = unpack_vec(blob) if isinstance(blob, bytes) else None
            if stored is None and isinstance(blob, str):
                try:
                    stored = json.loads(blob)
                except Exception:
                    stored = None
            if stored is None:
                stored = llm_client.tfidf_vec(r["context"] or "")
            sim = llm_client.similarity(qvec, stored) if query else float(r["score"] or 0)
            scored.append((sim * 0.7 + float(r["score"] or 0) * 0.3, dict(r)))
        scored.sort(key=lambda x: x[0], reverse=True)
        return [s[1] for s in scored[:k]]

    def add_phrase(self, phrase):
        with self._lock:
            self.learn.execute(
                "INSERT INTO phrases (phrase,count,ts) VALUES (?,1,?) ON CONFLICT(phrase) DO UPDATE SET count=count+1, ts=excluded.ts",
                (phrase[:200], now_ts()))
            self.learn.commit()

    def add_mistake(self, original, corrected, reason=""):
        with self._lock:
            self.learn.execute("INSERT INTO mistakes (original,corrected,reason,ts) VALUES (?,?,?,?)",
                               (original, corrected, reason, now_ts()))
            self.learn.commit()

    def add_style_example(self, text, score=0.5, source="self"):
        with self._lock:
            self.learn.execute("INSERT INTO style_examples (text,score,source,ts) VALUES (?,?,?,?)",
                               (text[:500], score, source, now_ts()))
            self.learn.commit()

    def harvest_candidates(self, limit=200):
        with self._lock:
            rows = self.mem.execute("SELECT * FROM messages ORDER BY ts DESC LIMIT ?", (limit,)).fetchall()
        rows = list(reversed(rows))
        pairs = []
        for i in range(len(rows) - 1):
            a, b = rows[i], rows[i + 1]
            if a["is_from_me"] or not b["is_from_me"]:
                continue
            if a["chat_id"] != b["chat_id"]:
                continue
            if not a["text"] or not b["text"]:
                continue
            if len(b["text"]) > 400:
                continue
            pairs.append({"context": a["text"], "response": b["text"], "chat_id": a["chat_id"], "user_id": a["user_id"]})
        return pairs

    # ---------- working memory ----------

    def get_working_memory(self):
        try:
            return WORKING_MD.read_text(encoding="utf-8")[:2000]
        except Exception:
            return ""

    def update_working_memory(self, text):
        try:
            WORKING_MD.write_text(str(text)[:4000], encoding="utf-8")
            log("INFO", "working memory updated", "MEM")
            return True
        except Exception as exc:
            log("WARN", f"working memory write failed: {exc}", "MEM")
            return False

    def stats(self):
        with self._lock:
            m = self.mem.execute("SELECT COUNT(*) c FROM messages WHERE compressed=0").fetchone()["c"]
            f = self.mem.execute("SELECT COUNT(*) c FROM facts").fetchone()["c"]
            d = self.mem.execute("SELECT COUNT(*) c FROM diary").fetchone()["c"]
            u = self.mem.execute("SELECT COUNT(*) c FROM profiles").fetchone()["c"]
            p = self.learn.execute("SELECT COUNT(*) c FROM pairs").fetchone()["c"]
        return {"messages": m, "facts": f, "diary": d, "people": u, "learned_pairs": p}
