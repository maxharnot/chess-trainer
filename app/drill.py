"""Opening drill: the app plays the opponent, Max answers from memory.

Opponent moves are drawn by popularity: what Max's own opponents played (opening tree) blended with what
players around his level play on Lichess. Branches with opening cards due for review are drawn more often.
Max's expected move is his repertoire move: the move he plays most in the position, unless Stockfish's stored
eval says it costs at least half a pawn, in which case Stockfish's move is the repair. Other moves are judged
by a live Stockfish search: nearly as good = fine but not the repertoire; worse = a mistake.
Where Max's games run out, the line goes on with Stockfish's move as "new theory" for up to ENGINE_EXTRA of his
moves, with opponent moves from Lichess, so gaps such as an unfamiliar popular reply can be prepared too.
"""
import random
import chess, chess.engine
from . import db, openings, explorer
from .engine import play_engine, score_cp

REP_SHARE = 0.25     # a move played in at least 25% of Max's games here counts as repertoire too
MIN_REP_GAMES = 2    # fewer games in a position = no theory yet
BAD = -50            # eval drop (cp, Max's view) that marks a repertoire move as a mistake to repair
ALT_TOL = 30         # live check: a non-repertoire move within 30 cp of the best is "also good"
MIN_OPP_SHARE = 0.03 # rare Lichess moves are ignored
DUE_BOOST = 3        # weight factor for branches with cards due today
CHECK_NODES = 400000
ENGINE_EXTRA = 3     # beyond his own games, Max's moves come from Stockfish for at most this many moves
ENGINE_NODES = 1500000

def board_at(path):
    b = chess.Board()
    for u in path.split():
        b.push(chess.Move.from_uci(u))
    return b

def engine_best(b):
    """Stockfish's move in a position (cached per position): the 'new theory' beyond Max's own games."""
    key = " ".join(b.fen().split()[:4])
    r = db.one("SELECT uci, san FROM engine_best WHERE key=?", (key,))
    if r:
        return r
    info = play_engine.analyse(b, chess.engine.Limit(nodes=ENGINE_NODES))
    pv = info.get("pv")
    if not pv:
        return None
    cp, _ = score_cp(info["score"].pov(b.turn))
    r = {"uci": pv[0].uci(), "san": b.san(pv[0])}
    db.exec_("INSERT OR REPLACE INTO engine_best(key, uci, san, cp, nodes) VALUES(?,?,?,?,?)", (key, r["uci"], r["san"], cp, ENGINE_NODES))
    return r

def _theory_games(color, prefixes):
    """Games continuing from each prefix (= how much own theory Max has there)."""
    if not prefixes:
        return {}
    q = ",".join("?" * len(prefixes))
    return {r["parent"]: r["g"] for r in db.rows(f"SELECT parent, SUM(games) g FROM opening_nodes WHERE color=? AND parent IN ({q}) GROUP BY parent",
                                                  (color, *prefixes))}

def engine_moves_used(color, path):
    """How many of Max's earlier moves in `path` were played where his games had no theory."""
    u = path.split()
    mine = [" ".join(u[:i]) for i in range(len(u)) if (i % 2 == 0) == (color == "w")]
    g = _theory_games(color, mine)
    return sum(1 for p in mine if g.get(p, 0) < MIN_REP_GAMES)

def repertoire(color, path, engine=True):
    """What Max should play at `path` (his turn): from his games, else (engine=True) Stockfish's move
    for up to ENGINE_EXTRA moves beyond his games. None when there is nothing to drill."""
    own = _own_repertoire(color, path)
    if own or not engine:
        return own
    b = board_at(path)
    if b.turn != (chess.WHITE if color == "w" else chess.BLACK) or b.is_game_over():
        return None
    if engine_moves_used(color, path) >= ENGINE_EXTRA:
        return None
    best = engine_best(b)
    if not best:
        return None
    return {"expected_uci": best["uci"], "expected_san": best["san"], "accepted": [best["uci"]], "fix": False,
            "was_san": None, "was_delta": None, "games": 0, "source": "engine"}

def choice(color, path):
    return db.one("SELECT uci, san FROM repertoire_choice WHERE color=? AND path=?", (color, path))

def set_choice(color, path, uci):
    """Max's explicit repertoire move for a position (None clears it). It wins over his game statistics
    and over Stockfish's repair, e.g. to keep a gambit the engine rates slightly worse."""
    if not uci:
        db.exec_("DELETE FROM repertoire_choice WHERE color=? AND path=?", (color, path)); return None
    b = board_at(path)
    mv = chess.Move.from_uci(uci)
    if mv not in b.legal_moves or b.turn != (chess.WHITE if color == "w" else chess.BLACK):
        raise ValueError("not Max's legal move")
    san = b.san(mv)
    db.exec_("INSERT OR REPLACE INTO repertoire_choice(color, path, uci, san) VALUES(?,?,?,?)", (color, path, uci, san))
    return san

def _own_repertoire(color, path):
    d = openings.node(color, path)
    n, kids = d["node"], d["children"]
    total = sum(k["games"] for k in kids)
    if not d["my_turn"]:
        return None
    ch = choice(color, path)
    if ch:
        return {"expected_uci": ch["uci"], "expected_san": ch["san"], "accepted": [ch["uci"]], "fix": False,
                "was_san": None, "was_delta": None, "games": total, "source": "choice"}
    if not n or total < MIN_REP_GAMES:
        return None
    last = lambda k: k["path"].split()[-1]
    bad = lambda k: k["delta"] is not None and k["delta"] <= BAD
    main = kids[0]
    good = [k for k in kids if (k is main or k["games"] / total >= REP_SHARE) and not bad(k)]
    if good:
        exp_uci, exp_san = last(good[0]), good[0]["san"]
    else:  # the repair: a deeper search than the 40k-node game analysis
        best = engine_best(board_at(path))
        if not best:
            return None
        exp_uci, exp_san = best["uci"], best["san"]
    accepted = {last(k) for k in good} | {exp_uci}
    fix = bad(main) and exp_uci != last(main)
    return {"expected_uci": exp_uci, "expected_san": exp_san, "accepted": sorted(accepted),
            "fix": fix, "was_san": main["san"] if fix else None, "was_delta": main["delta"] if fix else None,
            "was_uci": last(main) if fix else None, "games": total, "source": "games"}

def _due_paths(color):
    return [r["path"] for r in db.rows("SELECT path FROM opening_cards WHERE color=? AND due<=?", (color, db.today()))]

def opponent_choices(color, path):
    """Candidate opponent moves with blended weights."""
    d = openings.node(color, path)
    b = board_at(path)
    me = chess.WHITE if color == "w" else chess.BLACK
    own = {k["path"].split()[-1]: k for k in d["children"]}
    own_total = sum(k["games"] for k in own.values())
    li = explorer.moves(b, me)
    li_moves = {m["uci"]: m for m in (li["moves"] if li else []) if m["share"] >= MIN_OPP_SHARE}
    due = _due_paths(color)
    out = []
    for u in set(own) | set(li_moves):
        p_own = own[u]["games"] / own_total if u in own and own_total else 0
        p_li = li_moves[u]["share"] if u in li_moves else 0
        w = (p_own + p_li) / 2 if own_total and li_moves else p_own or p_li
        child = (path + " " + u).strip()
        if any(p == child or p.startswith(child + " ") for p in due):
            w *= DUE_BOOST
        san = own[u]["san"] if u in own else li_moves[u]["san"]
        out.append({"uci": u, "san": san, "w": w, "own": own[u]["games"] if u in own else 0,
                    "li_share": round(100 * p_li) if u in li_moves else None})
    # a move one opponent played once and Lichess does not know is noise: skip it while there are real options
    solid = [c for c in out if c["own"] > 1 or c["li_share"] is not None]
    return (solid or out), li

def opponent_move(color, path):
    b = board_at(path)
    if len(path.split()) >= openings.MAX_PLY:
        return {"end": "Koniec drzewa (12 ruchów)."}
    choices, li = opponent_choices(color, path)
    if not choices:
        return {"end": "Tu kończą się dane o ruchach rywali."}
    c = random.choices(choices, weights=[x["w"] for x in choices])[0]
    src = []
    if c["own"]: src.append(f"Twoi rywale: {c['own']}×")
    if c["li_share"] is not None: src.append(f"Lichess: {c['li_share']}%")
    new_path = (path + " " + c["uci"]).strip()
    rep = repertoire(color, new_path)
    out = {"uci": c["uci"], "san": c["san"], "source": ", ".join(src), "path": new_path,
           "opening": li.get("opening") if li else None, "rep": rep is not None, "rep_source": rep and rep["source"]}
    if rep is None:
        nb = board_at(new_path)
        if not nb.is_game_over():
            info = play_engine.analyse(nb, chess.engine.Limit(nodes=CHECK_NODES))
            pv = info.get("pv")
            out["suggest_san"] = nb.san(pv[0]) if pv else None
        out["end"] = f"Koniec przygotowania: po {c['san']} to już {ENGINE_EXTRA} ruchy poza Twoimi partiami." \
            if engine_moves_used(color, new_path) >= ENGINE_EXTRA else f"Po {c['san']} linia się kończy."
    return out

def judge(color, path, uci):
    """Judge Max's move at `path`: 'ok' (repertoire), 'alt' (nearly as good, but not the repertoire) or 'wrong'."""
    rep = repertoire(color, path)
    b = board_at(path)
    if rep is not None and not uci:  # "Pokaż ruch"
        return {"result": "hint", "san": None, "expected_uci": rep["expected_uci"], "expected_san": rep["expected_san"], "source": rep["source"],
                "fix": rep["fix"], "was_san": rep["was_san"], "was_delta": rep["was_delta"], "was_uci": rep.get("was_uci")}
    try:
        mv = chess.Move.from_uci(uci)
    except ValueError:
        return {"result": "invalid"}
    if rep is None or mv not in b.legal_moves:
        return {"result": "invalid"}
    san = b.san(mv)
    res = {"san": san, "expected_uci": rep["expected_uci"], "expected_san": rep["expected_san"], "source": rep["source"],
           "fix": rep["fix"], "was_san": rep["was_san"], "was_delta": rep["was_delta"], "was_uci": rep.get("was_uci")}
    if uci in rep["accepted"]:
        res["result"] = "ok"
        return res
    me = b.turn
    best = play_engine.analyse(b, chess.engine.Limit(nodes=CHECK_NODES))
    b.push(mv)
    after = play_engine.analyse(b, chess.engine.Limit(nodes=CHECK_NODES)) if not b.is_game_over() else None
    cb, _ = score_cp(best["score"].pov(me))
    ca = score_cp(after["score"].pov(me))[0] if after else (10000 if b.is_checkmate() else 0)
    loss = max(0, cb - ca)
    res.update(result="alt" if loss <= ALT_TOL else "wrong", loss=loss, eval_after=ca)
    if res["result"] == "wrong" and after and after.get("pv"):
        res["punish_san"] = b.san(after["pv"][0])
    return res
