"""Middlegame plans ("Plan w grze środkowej"): quiet positions from Max's games where he lost a bit without a blunder.

Most of his decisive errors happen between moves 21 and 40 (docs/ROADMAP.md). Besides tactics, many games drift
away through weak quiet moves. Here Max gets such a position and picks a move; Stockfish judges it:
any move within ALT_TOL of the best is good (several plans can work). Afterwards he sees Stockfish's top
three moves and the engine's main line as a plan on the board. Nothing here is written by an LLM.
"""
import json
import chess, chess.engine
from . import db
from .engine import bg_engine, play_engine, score_cp, wp

FROM_PLY, TO_PLY = 20, 70     # moves 11–35
MAX_ABS = 250                 # roughly balanced positions only (cp, before the move)
DROP_MIN, DROP_MAX = 30, 150  # a quiet slip, not a blunder (blunders are puzzles already)
MINE_NODES = 300000
CHECK_NODES = 400000
ALT_TOL = 30
PER_GAME = 2

def _quiet(b, mv):
    return not b.is_capture(mv) and not b.gives_check(mv) and not mv.promotion

def mine_game(row):
    me = chess.WHITE if row["color"] == "w" else chess.BLACK
    ev = json.loads(row["evals"]); moves = json.loads(row["moves"])
    cp = [max(-1000, min(1000, e[0])) for e in ev]
    b = chess.Board(); cands = []
    for k, u in enumerate(moves):
        if b.turn == me and FROM_PLY <= k <= TO_PLY and not b.is_check() and abs(cp[k]) <= MAX_ABS:
            drop = cp[k] - cp[k + 1]
            best = ev[k][2]
            if DROP_MIN <= drop <= DROP_MAX and best and best != u:
                bm = chess.Move.from_uci(best)
                if bm in b.legal_moves and _quiet(b, bm):
                    cands.append((drop, k, b.fen(), u))
        b.push(chess.Move.from_uci(u))
    made = 0
    if cands:
        eng = bg_engine()
        for drop, k, fen, played in sorted(cands, reverse=True):
            if made >= PER_GAME: break
            pid = f"{row['id']}-p{k}"
            if db.one("SELECT 1 FROM plans WHERE id=?", (pid,)): continue
            bb = chess.Board(fen)
            infos = eng.analyse(bb, chess.engine.Limit(nodes=MINE_NODES), multipv=3)
            infos = [i for i in infos if i.get("pv")]
            if not infos: continue
            out = []
            for i in infos:
                c = score_cp(i["score"].pov(me))[0]
                out.append({"uci": i["pv"][0].uci(), "san": bb.san(i["pv"][0]), "cp": c,
                            "pv": [m.uci() for m in i["pv"][:8]], "pv_san": bb.variation_san(i["pv"][:8])})
            best = out[0]
            if not _quiet(bb, chess.Move.from_uci(best["uci"])): continue   # deeper search wants tactics: not a plan task
            pm = chess.Move.from_uci(played)
            after = bb.copy(); after.push(pm)
            pc = score_cp(eng.analyse(after, chess.engine.Limit(nodes=MINE_NODES))["score"].pov(me))[0]
            if best["cp"] - pc < 40 or abs(best["cp"]) > 300: continue      # the game move was fine after all, or no longer balanced
            db.exec_("""INSERT INTO plans(id,game_id,ply,fen,played_uci,played_san,played_cp,cands,best_cp,created,due)
                        VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                     (pid, row["id"], k, fen, played, bb.san(pm), pc, json.dumps(out), best["cp"], db.today(), db.today()))
            made += 1
    db.exec_("UPDATE games SET plans_mined=1 WHERE id=?", (row["id"],))
    return made

def out(p):
    g = db.one("SELECT link,tc,end_time,color,opp_name,opp_rating FROM games WHERE id=?", (p["game_id"],)) or {}
    p = dict(p); p["cands"] = json.loads(p["cands"]); p["game"] = g
    return p

def check(pid, uci):
    """Judge Max's move: good if within ALT_TOL of Stockfish's best."""
    p = db.one("SELECT * FROM plans WHERE id=?", (pid,))
    if not p: return {"result": "invalid"}
    b = chess.Board(p["fen"]); me = b.turn
    try:
        mv = chess.Move.from_uci(uci)
    except ValueError:
        return {"result": "invalid"}
    if mv not in b.legal_moves: return {"result": "invalid"}
    cands = json.loads(p["cands"]); best = cands[0]["cp"]
    known = next((c for c in cands if c["uci"] == uci), None)
    if known: cp = known["cp"]
    elif uci == p["played_uci"]: cp = p["played_cp"]
    else:
        a = b.copy(); a.push(mv)
        if a.is_checkmate(): cp = 10000
        elif a.is_game_over(): cp = 0
        else: cp = score_cp(play_engine.analyse(a, chess.engine.Limit(nodes=CHECK_NODES))["score"].pov(me))[0]
    loss = max(0, best - cp)
    return {"result": "good" if loss <= ALT_TOL else "weak", "san": b.san(mv), "cp": cp, "loss": loss,
            "game_move": uci == p["played_uci"]}
