"""Plain-language explanations built ONLY from Stockfish output and board geometry (no LLM)."""
import chess, chess.engine
from .engine import score_cp

VAL = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9, chess.KING: 0}
ACC = {chess.PAWN: "pionka", chess.KNIGHT: "skoczka", chess.BISHOP: "gońca", chess.ROOK: "wieżę", chess.QUEEN: "hetmana", chess.KING: "króla"}
NOM = {chess.PAWN: "pionek", chess.KNIGHT: "skoczek", chess.BISHOP: "goniec", chess.ROOK: "wieża", chess.QUEEN: "hetman", chess.KING: "król"}
SN = chess.square_name

def material(b, side):
    return sum(VAL[p.piece_type] for p in b.piece_map().values() if p.color == side)

def mat_words(d):
    if d >= 8: return "hetmana (lub więcej)"
    if d >= 5: return "wieżę lub jej równowartość"
    if d >= 3: return "figurę"
    if d == 2: return "jakość lub dwa pionki"
    if d == 1: return "pionka"
    return None

def fmt(score):
    if score.is_mate():
        m = score.mate()
        return f"mat w {abs(m)}" if m > 0 else f"dostajesz mata w {abs(m)}"
    return f"{score.score()/100:+.1f}"

def line_gain(b, pv, side, plies):
    x = b.copy(); m0 = material(x, side) - material(x, not side)
    for mv in pv[:plies]:
        if mv not in x.legal_moves: break
        x.push(mv)
    return (material(x, side) - material(x, not side)) - m0

def en_prise(b, side):
    out = []
    for sq, p in b.piece_map().items():
        if p.color != side or p.piece_type == chess.KING: continue
        atk = b.attackers(not side, sq)
        if not atk: continue
        cheapest = min(VAL[b.piece_at(a).piece_type] or 100 for a in atk)
        if not b.attackers(side, sq) or cheapest < VAL[p.piece_type]:
            out.append((sq, p, min(atk, key=lambda a: VAL[b.piece_at(a).piece_type] or 100)))
    out.sort(key=lambda t: -VAL[t[1].piece_type])
    return out

def explain(engine, fen, best_uci, played_uci, kind, prev_san):
    b = chess.Board(fen); me = b.turn
    best = chess.Move.from_uci(best_uci)
    ib = engine.analyse(b, chess.engine.Limit(nodes=600000))
    pvb = ib.get("pv", [best]); sb = ib["score"].pov(me)
    parts = []
    if kind == "punish":
        parts.append(f"Rywal właśnie zagrał {prev_san}. To błąd, który można wykorzystać." if prev_san else "Rywal przed chwilą się pomylił. Znajdź, jak to wykorzystać.")
    else:
        hang = en_prise(b, me)
        if hang:
            sq, p, a = hang[0]; ap = b.piece_at(a); fem = p.piece_type == chess.ROOK
            s = f"Uwaga: {'twoja' if fem else 'twój'} {NOM[p.piece_type]} na {SN(sq)} jest {'atakowana' if fem else 'atakowany'} przez {ACC[ap.piece_type]} z {SN(a)}"
            s += ((" i nikt jej nie broni." if fem else " i nikt go nie broni.") if not b.attackers(me, sq) else ".")
            parts.append((f"Rywal zagrał {prev_san}. " if prev_san else "") + s)
        elif prev_san:
            parts.append(f"Rywal zagrał {prev_san}. Sprawdź, co teraz grozi.")
    desc = []
    if b.is_capture(best):
        cp_ = b.piece_at(best.to_square)
        if cp_: desc.append(f"bije {ACC[cp_.piece_type]} na {SN(best.to_square)}")
    x = b.copy(); x.push(best)
    if x.is_checkmate(): desc.append("daje mata")
    elif x.is_check(): desc.append("z szachem")
    tg = [q for q in x.attacks(best.to_square) if x.piece_at(q) and x.piece_at(q).color != me and (VAL[x.piece_at(q).piece_type] >= 3 or x.piece_at(q).piece_type == chess.KING)]
    if len(tg) >= 2:
        desc.append("atakuje naraz " + " oraz ".join(f"{ACC[x.piece_at(q).piece_type]} na {SN(q)}" for q in tg[:2]) + " (podwójny atak)")
    hang_now = en_prise(b, me)
    if hang_now and best.from_square == hang_now[0][0]:
        desc.append("przy okazji ratując zagrożoną bierkę" if b.is_capture(best) else "zabiera zagrożoną bierkę w bezpieczne miejsce")
    gain = line_gain(b, pvb[:6], me, 6)
    s = f"Rozwiązanie: {b.san(best)}" + (" " + ", ".join(desc) if desc else "") + "."
    cp, mate = score_cp(sb)
    if mate is not None and mate > 0: s += f" Prowadzi do mata w {mate} posunięciach."
    elif gain >= 1 and mat_words(gain) and cp >= 150: s += f" W linii silnika wygrywasz {mat_words(gain)}."
    elif gain >= 1 and cp < 150: s += " Odbijasz materiał i trzymasz pozycję."
    s += f" Ocena: {fmt(sb)}."
    parts.append(s)
    if played_uci:
        played = chess.Move.from_uci(played_uci)
        after = b.copy(); after.push(played)
        t = f"W partii zagrałeś {b.san(played)}."
        if not after.is_game_over():
            ip = engine.analyse(after, chess.engine.Limit(nodes=600000))
            pvp = ip.get("pv", []); sp = ip["score"].pov(me)
            rep = after.san(pvp[0]) if pvp else None
            loss = line_gain(after, pvp[:5], me, 5)
            if sp.is_mate() and sp.mate() < 0: t += f" Po tym rywal ma mata ({rep}…)."
            elif rep:
                if kind == "punish": t += f" Przewaga przepadła, rywal odpowiada {rep}."
                else:
                    t += f" Odpowiedź rywala {rep}"
                    t += f" i tracisz {mat_words(-loss)}." if loss <= -1 and mat_words(-loss) else " i pozycja wyraźnie się pogarsza."
            t += f" Ocena po twoim ruchu: {fmt(sp)}."
        parts.append(t)
    return parts, b.variation_san(pvb[:6])
