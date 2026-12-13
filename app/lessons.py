"""Opening tutorial: hand-written lines from app/lessons.json, every move checked by tools/verify_lessons.py.

The notes are short written explanations of ideas; the moves themselves are verified by Stockfish (learner's
moves within 40 cp of the best move) and the stored eval comes from Stockfish too. When Max plays a different
move in practice, a live Stockfish search decides whether it is also good.
Progress is spaced repetition per line (same Leitner intervals as puzzles): a clean run moves the line up a box.
"""
import json, os, threading
import chess, chess.engine
from . import db
from .engine import play_engine, score_cp

PATH = os.path.join(os.path.dirname(__file__), "lessons.json")
ALT_TOL = 30
CHECK_NODES = 400000
_cache = {"mtime": None, "data": None}
_lock = threading.Lock()

def init():
    db.conn().execute("""CREATE TABLE IF NOT EXISTS lesson_progress(
        id TEXT PRIMARY KEY, box INTEGER DEFAULT 0, due TEXT, seen INTEGER DEFAULT 0, correct INTEGER DEFAULT 0, last_ts TEXT)""")
    db.conn().commit()

def data():
    with _lock:
        m = os.path.getmtime(PATH)
        if _cache["mtime"] != m:
            _cache["data"] = json.load(open(PATH, encoding="utf-8")); _cache["mtime"] = m
        return _cache["data"]

def find(line_id):
    for o in data()["openings"]:
        for l in o["lines"]:
            if l["id"] == line_id: return o, l
    return None, None

def overview():
    init()
    prog = {r["id"]: r for r in db.rows("SELECT * FROM lesson_progress")}
    today = db.today(); out = []
    for o in data()["openings"]:
        lines = []
        for l in o["lines"]:
            p = prog.get(l["id"])
            b = chess.Board(); sans = l["moves"].split()
            for s in sans: b.push_san(s)
            status = "new" if not p else "mastered" if p["box"] >= 5 else "solid" if p["box"] >= 3 else "learning"
            lines.append({"id": l["id"], "name": l["name"], "trap": bool(l.get("trap") or l.get("avoid_trap")), "moves": sans,
                          "notes": l.get("notes", {}), "ev": l.get("ev"), "end_fen": b.fen(), "status": status,
                          "due": bool(p and p["due"] and p["due"] <= today), "seen": p["seen"] if p else 0,
                          "next": p["due"] if p else None})
        out.append({"id": o["id"], "name": o["name"], "color": o["color"], "intro": o.get("intro", ""),
                    "sources": o.get("sources", []), "lines": lines})
    return out

def check(line_id, ply, uci):
    """Max played `uci` at `ply` (0-based index into the line) instead of the line move: also good or a mistake?"""
    o, l = find(line_id)
    if not l: return {"result": "invalid"}
    sans = l["moves"].split(); b = chess.Board()
    for s in sans[:ply]: b.push_san(s)
    expected = b.parse_san(sans[ply])
    try:
        mv = chess.Move.from_uci(uci)
    except ValueError:
        return {"result": "invalid"}
    if mv not in b.legal_moves: return {"result": "invalid"}
    if mv == expected: return {"result": "ok"}
    me = b.turn; san = b.san(mv)
    best = play_engine.analyse(b, chess.engine.Limit(nodes=CHECK_NODES))
    b.push(mv)
    if b.is_checkmate(): return {"result": "alt", "san": san, "loss": 0}
    after = play_engine.analyse(b, chess.engine.Limit(nodes=CHECK_NODES)) if not b.is_game_over() else None
    cb = score_cp(best["score"].pov(me))[0]
    ca = score_cp(after["score"].pov(me))[0] if after else 0
    loss = max(0, cb - ca)
    res = {"result": "alt" if loss <= ALT_TOL else "wrong", "san": san, "loss": loss}
    if res["result"] == "wrong" and after and after.get("pv"):
        res["punish_san"] = b.san(after["pv"][0])
    return res

def result(line_id, ok, intervals, add_days, now):
    init()
    p = db.one("SELECT * FROM lesson_progress WHERE id=?", (line_id,))
    if not p:
        db.exec_("INSERT INTO lesson_progress(id, due) VALUES(?,?)", (line_id, db.today()))
        p = db.one("SELECT * FROM lesson_progress WHERE id=?", (line_id,))
    box = min(p["box"] + 1, len(intervals) - 1) if ok else 0
    due = add_days(intervals[p["box"]]) if ok else db.today()
    db.exec_("UPDATE lesson_progress SET box=?, due=?, seen=seen+1, correct=correct+?, last_ts=? WHERE id=?", (box, due, int(ok), now(), line_id))
    db.exec_("INSERT INTO attempts(kind,ref_id,ts,day,ok) VALUES('lesson',?,?,?,?)", (line_id, now(), db.today(), int(ok)))
    return {"box": box, "due": due}
