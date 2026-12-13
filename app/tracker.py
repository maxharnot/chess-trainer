"""Progress tracking: puzzle motifs, mastery levels, training calendar, and blunder motifs in real games."""
import json, datetime, collections
import chess
from . import db
from .engine import wp
from .explain import VAL, en_prise

STATUS_ORDER = ["new", "learning", "solid", "mastered"]
STATUS_PL = {"new": "Nowe", "learning": "W nauce", "solid": "Utrwalone", "mastered": "Opanowane"}

def status(p):
    """Mastery from the spaced-repetition box: box rises by one on every clean solve."""
    if not p["seen"]: return "new"
    if p["box"] >= 5: return "mastered"      # solved cleanly after a 30-day gap
    if p["box"] >= 3: return "solid"         # 3 clean solves in a row, days apart
    return "learning"

def _forks(b, sq, side):
    return [q for q in b.attacks(sq) if b.piece_at(q) and b.piece_at(q).color != side
            and (VAL[b.piece_at(q).piece_type] >= 3 or b.piece_at(q).piece_type == chess.KING)]

def classify(fen, line, kind):
    """One main motif per puzzle, from board geometry and the solution line (no text parsing)."""
    b = chess.Board(fen); me = b.turn
    moves = [chess.Move.from_uci(m) for m in (line or [])]
    first = moves[0]
    x = b.copy()
    for m in moves:
        if m not in x.legal_moves: break
        x.push(m)
        if x.is_checkmate(): return "Mat"
    a = b.copy(); a.push(first)
    if len(_forks(a, first.to_square, me)) >= 2: return "Podwójny atak"
    hang = en_prise(b, me)
    if hang and first.from_square == hang[0][0] and kind == "blunder": return "Ratowanie figury"
    if b.is_capture(first):
        t = b.piece_at(first.to_square)
        if t and (not b.attackers(not me, first.to_square) or VAL[t.piece_type] > VAL[b.piece_at(first.from_square).piece_type]):
            return "Bicie wiszącej figury"
    if sum(len(b.pieces(t, c)) for t in (chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN) for c in (True, False)) <= 4:
        return "Końcówka"
    if a.is_check(): return "Szach z zyskiem"
    return "Ukaranie błędu" if kind == "punish" else "Obrona / pozycja"

def backfill_motifs():
    for p in db.rows("SELECT id, fen, line, best_uci, kind FROM puzzles WHERE motif IS NULL"):
        line = json.loads(p["line"]) if p["line"] else [p["best_uci"]]
        db.exec_("UPDATE puzzles SET motif=? WHERE id=?", (classify(p["fen"], line, p["kind"]), p["id"]))

# ---------- blunder motifs in real games (uses stored evals; no engine) ----------
def game_blunder_motifs(row):
    me = chess.WHITE if row["color"] == "w" else chess.BLACK
    ev = json.loads(row["evals"]); mv = json.loads(row["moves"]); W = [wp(e[0]) for e in ev]
    out = collections.Counter(); b = chess.Board()
    for k, m in enumerate(mv):
        move = chess.Move.from_uci(m)
        if b.turn == me:
            if k >= 1 and W[k] - W[k - 1] >= 30 and W[k] - W[k + 1] >= 15:
                out["Nieukarany błąd rywala"] += 1
            if W[k] - W[k + 1] >= 30 and W[k] > 10:
                a = b.copy(); a.push(move); rep = ev[k + 1][2]
                if ev[k + 1][1] is not None and ev[k + 1][1] < 0: out["Dopuszczony mat"] += 1
                elif rep:
                    r = chess.Move.from_uci(rep)
                    if r in a.legal_moves and a.is_capture(r) and a.piece_at(r.to_square) and not a.attackers(me, r.to_square):
                        out["Podstawiona figura"] += 1
                    else:
                        a2 = a.copy(); a2.push(r) if r in a.legal_moves else None
                        if r in a.legal_moves and len(_forks(a2, r.to_square, not me)) >= 2: out["Przeoczony podwójny atak"] += 1
                        else: out["Inny błąd"] += 1
                else: out["Inny błąd"] += 1
        b.push(move)
    return out

def games_before_after():
    first = db.one("SELECT MIN(day) d FROM attempts")["d"]
    key = f"motif_cache_{db.one('SELECT COUNT(*) n FROM games WHERE analyzed=1')['n']}"
    cache = db.setting(key)
    if cache: per_game = json.loads(cache)
    else:
        per_game = []
        for g in db.rows("SELECT id,end_time,color,evals,moves FROM games WHERE analyzed=1 ORDER BY end_time"):
            per_game.append([g["end_time"], dict(game_blunder_motifs(g))])
        db.set_setting(key, json.dumps(per_game))
    cut = datetime.datetime.fromisoformat(first).timestamp() if first else None
    def rate(rows):
        n = len(rows); c = collections.Counter()
        for _, d in rows: c.update(d)
        return {"games": n, "per10": {k: round(10 * v / n, 2) for k, v in c.items()} if n else {}}
    before = [r for r in per_game if cut is None or r[0] < cut]
    after = [r for r in per_game if cut is not None and r[0] >= cut]
    return {"training_start": first, "before": rate(before[-300:]), "after": rate(after)}

def threat_summary():
    """Mastery per threat type and how often the threat was spotted on the first try (last 7 days vs before)."""
    ts = db.rows("SELECT id, kind, box, seen, correct, last_ts FROM threats")
    for t in ts: t["status"] = status(t)
    by_kind = collections.defaultdict(collections.Counter)
    for t in ts: by_kind[t["kind"]][t["status"]] += 1
    kinds = sorted(({"motif": k, **{s: c[s] for s in STATUS_ORDER}, "total": sum(c.values())} for k, c in by_kind.items()), key=lambda r: -r["total"])
    cut = (datetime.date.today() - datetime.timedelta(days=7)).isoformat()
    spot = {"7d": [0, 0], "before": [0, 0]}
    for a in db.rows("SELECT day, detail FROM attempts WHERE kind='threat'"):
        d = json.loads(a["detail"] or "{}")
        k = "7d" if a["day"] >= cut else "before"
        spot[k][0] += 1
        spot[k][1] += int(d.get("spot_tries", 1) == 0 and not d.get("shown_threat"))
    rate = lambda p: round(100 * p[1] / p[0]) if p[0] else None
    return {"totals": {s: sum(1 for t in ts if t["status"] == s) for s in STATUS_ORDER}, "kinds": kinds,
            "spot_7d": rate(spot["7d"]), "spot_before": rate(spot["before"]), "attempts_7d": spot["7d"][0]}

def summary():
    backfill_motifs()
    ps = db.rows("SELECT id, kind, motif, box, seen, correct, last_ts, game_id, fen, limit_s FROM puzzles")
    for p in ps: p["status"] = status(p)
    by_motif = collections.defaultdict(lambda: collections.Counter())
    for p in ps: by_motif[p["motif"]][p["status"]] += 1
    motifs = sorted(({"motif": m, **{s: c[s] for s in STATUS_ORDER}, "total": sum(c.values())} for m, c in by_motif.items()), key=lambda r: -r["total"])
    totals = collections.Counter(p["status"] for p in ps)
    since = (datetime.date.today() - datetime.timedelta(days=364)).isoformat()
    cal = db.rows("SELECT day, COUNT(*) n, SUM(ok) ok FROM attempts WHERE day>=? GROUP BY day", (since,))
    convs = db.rows("""SELECT c.id, c.eval_cp, c.how_lost, c.attempts, c.wins, c.box, g.end_time, g.opp_name, g.tc
                       FROM conversions c LEFT JOIN games g ON g.id=c.game_id WHERE c.attempts>0 ORDER BY c.last_ts DESC""")
    times = db.one("SELECT AVG(ms) a FROM attempts WHERE kind='puzzle' AND ok=1 AND ms IS NOT NULL AND day>=?", ((datetime.date.today() - datetime.timedelta(days=7)).isoformat(),))
    times0 = db.one("SELECT AVG(ms) a FROM attempts WHERE kind='puzzle' AND ok=1 AND ms IS NOT NULL AND day<?", ((datetime.date.today() - datetime.timedelta(days=7)).isoformat(),))
    return {"totals": {s: totals[s] for s in STATUS_ORDER}, "status_pl": STATUS_PL, "motifs": motifs,
            "puzzles": [{k: p[k] for k in ("id", "kind", "motif", "status", "seen", "correct", "last_ts", "fen", "limit_s")} for p in ps],
            "calendar": cal, "conversions": convs,
            "avg_ms_7d": times["a"], "avg_ms_before": times0["a"], "games": games_before_after(),
            "threats": threat_summary()}
