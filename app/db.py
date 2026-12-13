"""SQLite storage for the chess trainer."""
import sqlite3, threading, os, json, datetime

DB_PATH = os.environ.get("TRAINER_DB", os.path.join(os.path.dirname(__file__), "..", "data", "trainer.sqlite"))
_local = threading.local()

SCHEMA = """
CREATE TABLE IF NOT EXISTS games(
  id TEXT PRIMARY KEY, link TEXT, end_time INTEGER, tc TEXT, color TEXT,
  result TEXT, term TEXT, my_rating INTEGER, opp_rating INTEGER, opp_name TEXT,
  eco_url TEXT, pgn TEXT, moves TEXT, clocks TEXT, evals TEXT,
  analyzed INTEGER DEFAULT 0, blunders INTEGER, max_wp REAL, lost_winning INTEGER DEFAULT 0,
  mined INTEGER DEFAULT 0
);
CREATE INDEX IF NOT EXISTS games_end ON games(end_time);
CREATE TABLE IF NOT EXISTS puzzles(
  id TEXT PRIMARY KEY, game_id TEXT, ply INTEGER, fen TEXT, best_uci TEXT, best_san TEXT,
  played_san TEXT, pv TEXT, kind TEXT, ex TEXT, created TEXT,
  box INTEGER DEFAULT 0, due TEXT, seen INTEGER DEFAULT 0, correct INTEGER DEFAULT 0, last_ts TEXT
);
CREATE TABLE IF NOT EXISTS conversions(
  id TEXT PRIMARY KEY, game_id TEXT, ply INTEGER, fen TEXT, eval_cp INTEGER, how_lost TEXT,
  created TEXT, box INTEGER DEFAULT 0, due TEXT, attempts INTEGER DEFAULT 0, wins INTEGER DEFAULT 0, last_ts TEXT
);
CREATE TABLE IF NOT EXISTS attempts(
  id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT, ref_id TEXT, ts TEXT, day TEXT, ok INTEGER, detail TEXT
);
CREATE INDEX IF NOT EXISTS attempts_day ON attempts(day);
CREATE TABLE IF NOT EXISTS threats(
  id TEXT PRIMARY KEY, game_id TEXT, ply INTEGER, fen TEXT, prev_uci TEXT, prev_san TEXT,
  threat_uci TEXT, threat_san TEXT, threats TEXT, defenses TEXT, best_uci TEXT, best_san TEXT,
  played_san TEXT, reply_san TEXT, kind TEXT, ex TEXT, created TEXT,
  box INTEGER DEFAULT 0, due TEXT, seen INTEGER DEFAULT 0, correct INTEGER DEFAULT 0, last_ts TEXT
);
CREATE TABLE IF NOT EXISTS opening_nodes(
  color TEXT, speed TEXT, path TEXT, parent TEXT, ply INTEGER, san TEXT,
  games INTEGER, wins INTEGER, draws INTEGER, losses INTEGER, eval_cp INTEGER, eval_n INTEGER, best_uci TEXT,
  PRIMARY KEY(color, speed, path)
);
CREATE INDEX IF NOT EXISTS opening_parent ON opening_nodes(color, parent);
CREATE TABLE IF NOT EXISTS explorer_cache(key TEXT PRIMARY KEY, json TEXT, fetched TEXT);
CREATE TABLE IF NOT EXISTS opening_cards(
  id TEXT PRIMARY KEY, color TEXT, path TEXT, san TEXT, expected_san TEXT, created TEXT,
  box INTEGER DEFAULT 0, due TEXT, seen INTEGER DEFAULT 0, correct INTEGER DEFAULT 0, last_ts TEXT
);
CREATE TABLE IF NOT EXISTS plans(
  id TEXT PRIMARY KEY, game_id TEXT, ply INTEGER, fen TEXT, played_uci TEXT, played_san TEXT, played_cp INTEGER,
  cands TEXT, best_cp INTEGER, created TEXT,
  box INTEGER DEFAULT 0, due TEXT, seen INTEGER DEFAULT 0, correct INTEGER DEFAULT 0, last_ts TEXT
);
CREATE TABLE IF NOT EXISTS engine_best(key TEXT PRIMARY KEY, uci TEXT, san TEXT, cp INTEGER, nodes INTEGER);
CREATE TABLE IF NOT EXISTS repertoire_choice(color TEXT, path TEXT, uci TEXT, san TEXT, PRIMARY KEY(color, path));
CREATE TABLE IF NOT EXISTS opp_games(
  id TEXT PRIMARY KEY, opp TEXT, link TEXT, end_time INTEGER, tc TEXT, white TEXT, black TEXT, result TEXT, sans TEXT
);
CREATE INDEX IF NOT EXISTS opp_games_opp ON opp_games(opp);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS ratings(day TEXT, tc TEXT, rating INTEGER, PRIMARY KEY(day, tc));
"""

def conn():
    c = getattr(_local, "c", None)
    if c is None:
        os.makedirs(os.path.dirname(os.path.abspath(DB_PATH)), exist_ok=True)
        c = sqlite3.connect(DB_PATH, timeout=30)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA journal_mode=WAL")
        _local.c = c
    return c

def init():
    c = conn(); c.executescript(SCHEMA); c.commit()
    cols = {r[1] for r in c.execute("PRAGMA table_info(puzzles)")}
    if "line" not in cols:  # multi-move solutions (JSON list of UCI moves, user/opponent alternating)
        c.execute("ALTER TABLE puzzles ADD COLUMN line TEXT"); c.commit()
    if "motif" not in cols:
        c.execute("ALTER TABLE puzzles ADD COLUMN motif TEXT"); c.commit()
    gcols = {r[1] for r in c.execute("PRAGMA table_info(games)")}
    if "threats_mined" not in gcols:  # 'Co grozi rywal?' mining progress
        c.execute("ALTER TABLE games ADD COLUMN threats_mined INTEGER DEFAULT 0"); c.commit()
    if "plans_mined" not in gcols:  # middlegame plan tasks mining progress
        c.execute("ALTER TABLE games ADD COLUMN plans_mined INTEGER DEFAULT 0"); c.commit()
    if "clock_mined" not in gcols:  # clock insights: per own move time spent + criticality
        c.execute("ALTER TABLE games ADD COLUMN clock_mined INTEGER DEFAULT 0")
        c.execute("ALTER TABLE games ADD COLUMN clock_info TEXT"); c.commit()
    acols = {r[1] for r in c.execute("PRAGMA table_info(attempts)")}
    if "ms" not in acols:  # time to solve
        c.execute("ALTER TABLE attempts ADD COLUMN ms INTEGER"); c.commit()
    defaults = {"username": "maxharnot", "daily_minutes": "20", "engine_threads": "1"}
    for k, v in defaults.items():
        c.execute("INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)", (k, v))
    c.commit()

def setting(key, default=None):
    r = conn().execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return r["value"] if r else default

def set_setting(key, value):
    c = conn(); c.execute("INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)", (key, str(value))); c.commit()

def today():
    return datetime.date.today().isoformat()

def rows(sql, args=()):
    return [dict(r) for r in conn().execute(sql, args).fetchall()]

def one(sql, args=()):
    r = conn().execute(sql, args).fetchone()
    return dict(r) if r else None

def exec_(sql, args=()):
    c = conn(); c.execute(sql, args); c.commit()
