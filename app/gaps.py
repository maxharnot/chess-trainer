"""Weak spots in Max's opening repertoire, all derived from his games, stored evals and Lichess statistics.

- repairs:  his own moves (≥3 games) that Stockfish rates at least half a pawn worse than the position allowed
- coverage: opponent moves popular on Lichess (≥10%) in positions he reaches often, where he has (almost) no games
- results:  positions after an opponent move that are fine by eval, but where he scores ≤40% (the points go later)
Coverage needs one Lichess request per candidate position; it runs in a background thread with progress.
"""
import json, threading, time
import chess
from . import db, openings, explorer
from .engine import wp

REPAIR_MIN_GAMES, REPAIR_DROP = 3, -50
COVER_MIN_GAMES, COVER_MAX_PLY, COVER_SHARE, COVER_OWN_MAX = 4, 16, 0.10, 1
RESULT_MIN_GAMES, RESULT_MAX_SCORE = 6, 40
LIMIT = 12
COVER = {"state": "idle", "done": 0, "total": 0, "color": None}
_cover_lock = threading.Lock()

def all_nodes(color):
    openings.ensure()
    return openings._agg(db.rows("SELECT * FROM opening_nodes WHERE color=?", (color,)))

def line_text(path, extra_san=None):
    b, out = chess.Board(), []
    for u in path.split():
        mv = chess.Move.from_uci(u)
        out.append((f"{b.fullmove_number}." if b.turn == chess.WHITE else "") + b.san(mv)); b.push(mv)
    if extra_san:
        out.append((f"{b.fullmove_number}." if b.turn == chess.WHITE else f"{b.fullmove_number}…") + extra_san)
    if out and out[0][0] != "1":
        out[0] = "1…" + out[0]
    return " ".join(out)

def _parent(path):
    return " ".join(path.split()[:-1])

def _my_turn(color, ply):
    return (ply % 2 == 0) == (color == "w")

def repairs(color, nodes):
    choices = {r["path"]: r["uci"] for r in db.rows("SELECT path, uci FROM repertoire_choice WHERE color=?", (color,))}
    out = []
    for p, n in nodes.items():
        if not p or _my_turn(color, n["ply"]) or n["games"] < REPAIR_MIN_GAMES:
            continue  # n is the position after Max's move
        par = nodes.get(_parent(p))
        if not par or par["eval_cp"] is None or n["eval_cp"] is None or n["eval_cp"] - par["eval_cp"] > REPAIR_DROP:
            continue
        b = openings_board(_parent(p))
        deep = db.one("SELECT san FROM engine_best WHERE key=?", (" ".join(b.fen().split()[:4]),))
        try:
            best = deep["san"] if deep else b.san(chess.Move.from_uci(par["best_uci"])) if par.get("best_uci") else None
        except ValueError:
            best = None
        if best == n["san"]:
            continue
        kept = choices.get(_parent(p)) == p.split()[-1]  # Max decided to keep this move
        cost = n["games"] * (wp(par["eval_cp"]) - wp(n["eval_cp"])) / 100
        out.append({"path": _parent(p), "line": line_text(_parent(p)) or "Pozycja startowa", "san": n["san"], "games": n["games"],
                    "share": round(100 * n["games"] / par["games"]), "best_san": best, "drop": n["eval_cp"] - par["eval_cp"],
                    "score": n["score"], "cost": round(cost, 1), "uci": p.split()[-1], "kept": kept})
    out.sort(key=lambda x: -x["cost"])
    return [x for x in out if not x["kept"]][:LIMIT], [x for x in out if x["kept"]]

def results(color, nodes):
    cands = []
    for p, n in nodes.items():
        if not p or not _my_turn(color, n["ply"]) or n["games"] < RESULT_MIN_GAMES or n["eval_cp"] is None:
            continue  # n is the position after the opponent's move
        if n["eval_cp"] < 0 or n["score"] > RESULT_MAX_SCORE:
            continue
        lost = n["games"] * (wp(n["eval_cp"]) - n["score"]) / 100
        cands.append({"path": p, "line": line_text(p), "games": n["games"], "score": n["score"], "eval_cp": n["eval_cp"],
                      "lost": round(lost, 1)})
    # one entry per line: the biggest loss wins, its ancestors and descendants are the same games again
    out = []
    for c in sorted(cands, key=lambda x: -x["lost"]):
        if any(c["path"].startswith(o["path"] + " ") or o["path"].startswith(c["path"] + " ") for o in out):
            continue
        out.append(c)
    return out[:LIMIT]

def openings_board(path):
    b = chess.Board()
    for u in path.split():
        b.push(chess.Move.from_uci(u))
    return b

def _cover_candidates(color, nodes):
    return sorted([p for p, n in nodes.items() if not _my_turn(color, n["ply"]) and n["games"] >= COVER_MIN_GAMES
                   and n["ply"] <= COVER_MAX_PLY], key=lambda p: -nodes[p]["games"])

def coverage(color, nodes, fetch=False):
    """Gaps from cached Lichess answers. With fetch=True, missing answers are requested (background thread)."""
    total = sum(n["games"] for p, n in nodes.items() if p and n["ply"] == 1) or 1
    me = chess.WHITE if color == "w" else chess.BLACK
    out, missing = [], 0
    for p in _cover_candidates(color, nodes):
        b = openings_board(p)
        if not fetch and not db.one("SELECT 1 FROM explorer_cache WHERE key=?", (explorer._key(b),)):
            missing += 1
            continue
        li = explorer.moves(b, me)
        if li is None:
            missing += 1
            continue
        for m in li["moves"]:
            if m["share"] < COVER_SHARE:
                continue
            child = nodes.get((p + " " + m["uci"]).strip())
            own = child["games"] if child else 0
            if own > COVER_OWN_MAX:
                continue
            reach = nodes[p]["games"] / total
            out.append({"path": p, "move_uci": m["uci"], "san": m["san"], "share": round(100 * m["share"]), "own": own,
                        "reach_games": nodes[p]["games"], "line": line_text(p, m["san"]),
                        "weight": round(reach * m["share"] * 1000, 1)})
    return sorted(out, key=lambda x: -x["weight"])[:LIMIT], missing

def start_coverage(color):
    """Fetch the Lichess answers coverage needs, one request at a time, in the background."""
    if not explorer.token() or COVER["state"] == "running":
        return False
    def work():
        try:
            explorer.STATE["error"] = None
            nodes = all_nodes(color)
            todo = [p for p in _cover_candidates(color, nodes)
                    if not db.one("SELECT 1 FROM explorer_cache WHERE key=?", (explorer._key(openings_board(p)),))]
            COVER.update(state="running", done=0, total=len(todo), color=color)
            me = chess.WHITE if color == "w" else chess.BLACK
            for i, p in enumerate(todo):
                explorer.moves(openings_board(p), me)
                COVER["done"] = i + 1
                if explorer.STATE["error"]:
                    break  # token problem or rate limit: stop, the page shows the error
                time.sleep(0.2)  # be gentle with Lichess
        finally:
            COVER["state"] = "idle"
    with _cover_lock:
        if COVER["state"] == "running":
            return False
        COVER["state"] = "running"
        threading.Thread(target=work, daemon=True).start()
    return True

def weak_spots(color):
    nodes = all_nodes(color)
    cov, missing = coverage(color, nodes) if explorer.token() else ([], 0)
    if missing and explorer.token():
        start_coverage(color)
    rep, kept = repairs(color, nodes)
    return {"repairs": rep, "kept": kept, "results": results(color, nodes), "coverage": cov,
            "coverage_missing": missing, "has_token": bool(explorer.token()),
            "progress": dict(COVER), "lichess_error": explorer.STATE["error"]}
