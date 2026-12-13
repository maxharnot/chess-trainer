"""Download games from chess.com, analyse them with Stockfish, mine puzzles and won-positions-to-convert."""
import io, json, re, time, threading, datetime, traceback
import chess, chess.pgn, chess.engine, requests
from . import db
from .engine import bg_engine, score_cp, wp
from .explain import explain

UA = {"User-Agent": "chess-trainer (personal use; chess.com user maxharnot)"}
NODES = 40000
STATUS = {"state": "idle", "msg": "", "done": 0, "total": 0, "last": None}
_lock = threading.Lock()

def game_id(link):
    return (link or "").rstrip("/").split("/")[-1]

# ---------- import ----------
def insert_pgn(pgn_text, me):
    g = chess.pgn.read_game(io.StringIO(pgn_text))
    if g is None: return None
    h = g.headers
    if h.get("Variant") and h.get("Variant") != "Standard": return None
    if h.get("SetUp") == "1": return None
    white = h.get("White", "").lower() == me.lower()
    if not white and h.get("Black", "").lower() != me.lower(): return None
    gid = game_id(h.get("Link"))
    if not gid or db.one("SELECT id FROM games WHERE id=?", (gid,)): return None
    res = h.get("Result")
    outcome = "draw" if res == "1/2-1/2" else ("win" if (res == "1-0") == white else "loss")
    moves, clocks = [], []
    node = g
    while node.variations:
        node = node.variations[0]; moves.append(node.move.uci()); clocks.append(node.clock())
    try:
        end = int(datetime.datetime.strptime(h.get("EndDate", h.get("UTCDate")) + " " + h.get("EndTime", "00:00:00"), "%Y.%m.%d %H:%M:%S").replace(tzinfo=datetime.timezone.utc).timestamp())
    except Exception:
        end = 0
    db.exec_("""INSERT INTO games(id,link,end_time,tc,color,result,term,my_rating,opp_rating,opp_name,eco_url,pgn,moves,clocks)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
             (gid, h.get("Link"), end, h.get("TimeControl"), "w" if white else "b", outcome, h.get("Termination"),
              int(h.get("WhiteElo" if white else "BlackElo", 0) or 0), int(h.get("BlackElo" if white else "WhiteElo", 0) or 0),
              h.get("Black" if white else "White"), h.get("ECOUrl", ""), pgn_text, json.dumps(moves), json.dumps(clocks)))
    return gid

def fetch_chesscom(me, months_back=12):
    arch = requests.get(f"https://api.chess.com/pub/player/{me}/games/archives", headers=UA, timeout=30).json()["archives"]
    last = db.one("SELECT MAX(end_time) t FROM games")["t"] or 0
    if last:
        d = datetime.datetime.utcfromtimestamp(last)
        start = d.year * 100 + d.month
    else:
        n = datetime.date.today(); y, m = n.year, n.month - months_back
        while m <= 0: m += 12; y -= 1
        start = y * 100 + m
    added = 0
    for url in arch:
        y, m = map(int, url.rstrip("/").split("/")[-2:])
        if y * 100 + m < start: continue
        STATUS["msg"] = f"Pobieram {y}-{m:02d}…"
        r = requests.get(url, headers=UA, timeout=60)
        for g in r.json().get("games", []):
            if g.get("rules") != "chess" or not g.get("pgn"): continue
            if insert_pgn(g["pgn"], me): added += 1
        time.sleep(0.3)
    try:
        st = requests.get(f"https://api.chess.com/pub/player/{me}/stats", headers=UA, timeout=30).json()
        for k, tc in [("chess_bullet", "bullet"), ("chess_blitz", "blitz"), ("chess_rapid", "rapid")]:
            if k in st:
                db.exec_("INSERT OR REPLACE INTO ratings(day,tc,rating) VALUES(?,?,?)", (db.today(), tc, st[k]["last"]["rating"]))
        db.set_setting("stats_json", json.dumps(st))
    except Exception:
        pass
    return added

# ---------- analysis ----------
def analyse_game(row):
    eng = bg_engine()
    me = chess.WHITE if row["color"] == "w" else chess.BLACK
    b = chess.Board(); evals = []
    def ev():
        if b.is_game_over():
            o = b.outcome()
            return [0 if o.winner is None else (10000 if o.winner == me else -10000), 0 if o.winner is not None else None, None]
        info = eng.analyse(b, chess.engine.Limit(nodes=NODES))
        cp, mate = score_cp(info["score"].pov(me)); pv = info.get("pv")
        return [cp, mate, pv[0].uci() if pv else None]
    evals.append(ev())
    for m in json.loads(row["moves"]):
        b.push(chess.Move.from_uci(m)); evals.append(ev())
    W = [wp(e[0]) for e in evals]
    blunders = 0
    for k in range(len(W) - 1):
        if (k % 2 == 0) == (me == chess.WHITE) and W[k] - W[k + 1] >= 30 and W[k] > 10:
            blunders += 1
    maxwp = max(W[:-1]) if len(W) > 1 else 50
    lw = 1 if row["result"] != "win" and maxwp >= 80 else 0
    db.exec_("UPDATE games SET evals=?, analyzed=1, blunders=?, max_wp=?, lost_winning=? WHERE id=?",
             (json.dumps(evals), blunders, maxwp, lw, row["id"]))

def _only_move(eng, b, nodes):
    """Best move if it is clearly the move to play (only good move, a mate, or a tactical follow-up)."""
    infos = eng.analyse(b, chess.engine.Limit(nodes=nodes), multipv=2)
    if len(infos) < 2 or "pv" not in infos[0]:
        return None  # a single legal move is not a real choice
    s1, m1 = score_cp(infos[0]["score"].pov(b.turn))
    s2, _ = score_cp(infos[1]["score"].pov(b.turn))
    bm = infos[0]["pv"][0]
    gap = wp(s1) - wp(s2)
    tactical = b.is_capture(bm) or b.gives_check(bm)
    if (m1 is not None and m1 > 0) or gap >= 20 or (tactical and wp(s1) >= 60):
        return bm
    return None

def extend_line(fen, best_uci, nodes=600000, max_user=4):
    """Solution line starting with best_uci: user and opponent moves alternate, ends on a user move.
    The opponent plays Stockfish's best defence; the line continues while the user's move stays forced."""
    eng = bg_engine()
    b = chess.Board(fen); line = [best_uci]; b.push(chess.Move.from_uci(best_uci)); n = 1
    while not b.is_game_over():
        info = eng.analyse(b, chess.engine.Limit(nodes=nodes))
        s, m = score_cp(info["score"].pov(not b.turn))
        if n >= max_user and not (m is not None and m > 0 and n < 6):
            break
        pv = info.get("pv")
        if not pv: break
        opp = pv[0]; b.push(opp)
        if b.is_game_over(): break
        u = _only_move(eng, b, nodes)
        if u is None: break
        line += [opp.uci(), u.uci()]; b.push(u); n += 1
    return line

def backfill_lines():
    todo = db.rows("SELECT id, fen, best_uci FROM puzzles WHERE line IS NULL")
    STATUS.update(state="lines", total=len(todo), done=0)
    for i, p in enumerate(todo):
        STATUS["msg"] = f"Rozbudowuję zadania w kombinacje {i+1}/{len(todo)}"
        db.exec_("UPDATE puzzles SET line=?, motif=NULL WHERE id=?", (json.dumps(extend_line(p["fen"], p["best_uci"])), p["id"]))
        STATUS["done"] = i + 1

def mine_game(row, verify_nodes=800000):
    """Create puzzles (own blunders, unpunished opponent blunders) and conversion positions from one analysed game."""
    eng = bg_engine()
    me = chess.WHITE if row["color"] == "w" else chess.BLACK
    evals = json.loads(row["evals"]); moves = json.loads(row["moves"])
    W = [wp(e[0]) for e in evals]
    b = chess.Board(); prev_san = None; cands = []
    for k, m in enumerate(moves):
        mv = chess.Move.from_uci(m)
        if b.turn == me and k >= 8:
            drop = W[k] - W[k + 1]
            kind = None
            if k >= 1 and W[k] - W[k - 1] >= 30 and drop >= 15: kind = "punish"
            elif drop >= 30 and 25 <= W[k] <= 97: kind = "blunder"
            if kind: cands.append((k, b.fen(), m, kind, prev_san))
        prev_san = b.san(mv); b.push(mv)
    for k, fen, played, kind, ps in cands[:6]:
        pid = f"{row['id']}-{k}"
        if db.one("SELECT id FROM puzzles WHERE id=?", (pid,)): continue
        bb = chess.Board(fen)
        infos = eng.analyse(bb, chess.engine.Limit(nodes=verify_nodes), multipv=2)
        if len(infos) < 2 or "pv" not in infos[0]: continue
        best = score_cp(infos[0]["score"].pov(bb.turn))[0]; second = score_cp(infos[1]["score"].pov(bb.turn))[0]
        bm = infos[0]["pv"][0]
        if bm.uci() == played or best < -50 or wp(best) - wp(second) < 25: continue
        ex, pv = explain(eng, fen, bm.uci(), played, kind, ps)
        line = extend_line(fen, bm.uci())
        db.exec_("""INSERT INTO puzzles(id,game_id,ply,fen,best_uci,best_san,played_san,pv,kind,ex,created,box,due,line)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?,0,?,?)""",
                 (pid, row["id"], k, fen, bm.uci(), bb.san(bm), bb.san(chess.Move.from_uci(played)), pv, kind,
                  json.dumps(ex, ensure_ascii=False), db.today(), db.today(), json.dumps(line)))
    # conversion: lost/drawn game where I was clearly winning -> last own-turn position with wp>=85 before the collapse
    if row["result"] != "win":
        b = chess.Board(); best_k = None
        for k, m in enumerate(moves):
            if b.turn == me and W[k] >= 85 and abs(evals[k][0]) < 9000:
                best_k = (k, b.fen(), evals[k][0])
            b.push(chess.Move.from_uci(m))
        if best_k:
            k, fen, cp = best_k
            cid = f"{row['id']}-c{k}"
            how = "na czas" if "time" in (row["term"] or "") else ("remis" if row["result"] == "draw" else "błąd")
            db.exec_("""INSERT OR IGNORE INTO conversions(id,game_id,ply,fen,eval_cp,how_lost,created,due)
                        VALUES(?,?,?,?,?,?,?,?)""", (cid, row["id"], k, fen, cp, how, db.today(), db.today()))
    db.exec_("UPDATE games SET mined=1 WHERE id=?", (row["id"],))

def run_sync(fetch=True):
    if not _lock.acquire(blocking=False):
        return False
    def work():
        try:
            me = db.setting("username", "maxharnot")
            if fetch:
                STATUS.update(state="fetch", msg="Łączę z chess.com…")
                try:
                    n = fetch_chesscom(me); STATUS["msg"] = f"Nowe partie: {n}"
                except Exception as e:
                    STATUS["msg"] = f"Nie udało się pobrać partii: {e}"
            todo = db.rows("SELECT * FROM games WHERE analyzed=0 ORDER BY end_time DESC")
            STATUS.update(state="analyse", total=len(todo), done=0)
            for i, r in enumerate(todo):
                STATUS["msg"] = f"Analizuję partię {i+1}/{len(todo)}"
                analyse_game(r); STATUS["done"] = i + 1
            backfill_lines()
            tomine = db.rows("SELECT * FROM games WHERE analyzed=1 AND mined=0 ORDER BY end_time DESC")
            STATUS.update(state="mine", total=len(tomine), done=0)
            for i, r in enumerate(tomine):
                STATUS["msg"] = f"Szukam zadań w partii {i+1}/{len(tomine)}"
                mine_game(r); STATUS["done"] = i + 1
            STATUS.update(state="openings", msg="Aktualizuję drzewo debiutów…")
            try:
                from . import openings
                with openings._lock: openings.build()
            except Exception:
                traceback.print_exc()
            from . import threats
            tm = db.rows("SELECT * FROM games WHERE analyzed=1 AND threats_mined=0 ORDER BY end_time DESC")
            STATUS.update(state="threats", total=len(tm), done=0)
            for i, r in enumerate(tm):
                STATUS["msg"] = f"Szukam przeoczonych groźb w partii {i+1}/{len(tm)}"
                try:
                    threats.mine_game(r)
                except Exception:  # one odd position must not stop the whole background run
                    traceback.print_exc()
                    db.exec_("UPDATE games SET threats_mined=1 WHERE id=?", (r["id"],))
                STATUS["done"] = i + 1
            from . import plans
            pm = db.rows("SELECT * FROM games WHERE analyzed=1 AND plans_mined=0 ORDER BY end_time DESC")
            STATUS.update(state="plans", total=len(pm), done=0)
            for i, r in enumerate(pm):
                STATUS["msg"] = f"Szukam pozycji do planowania w partii {i+1}/{len(pm)}"
                try:
                    plans.mine_game(r)
                except Exception:
                    traceback.print_exc()
                    db.exec_("UPDATE games SET plans_mined=1 WHERE id=?", (r["id"],))
                STATUS["done"] = i + 1
            from . import clock
            cm = db.rows("SELECT * FROM games WHERE analyzed=1 AND clock_mined=0 ORDER BY end_time DESC")
            STATUS.update(state="clock", total=len(cm), done=0)
            for i, r in enumerate(cm):
                STATUS["msg"] = f"Analizuję zużycie czasu w partii {i+1}/{len(cm)}"
                try:
                    clock.mine_game(r)
                except Exception:
                    traceback.print_exc()
                    db.exec_("UPDATE games SET clock_mined=1 WHERE id=?", (r["id"],))
                STATUS["done"] = i + 1
            STATUS.update(state="idle", msg="Gotowe.", last=datetime.datetime.now().isoformat(timespec="minutes"))
            db.set_setting("last_sync", STATUS["last"])
        except Exception as e:
            traceback.print_exc(); STATUS.update(state="error", msg=str(e))
        finally:
            _lock.release()
    threading.Thread(target=work, daemon=True).start()
    return True
