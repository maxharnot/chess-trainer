"""Clock management insights: how Max spends his time compared with how critical the position was.

For every own move (from move 6 on) the background sync stores the time spent, the clock left and how
"critical" the position was: the win% gap between Stockfish's best and second-best move (multipv=2).
A large gap means only one move keeps the position; a tiny gap means almost any sensible move is fine.
Everything here comes from the chess.com clocks and Stockfish, never from an LLM.
"""
import json, statistics
import chess, chess.engine
from . import db
from .engine import bg_engine, score_cp, wp
from .openings import speed

CRIT_NODES = 20000     # per own move, multipv=2 (cheap: ~25 positions per game)
FROM_PLY = 10          # opening moves are mostly played from memory, skip them
CRITICAL = 15          # win% gap best vs second best: only one good move
SIMPLE = 4             # win% gap below this: many moves are about equally good
ERROR = 15             # win% lost by the move played
BLUNDER = 30           # same threshold as sync.analyse_game
LOW = 10               # seconds left: time trouble
BUCKETS = [(60, None, "> 60 s"), (30, 60, "30–60 s"), (10, 30, "10–30 s"), (0, 10, "< 10 s")]


def _tc(tc):
    try:
        base, _, inc = (tc or "").partition("+")
        return int(base), int(inc or 0)
    except ValueError:
        return None, 0


def fast_limit(base):
    """A move faster than this in a critical position counts as played on autopilot (2+1: 1.8 s, 3+2: 2.7 s)."""
    return max(1.5, base * 0.015)


def long_limit(base):
    """A think longer than this in a simple position costs clock for nothing (2+1: 10 s, 3+2: 14 s)."""
    return max(8.0, base * 0.08)


def mine_game(row):
    """Store per own move: [ply, seconds spent, own clock when deciding, opponent clock, gap (win%) or None, drop (win%)]."""
    base, inc = _tc(row["tc"])
    clocks = json.loads(row["clocks"] or "[]")
    if not base or not row["evals"] or not clocks or any(c is None for c in clocks):
        db.exec_("UPDATE games SET clock_mined=1 WHERE id=?", (row["id"],)); return
    eng = bg_engine()
    me = chess.WHITE if row["color"] == "w" else chess.BLACK
    evals = json.loads(row["evals"]); moves = json.loads(row["moves"])
    W = [wp(e[0]) for e in evals]
    b = chess.Board(); out = []
    for k, m in enumerate(moves):
        if b.turn == me:
            prev = clocks[k - 2] if k >= 2 else base
            spent = max(0.0, prev + inc - clocks[k])
            opp = clocks[k - 1] if k >= 1 else base
            gap = None
            if k >= FROM_PLY and b.legal_moves.count() >= 2 and 3 <= W[k] <= 97:
                infos = eng.analyse(b, chess.engine.Limit(nodes=CRIT_NODES), multipv=2)
                if len(infos) >= 2:
                    s1 = score_cp(infos[0]["score"].pov(me))[0]; s2 = score_cp(infos[1]["score"].pov(me))[0]
                    gap = round(wp(s1) - wp(s2), 1)
            out.append([k, round(spent, 1), prev, opp, gap, round(W[k] - W[k + 1], 1)])
        b.push(chess.Move.from_uci(m))
    db.exec_("UPDATE games SET clock_info=?, clock_mined=1 WHERE id=?", (json.dumps(out), row["id"]))


# ---------- timed puzzles ----------
MAX_TIMED_PER_GAME = 2

def time_limit(base):
    """Seconds for a timed puzzle: enough for a real check, short enough to feel the clock (2+1: 10 s, 3+2: 15 s)."""
    return 10 if base < 180 else 15


def mine_puzzles(row, verify_nodes=800000):
    """Turn "too fast in a critical position" moments into timed puzzles. A moment that already is a puzzle
    (same game and ply) just gets the time limit; a new one is verified like sync.mine_game does."""
    from .sync import extend_line
    from .explain import explain
    base, _ = _tc(row["tc"])
    info = json.loads(row["clock_info"]) if row["clock_info"] else []
    cands = [e for e in info if e[4] is not None and e[4] >= CRITICAL and e[2] >= 15 and e[1] < fast_limit(base) and e[5] >= ERROR]
    made = 0
    if cands:
        eng = bg_engine(); moves = json.loads(row["moves"]); limit = time_limit(base)
        for k, spent, left, opp, gap, drop in cands:
            if made >= MAX_TIMED_PER_GAME: break
            pid = f"{row['id']}-{k}"
            note = f"W partii zagrałeś ten ruch w {spent:.1f} s, mając {round(left)} s na zegarze. Tu był tylko jeden dobry ruch."
            p = db.one("SELECT id, ex FROM puzzles WHERE id=?", (pid,))
            if p:
                ex = json.loads(p["ex"] or "[]")
                if note not in ex: ex.append(note)
                db.exec_("UPDATE puzzles SET limit_s=?, ex=? WHERE id=?", (limit, json.dumps(ex, ensure_ascii=False), pid)); made += 1
                continue
            b = _board_at(moves, k); fen = b.fen(); played = moves[k]
            prev_san = _board_at(moves, k - 1).san(chess.Move.from_uci(moves[k - 1])) if k else None
            infos = eng.analyse(b, chess.engine.Limit(nodes=verify_nodes), multipv=2)
            if len(infos) < 2 or "pv" not in infos[0]: continue
            s1 = score_cp(infos[0]["score"].pov(b.turn))[0]; s2 = score_cp(infos[1]["score"].pov(b.turn))[0]
            bm = infos[0]["pv"][0]
            if bm.uci() == played or s1 < -50 or wp(s1) - wp(s2) < CRITICAL: continue  # deeper search disagrees
            ex, pv = explain(eng, fen, bm.uci(), played, "blunder", prev_san)
            ex.append(note)
            db.exec_("""INSERT INTO puzzles(id,game_id,ply,fen,best_uci,best_san,played_san,pv,kind,ex,created,box,due,line,limit_s)
                        VALUES(?,?,?,?,?,?,?,?,?,?,?,0,?,?,?)""",
                     (pid, row["id"], k, fen, bm.uci(), b.san(bm), b.san(chess.Move.from_uci(played)), pv, "blunder",
                      json.dumps(ex, ensure_ascii=False), db.today(), db.today(), json.dumps(extend_line(fen, bm.uci())), limit))
            made += 1
    db.exec_("UPDATE games SET clock_puzzles=1 WHERE id=?", (row["id"],))
    return made


# ---------- simplification while winning (stored evals only) ----------
def _trades_when_winning(moves, W, me):
    """Piece trades (capture of a non-pawn answered by a recapture on the same square) in the 20 plies
    after Max first reached ≥80%, and whether the advantage held there. Returns None if never winning."""
    start = next((k for k in range(len(W) - 1) if W[k] >= 80 and k % 2 == (0 if me == chess.WHITE else 1)), None)
    if start is None or start < 10: return None
    b = chess.Board()
    for m in moves[:start]: b.push(chess.Move.from_uci(m))
    trades, last_cap = 0, None
    for k in range(start, min(len(moves), start + 20)):
        mv = chess.Move.from_uci(moves[k])
        cap = b.piece_at(mv.to_square) if b.is_capture(mv) else None
        if cap and cap.piece_type != chess.PAWN:
            if last_cap == mv.to_square: trades += 1; last_cap = None
            else: last_cap = mv.to_square
        else:
            last_cap = None
        b.push(mv)
    return trades


def _board_at(moves, k):
    b = chess.Board()
    for m in moves[:k]: b.push(chess.Move.from_uci(m))
    return b


def _stamp():
    r = db.one("SELECT COUNT(*) n, MAX(end_time) t FROM games WHERE clock_mined=1 AND clock_info IS NOT NULL")
    return f"{r['n']}/{r['t']}"


def summary():
    stamp = _stamp()
    cache = db.setting("clock_cache")
    if cache:
        c = json.loads(cache)
        if c.get("stamp") == stamp: return c["data"]
    data = _compute()
    db.set_setting("clock_cache", json.dumps({"stamp": stamp, "data": data}))
    return data


def _compute():
    games = db.rows("""SELECT id, link, end_time, tc, color, result, term, opp_name, moves, evals, clock_info
                       FROM games WHERE clock_mined=1 AND clock_info IS NOT NULL ORDER BY end_time""")
    pending = db.one("SELECT COUNT(*) n FROM games WHERE analyzed=1 AND clock_mined=0")["n"]
    by_speed = {}
    moments = []
    for g in games:
        sp = speed(g["tc"])
        if sp not in ("bullet", "blitz", "rapid"): continue
        base, _ = _tc(g["tc"])
        fast, long_ = fast_limit(base), long_limit(base)
        S = by_speed.setdefault(sp, {"games": 0, "buckets": [[0, 0] for _ in BUCKETS],
                                     "crit": 0, "crit_fast": 0, "crit_fast_err": 0, "crit_slow": 0, "crit_slow_err": 0,
                                     "simple": 0, "long": 0, "long_sec": 0.0, "trouble_games": 0, "losses_time": 0,
                                     "lost_time_winning": 0, "lw_clock": [], "lw_opp_clock": [],
                                     "trades_won": [], "trades_lost": []})
        S["games"] += 1
        me = chess.WHITE if g["color"] == "w" else chess.BLACK
        info = json.loads(g["clock_info"]); moves = json.loads(g["moves"]); evals = json.loads(g["evals"])
        W = [wp(e[0]) for e in evals]
        trouble = False
        for k, spent, left, opp, gap, drop in info:
            dec_left = left  # clock at the moment of deciding
            for i, (lo, hi, _) in enumerate(BUCKETS):
                if dec_left >= lo and (hi is None or dec_left < hi):
                    S["buckets"][i][0] += 1
                    S["buckets"][i][1] += int(drop >= BLUNDER and W[k] > 10)
                    break
            if dec_left < LOW: trouble = True
            if gap is None: continue
            if gap >= CRITICAL:
                S["crit"] += 1
                if dec_left >= 15:  # with plenty of time left, a fast move here is a choice, not a necessity
                    if spent < fast:
                        S["crit_fast"] += 1; S["crit_fast_err"] += int(drop >= ERROR)
                        if drop >= ERROR: moments.append(("fast", g, k, spent, dec_left, opp, gap, drop))
                    else:
                        S["crit_slow"] += 1; S["crit_slow_err"] += int(drop >= ERROR)
            elif gap < SIMPLE:
                S["simple"] += 1
                if spent >= long_:
                    S["long"] += 1; S["long_sec"] += spent
                    moments.append(("long", g, k, spent, dec_left, opp, gap, drop))
        S["trouble_games"] += int(trouble)
        on_time = "time" in (g["term"] or "") and g["result"] == "loss"
        S["losses_time"] += int(on_time)
        first80 = next((e for e in info if W[e[0]] >= 80), None)
        if on_time and first80:
            S["lost_time_winning"] += 1
            S["lw_clock"].append(first80[2]); S["lw_opp_clock"].append(first80[3])
        t = _trades_when_winning(moves, W, me)
        if t is not None and g["result"] == "win": S["trades_won"].append(t)
        elif t is not None: S["trades_lost"].append(t)

    def pct(a, b): return round(100 * a / b, 1) if b else None
    def med(v): return round(statistics.median(v)) if v else None
    def avg(v): return round(sum(v) / len(v), 1) if v else None
    speeds = []
    for sp in ("bullet", "blitz", "rapid"):
        S = by_speed.get(sp)
        if not S: continue
        speeds.append({
            "speed": sp, "games": S["games"],
            "buckets": [{"label": BUCKETS[i][2], "moves": n, "blunders": bl, "rate": pct(bl, n)} for i, (n, bl) in enumerate(S["buckets"])],
            "crit": S["crit"], "crit_fast_share": pct(S["crit_fast"], S["crit_fast"] + S["crit_slow"]),
            "crit_fast_err": pct(S["crit_fast_err"], S["crit_fast"]), "crit_slow_err": pct(S["crit_slow_err"], S["crit_slow"]),
            "crit_fast_n": S["crit_fast"], "crit_slow_n": S["crit_slow"],
            "long_per10": round(10 * S["long"] / S["games"], 1), "long_sec_per_game": round(S["long_sec"] / S["games"], 1),
            "trouble_share": pct(S["trouble_games"], S["games"]),
            "losses_time": S["losses_time"], "lost_time_winning": S["lost_time_winning"],
            "lw_clock": med(S["lw_clock"]), "lw_opp_clock": med(S["lw_opp_clock"]),
            "trades_won": avg(S["trades_won"]), "trades_lost": avg(S["trades_lost"]),
            "n_won": len(S["trades_won"]), "n_lost": len(S["trades_lost"]),
        })
    # most recent flagged moments, with the position to replay
    out = []
    recent = lambda kind: sorted((m for m in moments if m[0] == kind), key=lambda x: (-x[1]["end_time"], x[2]))[:15]
    for kind, g, k, spent, left, opp, gap, drop in recent("fast") + recent("long"):
        moves = json.loads(g["moves"]); evals = json.loads(g["evals"])
        b = _board_at(moves, k)
        best = evals[k][2]
        out.append({"kind": kind, "game_id": g["id"], "link": g["link"], "end_time": g["end_time"], "tc": g["tc"],
                    "opp_name": g["opp_name"], "move_no": k // 2 + 1, "fen": b.fen(),
                    "played_san": b.san(chess.Move.from_uci(moves[k])),
                    "best_san": b.san(chess.Move.from_uci(best)) if best and chess.Move.from_uci(best) in b.legal_moves else None,
                    "spent": spent, "left": round(left), "opp_left": round(opp) if opp is not None else None,
                    "gap": gap, "drop": drop})
    return {"speeds": speeds, "moments": out, "pending": pending,
            "limits": {"critical": CRITICAL, "simple": SIMPLE, "error": ERROR}}
