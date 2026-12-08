"""'Co grozi rywal?' trainer: positions from Max's games where the opponent had a threat and he ignored it.

A threat is found with a null-move search: give the opponent a free move in the position and see how much
that costs. Everything (the threat, accepted alternatives, good answers, explanations) comes from Stockfish
and board geometry, never from an LLM.
"""
import json
import chess, chess.engine
from . import db
from .engine import bg_engine, play_engine, score_cp, wp
from .explain import VAL, ACC, SN, fmt, line_gain, mat_words

MINE_NODES = 400000     # per analysis while mining (null-move multipv=3 + real position multipv=5)
LIVE_NODES = 200000     # per analysis when checking a move the user played
THREAT_MIN = 25         # win% Max loses if he ignores the threat (passes)
TOL = 8                 # win% tolerance for accepting another threat / another good answer
MAX_PER_GAME = 3

KINDS = ["Groźba mata", "Wisząca figura", "Podwójny atak", "Bicie z zyskiem", "Szach z zyskiem", "Promocja", "Atak na figurę", "Inna groźba"]


def null_board(b):
    """The same position with the opponent to move, as if Max passed. A fresh board, so no null move
    is ever sent to the engine. Only valid when the side to move is not in check."""
    n = b.copy(stack=False)
    n.push(chess.Move.null())
    return chess.Board(n.fen())


def _mine(piece_type, sq):
    fem = piece_type == chess.ROOK
    return f"{'twoją' if fem else 'twojego'} {ACC[piece_type]} na {SN(sq)}"


def classify(N, t, opp_mates):
    """Main type of the threat t (a move in the null-move board N), from geometry only."""
    me = not N.turn
    a = N.copy(); a.push(t)
    if a.is_checkmate() or opp_mates:
        return "Groźba mata"
    if N.is_capture(t):
        victim = N.piece_at(t.to_square) or chess.Piece(chess.PAWN, me)  # en passant
        attacker = N.piece_at(t.from_square)
        if not N.attackers(me, t.to_square) or VAL[victim.piece_type] > VAL[attacker.piece_type]:
            return "Wisząca figura"
    if len(_fork_targets(a, t.to_square, me)) >= 2:
        return "Podwójny atak"
    if t.promotion:
        return "Promocja"
    if N.is_capture(t):
        return "Bicie z zyskiem"
    if a.is_check():
        return "Szach z zyskiem"
    if _attacked_targets(a, t.to_square, me):
        return "Atak na figurę"
    return "Inna groźba"


def _fork_targets(b, sq, me):
    return [q for q in b.attacks(sq) if b.piece_at(q) and b.piece_at(q).color == me
            and (VAL[b.piece_at(q).piece_type] >= 3 or b.piece_at(q).piece_type == chess.KING)]


def _attacked_targets(b, sq, me):
    """Max's pieces (>= minor) the moved piece now attacks and that are worth more than it or undefended."""
    mover = VAL[b.piece_at(sq).piece_type]
    return [q for q in b.attacks(sq) if b.piece_at(q) and b.piece_at(q).color == me and b.piece_at(q).piece_type != chess.KING
            and VAL[b.piece_at(q).piece_type] >= 3 and (VAL[b.piece_at(q).piece_type] > mover or not b.attackers(me, q))]


def _describe(N, t, kind, tscore, pv, me):
    """'Groźba: Bxf3 – bije twojego skoczka na f3, którego nikt nie broni.'"""
    s = f"Groźba: {N.san(t)}"
    a = N.copy(); a.push(t)
    mate = tscore.mate()
    if a.is_checkmate():
        return s + " – to od razu mat."
    if kind == "Groźba mata":
        return s + (f" – prowadzi do mata w {abs(mate)}." if mate else " – prowadzi do mata.")
    if N.is_capture(t) and N.piece_at(t.to_square):
        v = N.piece_at(t.to_square)
        s += f" – bije {_mine(v.piece_type, t.to_square)}"
        if not N.attackers(me, t.to_square):
            s += ", której nikt nie broni" if v.piece_type == chess.ROOK else ", którego nikt nie broni"
        return s + "."
    if kind == "Podwójny atak":
        tg = _fork_targets(a, t.to_square, me)
        return s + " – atakuje naraz " + " oraz ".join(_mine(a.piece_at(q).piece_type, q) for q in tg[:2]) + "."
    if kind == "Atak na figurę":
        tg = _attacked_targets(a, t.to_square, me)
        s += " – atakuje " + " oraz ".join(_mine(a.piece_at(q).piece_type, q) for q in tg[:2])
    gain = line_gain(N, pv[:6], not me, 6)
    if gain >= 1 and mat_words(gain):
        return s + (", a" if kind == "Atak na figurę" else " –") + f" w linii silnika rywal wygrywa {mat_words(gain)}."
    if kind == "Inna groźba":
        return s + f". Linia silnika: {N.variation_san(pv[:4])}."
    return s + "."


def _is_real(N, pv, score, me):
    """A threat must take something: mate, or material for the opponent along the engine line (null-move
    board N, opponent to move). A big eval drop alone can also mean the opponent merely escapes Max's own threat."""
    if score.is_mate() and score.mate() < 0:
        return True
    return line_gain(N, pv[:6], not me, 6) >= 1


def _as_bad(alt, main):
    """Is the alternative threat (score from Max's view) about as dangerous as the main one? Win% alone is not
    enough in lost positions (-9 and a mate are both ~0%), so also compare centipawns and mate distance."""
    if main.is_mate() and main.mate() < 0:
        return alt.is_mate() and alt.mate() < 0 and abs(alt.mate()) <= abs(main.mate())
    a, m = score_cp(alt)[0], score_cp(main)[0]
    return wp(a) <= wp(m) + TOL and a <= m + 150


def _gen(score):
    """Evaluation in the genitive: 'z +0.8 do mata w 4 dla rywala'."""
    m = score.mate()
    if m is not None:
        return f"mata w {abs(m)} dla {'ciebie' if m > 0 else 'rywala'}"
    return f"{score.score() / 100:+.1f}"


def _eval_text(cp, mate):
    if mate is not None:
        return f"mat w {abs(mate)} dla {'ciebie' if mate > 0 else 'rywala'}"
    return f"{cp / 100:+.1f}"


def analyse_position(eng, P, played, reply, prev_san, opp_next):
    """Threat task for the position P (Max to move) or None if it does not qualify.
    played: Max's move in the game; reply: engine's best answer to it; opp_next: what the opponent really played."""
    me = P.turn
    N = null_board(P)
    tinfo = [i for i in eng.analyse(N, chess.engine.Limit(nodes=MINE_NODES), multipv=3) if i.get("pv")]
    dinfo = [i for i in eng.analyse(P, chess.engine.Limit(nodes=MINE_NODES), multipv=5) if i.get("pv")]
    if not tinfo or not dinfo:
        return None
    w_best = wp(score_cp(dinfo[0]["score"].pov(me))[0])
    w_thr = wp(score_cp(tinfo[0]["score"].pov(me))[0])
    if w_best < 30 or w_best - w_thr < THREAT_MIN:
        return None  # no real threat, or the position was already lost
    tscore = tinfo[0]["score"].pov(me)
    if not _is_real(N, tinfo[0]["pv"], tscore, me):
        return None  # passing only lets the opponent escape Max's own threat or improve: not a threat against Max
    threats = [i["pv"][0] for i in tinfo if _as_bad(i["score"].pov(me), tscore) and _is_real(N, i["pv"], i["score"].pov(me), me)]
    if reply not in threats:
        return None  # Max's mistake was something else than ignoring this threat
    defenses = [i["pv"][0] for i in dinfo if wp(score_cp(i["score"].pov(me))[0]) >= w_best - TOL]
    if played in defenses:
        return None  # deeper search says the game move was fine after all
    t = threats[0]
    kind = classify(N, t, tscore.is_mate() and tscore.mate() < 0)
    best = defenses[0]
    after = P.copy(); after.push(played)
    ex = []
    if prev_san:
        ex.append(f"Rywal zagrał {prev_san}.")
    ex.append(_describe(N, t, kind, tscore, tinfo[0]["pv"], me)
              + f" Gdybyś ją zignorował, ocena spadłaby z {_gen(dinfo[0]['score'].pov(me))} do {_gen(tscore)}."
              + (f" Równie groźne: {', '.join(N.san(m) for m in threats[1:])}." if len(threats) > 1 else ""))
    others = [P.san(m) for m in defenses[1:4]]
    ex.append(f"Najlepiej: {P.san(best)} (ocena {fmt(dinfo[0]['score'].pov(me))})."
              + (f" Też dobre: {', '.join(others)}." if others else ""))
    r_san = after.san(reply)
    g = f"W partii zagrałeś {P.san(played)}"
    g += f", a rywal od razu odpowiedział {r_san}." if opp_next == reply else f". Rywal mógł odpowiedzieć {r_san}, ale tego nie wykorzystał."
    ex.append(g)
    return {
        "fen": P.fen(), "threat_uci": t.uci(), "threat_san": N.san(t),
        "threats": [m.uci() for m in threats], "defenses": [m.uci() for m in defenses],
        "best_uci": best.uci(), "best_san": P.san(best), "played_san": P.san(played), "reply_san": r_san,
        "kind": kind, "ex": ex,
    }


def mine_game(row):
    """Find up to MAX_PER_GAME threat tasks in one analysed game: Max blundered (win% drop >= 30) and
    the opponent's best answer was a threat that already existed before his move."""
    eng = bg_engine()
    me = chess.WHITE if row["color"] == "w" else chess.BLACK
    evals = json.loads(row["evals"]); moves = json.loads(row["moves"])
    W = [wp(e[0]) for e in evals]
    b = chess.Board(); prev_san = None; found = 0
    for k, m in enumerate(moves):
        mv = chess.Move.from_uci(m)
        if (found < MAX_PER_GAME and b.turn == me and k >= 6 and W[k] - W[k + 1] >= 30 and W[k] >= 25
                and not b.is_check() and evals[k + 1][2]):
            tid = f"{row['id']}-t{k}"
            if not db.one("SELECT id FROM threats WHERE id=?", (tid,)):
                opp_next = chess.Move.from_uci(moves[k + 1]) if k + 1 < len(moves) else None
                t = analyse_position(eng, b, mv, chess.Move.from_uci(evals[k + 1][2]), prev_san, opp_next)
                if t:
                    db.exec_("""INSERT INTO threats(id,game_id,ply,fen,prev_uci,prev_san,threat_uci,threat_san,threats,defenses,
                                best_uci,best_san,played_san,reply_san,kind,ex,created,box,due)
                                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,0,?)""",
                             (tid, row["id"], k, t["fen"], moves[k - 1], prev_san, t["threat_uci"], t["threat_san"],
                              json.dumps(t["threats"]), json.dumps(t["defenses"]), t["best_uci"], t["best_san"],
                              t["played_san"], t["reply_san"], t["kind"], json.dumps(t["ex"], ensure_ascii=False),
                              db.today(), db.today()))
                    if not db.setting("threats_since"):
                        db.set_setting("threats_since", db.today())  # daily goal starts counting from here
                    found += 1
            else:
                found += 1
        prev_san = b.san(mv); b.push(mv)
    db.exec_("UPDATE games SET threats_mined=1 WHERE id=?", (row["id"],))


# ---------- live checks for moves that are not in the stored lists ----------
def _wp_after(b, mv, me):
    x = b.copy(); x.push(mv)
    if x.is_checkmate():
        return (100.0 if x.turn != me else 0.0), x, None
    if x.is_game_over():
        return 50.0, x, None
    info = play_engine.analyse(x, chess.engine.Limit(nodes=LIVE_NODES))
    cp, _ = score_cp(info["score"].pov(me))
    return wp(cp), x, info


def check_threat(fen, uci, expected):
    """Is the opponent move the user showed as dangerous as the stored threat?"""
    P = chess.Board(fen); me = P.turn; N = null_board(P)
    try:
        mv = chess.Move.from_uci(uci)
    except ValueError:
        return {"ok": False}
    if mv not in N.legal_moves:
        return {"ok": False}
    _, x, info = _wp_after(N, mv, me)
    if x.is_checkmate():
        return {"ok": True}
    if not info or not _is_real(N, [mv] + list(info.get("pv", []))[:5], info["score"].pov(me), me):
        return {"ok": False}  # does not win anything, however good the move is otherwise
    _, xe, ie = _wp_after(N, chess.Move.from_uci(expected), me)
    if xe.is_checkmate():
        return {"ok": False}  # the threat is mate in one; anything else is weaker
    return {"ok": bool(ie) and _as_bad(info["score"].pov(me), ie["score"].pov(me))}


def check_defense(fen, uci, expected):
    """Is the user's move as good as the best answer? If not, show the opponent's punishing reply."""
    P = chess.Board(fen); me = P.turn
    try:
        mv = chess.Move.from_uci(uci)
    except ValueError:
        return {"ok": False}
    if mv not in P.legal_moves:
        return {"ok": False}
    wu, x, info = _wp_after(P, mv, me)
    we, _, _ = _wp_after(P, chess.Move.from_uci(expected), me)
    if wu >= we - TOL:
        return {"ok": True}
    out = {"ok": False}
    if info and info.get("pv"):
        r = info["pv"][0]
        cp, mate = score_cp(info["score"].pov(me))
        out.update(reply=r.uci(), reply_san=x.san(r), eval=_eval_text(cp, mate))
    return out
