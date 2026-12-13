"""Where Max leaves his opening theory, and which opening positions cost him the most points.

Deviations: in recent games, the first own move (within the opening tree's 12 moves) that differs from the
tutorial line he was following, or from his repertoire move (drill.repertoire). Cost = the drop of the stored
Stockfish eval caused by the move actually played.
Gaps: positions with Max to move where his score is worst against the 50% baseline (points lost). For each,
a fresh Stockfish search says whether his usual move is the problem (then the repair is the engine's move)
or whether the move is fine and the points go later in the game.
"""
import json
import chess, chess.engine
from . import db, openings, drill, lessons
from .engine import play_engine, score_cp

MIN_GAP_GAMES = 4
MIN_LOST = 1.5          # points below 50% before a position counts as a gap
REPAIR_CP = 40          # his usual move this much worse than Stockfish's best = needs a repair
GAP_NODES = 600000
TOP = 8

def _lesson_index(color):
    """Tutorial lines for this colour as SAN lists."""
    out = []
    for o in lessons.data()["openings"]:
        if o["color"] == color:
            for l in o["lines"]:
                out.append({"id": l["id"], "name": f'{o["name"]}: {l["name"]}', "moves": l["moves"].split()})
    return out

def lessons_at(color, sans):
    """Tutorial lines that reach this exact move sequence and continue from it, longest first."""
    ls = [l for l in _lesson_index(color) if len(l["moves"]) > len(sans) and l["moves"][:len(sans)] == sans]
    return sorted(ls, key=lambda l: -len(l["moves"]))

def lesson_at(color, sans):
    ls = lessons_at(color, sans)
    return ls[0] if ls else None

def deviations(color=None, limit=30):
    openings.ensure()
    q = "SELECT id, link, end_time, tc, color, result, opp_name, moves, evals FROM games WHERE analyzed=1"
    args = ()
    if color in ("w", "b"): q += " AND color=?"; args = (color,)
    games = db.rows(q + " ORDER BY end_time DESC LIMIT ?", args + (limit,))
    out = []
    for g in games:
        me = chess.WHITE if g["color"] == "w" else chess.BLACK
        moves = json.loads(g["moves"]); ev = json.loads(g["evals"])
        b = chess.Board(); path, sans = [], []
        dev = None; followed = 0
        for k, u in enumerate(moves[:openings.MAX_PLY]):
            mv = chess.Move.from_uci(u); san = b.san(mv)
            if b.turn == me:
                cands = lessons_at(g["color"], sans)
                follow = [l for l in cands if l["moves"][len(sans)] == san]
                # a tutorial line only counts once the opponent has made a move of it (1.Nf3 is not "leaving the Italian")
                les = (follow or cands or [None])[0] if len(sans) >= (2 if g["color"] == "w" else 1) else None
                rep = drill.repertoire(g["color"], " ".join(path))
                if not les and rep is None: break      # no theory here any more: nothing to deviate from
                exp_san = src = None
                # his own repertoire move is never a deviation, even where a tutorial line goes elsewhere
                if not follow and not (rep and u in rep["accepted"]):
                    exp_san, src = (les["moves"][len(sans)], "lesson") if les else (rep["expected_san"], "rep")
                if exp_san and exp_san != san:
                    cost = max(0, max(-1000, min(1000, ev[k][0])) - max(-1000, min(1000, ev[k + 1][0])))
                    dev = {"ply": k, "move_no": k // 2 + 1, "played_san": san, "expected_san": exp_san, "source": src,
                           "lesson_id": les["id"] if les else None, "lesson_name": les["name"] if les else None,
                           "cost": cost, "path": " ".join(path)}
                    break
                followed = k + 1
            b.push(mv); path.append(u); sans.append(san)
        out.append({"game_id": g["id"], "link": g["link"], "end_time": g["end_time"], "tc": g["tc"], "color": g["color"],
                    "result": g["result"], "opp_name": g["opp_name"], "followed_plies": followed, "dev": dev})
    devs = [x["dev"] for x in out if x["dev"]]
    return {"games": out, "n": len(out), "n_dev": len(devs),
            "n_costly": sum(1 for d in devs if d["cost"] >= 50),
            "avg_cost": round(sum(d["cost"] for d in devs) / len(devs)) if devs else None}

def _analyse(b, me):
    info = play_engine.analyse(b, chess.engine.Limit(nodes=GAP_NODES))
    return score_cp(info["score"].pov(me))[0], info.get("pv")

def gaps(color):
    openings.ensure()
    rows = db.rows("SELECT * FROM opening_nodes WHERE color=?", (color,))
    nodes = openings._agg(rows)
    my_par = 0 if color == "w" else 1
    cands = []
    for n in nodes.values():
        if n["ply"] % 2 != my_par or n["games"] < MIN_GAP_GAMES: continue
        lost = 0.5 * n["games"] - (n["wins"] + 0.5 * n["draws"])
        if lost >= MIN_LOST: cands.append((lost, n))
    cands.sort(key=lambda x: -x[0])
    stamp = db.setting("openings_stamp")
    cache = json.loads(db.setting("gaps_cache", "{}") or "{}")
    if cache.get("stamp") != stamp: cache = {"stamp": stamp}
    me = chess.WHITE if color == "w" else chess.BLACK
    out = []
    for lost, n in cands[:TOP]:
        d = openings.node(color, n["path"])
        kids = d["children"]
        if not kids: continue
        main = kids[0]; main_u = main["path"].split()[-1]
        key = f"{color}:{n['path']}"
        if key not in cache:
            b = drill.board_at(n["path"])
            best_cp, pv = _analyse(b, me)
            best_u = pv[0].uci() if pv else None
            if best_u == main_u: main_cp = best_cp
            else:
                a = b.copy(); a.push(chess.Move.from_uci(main_u))
                main_cp = (10000 if a.is_checkmate() else 0) if a.is_game_over() else -_analyse(a, not me)[0]
            cache[key] = {"best_uci": best_u, "best_san": b.san(pv[0]) if pv else None, "best_cp": best_cp, "main_cp": main_cp}
        c = cache[key]
        loss = (c["best_cp"] - c["main_cp"]) if c["best_uci"] != main_u else 0
        les = lesson_at(color, d["sans"])
        out.append({"path": n["path"], "sans": d["sans"], "games": n["games"], "score": n["score"], "lost": round(lost, 1),
                    "main_san": main["san"], "main_games": main["games"], "main_cp": c["main_cp"],
                    "best_san": c["best_san"], "best_cp": c["best_cp"], "loss": loss, "repair": loss >= REPAIR_CP,
                    "lesson_id": les["id"] if les else None, "lesson_name": les["name"] if les else None})
    db.set_setting("gaps_cache", json.dumps(cache))
    return {"color": color, "gaps": out}
