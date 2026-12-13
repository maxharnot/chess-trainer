"""Opening repertoire tree built from Max's own games.

Each node is a move sequence from the start position (per colour Max played and per speed class),
with game count, results and the stored per-ply Stockfish eval (Max's point of view). The tree is
rebuilt from the games table whenever the set of (analysed) games changes; it takes about a second.
"""
import json, threading, statistics
import chess
from . import db

MAX_PLY = 24          # first 12 moves
_lock = threading.Lock()

def speed(tc):
    """chess.com speed class from a time control string like '180+2' (base + 40 * increment)."""
    try:
        base, _, inc = (tc or "").partition("+")
        t = int(base) + 40 * int(inc or 0)
    except ValueError:
        return "other"
    return "bullet" if t < 180 else "blitz" if t < 600 else "rapid"

def _stamp():
    r = db.one("SELECT COUNT(*) n, COALESCE(SUM(analyzed),0) a FROM games")
    return f"{r['n']}/{r['a']}"

def build():
    """Recompute the whole tree. Paths are space-separated UCI moves; '' is the start position."""
    nodes = {}  # (color, speed, path) -> aggregate
    for g in db.rows("SELECT color, tc, result, moves, evals FROM games"):
        moves = json.loads(g["moves"] or "[]")
        evals = json.loads(g["evals"]) if g["evals"] else None
        sp, b, path = speed(g["tc"]), chess.Board(), []
        for k in range(min(len(moves), MAX_PLY) + 1):
            if k:
                mv = chess.Move.from_uci(moves[k - 1])
                san = b.san(mv); b.push(mv); path.append(moves[k - 1])
            else:
                san = ""
            key = (g["color"], sp, " ".join(path))
            n = nodes.get(key)
            if n is None:
                n = nodes[key] = {"parent": " ".join(path[:-1]) if path else None, "ply": k, "san": san,
                                  "games": 0, "wins": 0, "draws": 0, "losses": 0, "evals": [], "best": None}
            n["games"] += 1
            n[{"win": "wins", "draw": "draws"}.get(g["result"], "losses")] += 1
            if evals and k < len(evals):
                cp, mate, best = evals[k]
                n["evals"].append(max(-1000, min(1000, cp)))
                n["best"] = n["best"] or best
    c = db.conn()
    c.execute("DELETE FROM opening_nodes")
    c.executemany("""INSERT INTO opening_nodes(color, speed, path, parent, ply, san, games, wins, draws, losses, eval_cp, eval_n, best_uci)
                     VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                  [(col, sp, path, n["parent"], n["ply"], n["san"], n["games"], n["wins"], n["draws"], n["losses"],
                    int(statistics.median(n["evals"])) if n["evals"] else None, len(n["evals"]), n["best"])
                   for (col, sp, path), n in nodes.items()])
    c.commit()
    db.set_setting("openings_stamp", _stamp())

def ensure():
    """Rebuild if games were added or analysed since the last build. While a sync is analysing, every game
    changes the stamp, so an existing tree is kept until the sync ends (it rebuilds the tree itself)."""
    from .sync import STATUS
    with _lock:
        stale = db.setting("openings_stamp") != _stamp()
        if stale and (STATUS["state"] in ("idle", "error") or not db.one("SELECT 1 FROM opening_nodes LIMIT 1")):
            build()

def _agg(rows):
    """Sum per-speed rows of the same path into one node."""
    out = {}
    for r in rows:
        n = out.get(r["path"])
        if n is None:
            n = out[r["path"]] = {"path": r["path"], "san": r["san"], "ply": r["ply"], "games": 0, "wins": 0, "draws": 0,
                                  "losses": 0, "_es": 0, "_en": 0, "best_uci": r["best_uci"]}
        for k in ("games", "wins", "draws", "losses"):
            n[k] += r[k]
        if r["eval_cp"] is not None:  # same position, so the evals agree; weight by how many games had one
            n["_es"] += r["eval_cp"] * r["eval_n"]; n["_en"] += r["eval_n"]
        n["best_uci"] = n["best_uci"] or r["best_uci"]
    for n in out.values():
        n["eval_cp"] = round(n.pop("_es") / n["_en"]) if n["_en"] else None
        n.pop("_en")
        n["score"] = round(100 * (n["wins"] + 0.5 * n["draws"]) / n["games"]) if n["games"] else None
    return out

def games_at(color, path, speed_="", limit=15):
    """Max's games that reached `path` (newest first). Moves are stored as a JSON list, so a prefix match works."""
    prefix = json.dumps(path.split())[:-1] if path.strip() else "["
    rows = db.rows("SELECT id, link, end_time, tc, result, term, opp_name, opp_rating, my_rating FROM games "
                   "WHERE color=? AND moves LIKE ? ORDER BY end_time DESC", (color, prefix + "%"))
    rows = [r for r in rows if not speed_ or speed(r["tc"]) == speed_]
    return {"total": len(rows), "games": rows[:limit]}

def node(color, path, speed_=""):
    """The node at `path` plus its children (most played first) for the given colour and speed ('' = all)."""
    ensure()
    path = " ".join(path.split())
    sp = " AND speed=?" if speed_ else ""
    args = (speed_,) if speed_ else ()
    cur = _agg(db.rows(f"SELECT * FROM opening_nodes WHERE color=? AND path=?{sp}", (color, path) + args)).get(path)
    kids = sorted(_agg(db.rows(f"SELECT * FROM opening_nodes WHERE color=? AND parent=?{sp}", (color, path) + args)).values(),
                  key=lambda n: -n["games"])
    b = chess.Board(); sans = []
    for u in path.split():
        mv = chess.Move.from_uci(u); sans.append(b.san(mv)); b.push(mv)
    mine = b.turn == (chess.WHITE if color == "w" else chess.BLACK)
    if cur and cur["best_uci"]:
        try:
            cur["best_san"] = b.san(chess.Move.from_uci(cur["best_uci"]))
        except ValueError:
            cur["best_san"] = None
    for k in kids:
        # change of eval caused by this move, from Max's point of view (negative = the move cost him)
        k["delta"] = k["eval_cp"] - cur["eval_cp"] if cur and cur["eval_cp"] is not None and k["eval_cp"] is not None else None
        k["best"] = bool(cur and k["path"].split()[-1] == cur.get("best_uci"))
    ch = db.one("SELECT uci FROM repertoire_choice WHERE color=? AND path=?", (color, path))
    return {"color": color, "path": path, "sans": sans, "fen": b.fen(), "my_turn": mine, "max_ply": MAX_PLY,
            "node": cur, "children": kids, "choice": ch["uci"] if ch else None}
