"""Local web server: http://localhost:5317"""
import json, datetime, os, threading, webbrowser
import chess, chess.engine
from flask import Flask, jsonify, request, send_from_directory
from . import db, sync, openings, explorer, drill, gaps
from .engine import play_engine, score_cp

STATIC = os.path.join(os.path.dirname(__file__), "static")
app = Flask(__name__, static_folder=STATIC, static_url_path="/static")
app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 0  # always revalidate JS/CSS so an update is picked up at once
INTERVALS = [1, 3, 7, 14, 30, 60]  # days, by Leitner box

def now(): return datetime.datetime.now().isoformat(timespec="seconds")
def add_days(n): return (datetime.date.today() + datetime.timedelta(days=n)).isoformat()

def goals(day=None):
    mins = int(db.setting("daily_minutes", "20"))
    # threats count towards the plan only from the day the first ones were mined, so past streaks stay intact
    since = db.setting("threats_since")
    threats = max(3, mins // 4) if since and (day or db.today()) >= since else 0
    # opening practice joins the plan from the day this version first ran, for the same reason
    osince = db.setting("openings_since")
    if not osince:
        osince = db.today(); db.set_setting("openings_since", osince)
    openings = (5 if mins >= 20 else 3) if (day or db.today()) >= osince else 0
    return {"minutes": mins, "puzzles": max(5, mins // 2), "conversions": 1 if mins >= 15 else 0, "threats": threats,
            "openings": openings}

def day_done(day):
    """(puzzles, conversions, threats, openings) done on `day`; openings = first tries in the drill + tutorial lines."""
    r = db.one("""SELECT SUM(kind='puzzle') p, SUM(kind='conversion') c, SUM(kind='threat') t,
                         SUM(kind IN ('opening','lesson')) o FROM attempts WHERE day=?""", (day,))
    return (r["p"] or 0), (r["c"] or 0), (r["t"] or 0), (r["o"] or 0)

def goal_met(day):
    g = goals(day); p, c, t, o = day_done(day)
    return p >= g["puzzles"] and c >= g["conversions"] and t >= g["threats"] and o >= g["openings"]

def streak():
    d = datetime.date.today(); n = 0
    if not goal_met(d.isoformat()): d -= datetime.timedelta(days=1)
    while goal_met(d.isoformat()):
        n += 1; d -= datetime.timedelta(days=1)
    return n

@app.get("/")
def index():
    return send_from_directory(STATIC, "index.html")

@app.get("/api/today")
def today():
    g = goals(); p, c, t, o = day_done(db.today())
    due_p = db.one("SELECT COUNT(*) n FROM puzzles WHERE due<=?", (db.today(),))["n"]
    due_c = db.one("SELECT COUNT(*) n FROM conversions WHERE due<=?", (db.today(),))["n"]
    due_t = db.one("SELECT COUNT(*) n FROM threats WHERE due<=?", (db.today(),))["n"]
    due_o = db.one("SELECT COUNT(*) n FROM opening_cards WHERE due<=?", (db.today(),))["n"]
    week = []
    for i in range(6, -1, -1):
        d = (datetime.date.today() - datetime.timedelta(days=i)).isoformat()
        week.append({"day": d, "met": goal_met(d), "count": sum(day_done(d))})
    best = int(db.setting("best_streak", "0")); s = streak()
    if s > best: db.set_setting("best_streak", s); best = s
    tot = db.one("SELECT COUNT(*) n, SUM(box>=3) learned FROM puzzles")
    return jsonify(goal=g, done={"puzzles": p, "conversions": c, "threats": t, "openings": o},
                   due={"puzzles": due_p, "conversions": due_c, "threats": due_t, "openings": due_o},
                   streak=s, best_streak=best, week=week, puzzles_total=tot["n"], puzzles_learned=tot["learned"] or 0,
                   sync=sync.STATUS, last_sync=db.setting("last_sync"), username=db.setting("username"))

# ---------- puzzles ----------
def puzzle_out(p):
    g = db.one("SELECT link,tc,end_time,color,opp_name,opp_rating FROM games WHERE id=?", (p["game_id"],)) or {}
    p = dict(p); p["ex"] = json.loads(p["ex"] or "[]"); p["game"] = g
    p["line"] = json.loads(p.get("line") or "null") or [p["best_uci"]]
    b = chess.Board(p["fen"])
    p["line_san"] = b.variation_san([chess.Move.from_uci(m) for m in p["line"]])
    return p

@app.get("/api/puzzle/next")
def puzzle_next():
    kind = request.args.get("kind")
    skip = request.args.get("skip", "")
    q = "SELECT * FROM puzzles WHERE due<=? AND id!=?" + (" AND kind=?" if kind else "") + " ORDER BY box ASC, COALESCE(last_ts,'') ASC, RANDOM() LIMIT 1"
    args = [db.today(), skip] + ([kind] if kind else [])
    p = db.one(q, args)
    if not p:  # nothing due: give the next one coming up, flagged as extra
        q = "SELECT * FROM puzzles WHERE id!=?" + (" AND kind=?" if kind else "") + " ORDER BY due ASC, RANDOM() LIMIT 1"
        p = db.one(q, [skip] + ([kind] if kind else []))
        if not p: return jsonify(None)
        out = puzzle_out(p); out["extra"] = True; return jsonify(out)
    return jsonify(puzzle_out(p))

@app.post("/api/puzzle/<pid>/answer")
def puzzle_answer(pid):
    ok = bool(request.json.get("ok"))
    p = db.one("SELECT * FROM puzzles WHERE id=?", (pid,))
    if not p: return jsonify(error="not found"), 404
    box = min(p["box"] + 1, len(INTERVALS) - 1) if ok else 0
    due = add_days(INTERVALS[p["box"]]) if ok else db.today()
    db.exec_("UPDATE puzzles SET box=?, due=?, seen=seen+1, correct=correct+?, last_ts=? WHERE id=?", (box, due, int(ok), now(), pid))
    ms = request.json.get("ms")
    db.exec_("INSERT INTO attempts(kind,ref_id,ts,day,ok,ms) VALUES('puzzle',?,?,?,?,?)", (pid, now(), db.today(), int(ok), int(ms) if ms else None))
    return jsonify(box=box, due=due)

@app.get("/api/puzzle/<pid>")
def puzzle_get(pid):
    p = db.one("SELECT * FROM puzzles WHERE id=?", (pid,))
    return jsonify(puzzle_out(p) if p else None)

@app.get("/api/puzzle/<pid>/history")
def puzzle_history(pid):
    return jsonify(db.rows("SELECT ts, ok, ms FROM attempts WHERE kind='puzzle' AND ref_id=? ORDER BY ts", (pid,)))

@app.get("/api/tracker")
def tracker_api():
    from . import tracker
    return jsonify(tracker.summary())

@app.get("/api/clock")
def clock_api():
    from . import clock
    return jsonify(clock.summary())

@app.post("/api/puzzle/check")
def puzzle_check():
    """Is the user's move (not the stored one) just as good? If so, continue the puzzle with live engine moves."""
    from .engine import wp
    j = request.json; b = chess.Board(j["fen"]); me = b.turn
    def ev_after(uci):
        x = b.copy(); x.push(chess.Move.from_uci(uci))
        if x.is_checkmate(): return 100000, 1, x
        if x.is_game_over(): return 0, None, x
        info = play_engine.analyse(x, chess.engine.Limit(nodes=200000))
        cp, mate = score_cp(info["score"].pov(me)); return cp, mate, x
    try:
        mv = chess.Move.from_uci(j["uci"])
        if mv not in b.legal_moves: return jsonify(ok=False)
    except ValueError:
        return jsonify(ok=False)
    ca, ma, after = ev_after(j["uci"]); ce, me_, _ = ev_after(j["expected"])
    good = (ma is not None and ma > 0) or (wp(ca) >= wp(ce) - 6 and not (me_ is not None and me_ > 0 and ma is None))
    if not good: return jsonify(ok=False)
    out = {"ok": True, "mate": after.is_checkmate()}
    if not after.is_game_over():
        r = play_engine.play(after, chess.engine.Limit(nodes=200000))
        out["reply"] = r.move.uci(); out["reply_san"] = after.san(r.move); after.push(r.move)
        if not after.is_game_over():
            info = play_engine.analyse(after, chess.engine.Limit(nodes=200000))
            out["next"] = info["pv"][0].uci() if info.get("pv") else None
    return jsonify(out)

# ---------- threats ("Co grozi rywal?") ----------
def threat_out(t):
    g = db.one("SELECT link,tc,end_time,color,opp_name,opp_rating FROM games WHERE id=?", (t["game_id"],)) or {}
    t = dict(t); t["game"] = g
    for k in ("ex", "threats", "defenses"): t[k] = json.loads(t[k] or "[]")
    return t

@app.get("/api/threat/next")
def threat_next():
    skip = request.args.get("skip", "")
    t = db.one("SELECT * FROM threats WHERE due<=? AND id!=? ORDER BY box ASC, COALESCE(last_ts,'') ASC, RANDOM() LIMIT 1", (db.today(), skip))
    extra = False
    if not t:  # nothing due: give the next one coming up, flagged as extra
        t = db.one("SELECT * FROM threats WHERE id!=? ORDER BY due ASC, RANDOM() LIMIT 1", (skip,)); extra = True
    if not t: return jsonify(None)
    out = threat_out(t); out["extra"] = extra
    return jsonify(out)

@app.get("/api/threat/progress")
def threat_progress():
    # shown while there are no tasks yet: how far the background threat mining has got
    g = db.one("SELECT COUNT(*) AS n, COALESCE(SUM(analyzed=1 AND threats_mined=1),0) AS mined FROM games")
    found = db.one("SELECT COUNT(*) AS n FROM threats")["n"]
    return jsonify(found=found, mined=g["mined"], games=g["n"], state=sync.STATUS["state"])

@app.get("/api/threat/<tid>")
def threat_get(tid):
    t = db.one("SELECT * FROM threats WHERE id=?", (tid,))
    return jsonify(threat_out(t) if t else None)

@app.post("/api/threat/<tid>/answer")
def threat_answer(tid):
    ok = bool(request.json.get("ok"))
    t = db.one("SELECT * FROM threats WHERE id=?", (tid,))
    if not t: return jsonify(error="not found"), 404
    box = min(t["box"] + 1, len(INTERVALS) - 1) if ok else 0
    due = add_days(INTERVALS[t["box"]]) if ok else db.today()
    db.exec_("UPDATE threats SET box=?, due=?, seen=seen+1, correct=correct+?, last_ts=? WHERE id=?", (box, due, int(ok), now(), tid))
    ms = request.json.get("ms")
    db.exec_("INSERT INTO attempts(kind,ref_id,ts,day,ok,ms,detail) VALUES('threat',?,?,?,?,?,?)",
             (tid, now(), db.today(), int(ok), int(ms) if ms else None, json.dumps(request.json.get("detail", {}))))
    return jsonify(box=box, due=due)

@app.get("/api/threat/<tid>/history")
def threat_history(tid):
    return jsonify(db.rows("SELECT ts, ok, ms FROM attempts WHERE kind='threat' AND ref_id=? ORDER BY ts", (tid,)))

@app.post("/api/threat/check")
def threat_check():
    """A move that is not in the stored lists: stage 'spot' = an opponent move shown as the threat,
    stage 'defend' = Max's own answer. Judged live by Stockfish."""
    from . import threats
    j = request.json
    fn = threats.check_threat if j.get("stage") == "spot" else threats.check_defense
    return jsonify(fn(j["fen"], j["uci"], j["expected"]))

# ---------- middlegame plans ----------
@app.get("/api/plan/next")
def plan_next():
    from . import plans
    skip = request.args.get("skip", "")
    p = db.one("SELECT * FROM plans WHERE due<=? AND id!=? ORDER BY box ASC, COALESCE(last_ts,'') ASC, RANDOM() LIMIT 1", (db.today(), skip))
    extra = False
    if not p:
        p = db.one("SELECT * FROM plans WHERE id!=? ORDER BY due ASC, RANDOM() LIMIT 1", (skip,)); extra = True
    if not p:
        g = db.one("SELECT COUNT(*) n, COALESCE(SUM(analyzed=1 AND plans_mined=1),0) m FROM games")
        return jsonify({"empty": True, "mined": g["m"], "games": g["n"], "state": sync.STATUS["state"]})
    o = plans.out(p); o["extra"] = extra
    return jsonify(o)

@app.post("/api/plan/<pid>/check")
def plan_check(pid):
    from . import plans
    return jsonify(plans.check(pid, request.json.get("uci", "")))

@app.post("/api/plan/<pid>/answer")
def plan_answer(pid):
    ok = bool(request.json.get("ok"))
    p = db.one("SELECT * FROM plans WHERE id=?", (pid,))
    if not p: return jsonify(error="not found"), 404
    box = min(p["box"] + 1, len(INTERVALS) - 1) if ok else 0
    due = add_days(INTERVALS[p["box"]]) if ok else db.today()
    db.exec_("UPDATE plans SET box=?, due=?, seen=seen+1, correct=correct+?, last_ts=? WHERE id=?", (box, due, int(ok), now(), pid))
    db.exec_("INSERT INTO attempts(kind,ref_id,ts,day,ok) VALUES('plan',?,?,?,?)", (pid, now(), db.today(), int(ok)))
    return jsonify(box=box, due=due)

# ---------- conversions ----------
@app.get("/api/conversion/next")
def conversion_next():
    skip = request.args.get("skip", "")
    c = db.one("SELECT * FROM conversions WHERE due<=? AND id!=? ORDER BY box ASC, COALESCE(last_ts,'') ASC, RANDOM() LIMIT 1", (db.today(), skip))
    extra = False
    if not c:
        c = db.one("SELECT * FROM conversions WHERE id!=? ORDER BY due ASC, RANDOM() LIMIT 1", (skip,)); extra = True
    if not c: return jsonify(None)
    g = db.one("SELECT link,tc,end_time,color,opp_name,result,term FROM games WHERE id=?", (c["game_id"],)) or {}
    c = dict(c); c["game"] = g; c["extra"] = extra
    return jsonify(c)

@app.post("/api/conversion/<cid>/result")
def conversion_result(cid):
    won = bool(request.json.get("won"))
    c = db.one("SELECT * FROM conversions WHERE id=?", (cid,))
    if not c: return jsonify(error="not found"), 404
    box = min(c["box"] + 1, len(INTERVALS) - 1) if won else 0
    due = add_days(INTERVALS[c["box"]]) if won else add_days(1)
    db.exec_("UPDATE conversions SET box=?, due=?, attempts=attempts+1, wins=wins+?, last_ts=? WHERE id=?", (box, due, int(won), now(), cid))
    db.exec_("INSERT INTO attempts(kind,ref_id,ts,day,ok,detail) VALUES('conversion',?,?,?,?,?)",
             (cid, now(), db.today(), int(won), json.dumps(request.json.get("detail", {}))))
    return jsonify(box=box, due=due)

# ---------- engine ----------
@app.post("/api/engine/move")
def engine_move():
    j = request.json; b = chess.Board(j["fen"])
    if b.is_game_over(): return jsonify(gameover=True)
    elo = j.get("elo")
    r = play_engine.play(b, chess.engine.Limit(time=float(j.get("movetime", 0.4))), elo=elo if elo else None)
    san = b.san(r.move); b.push(r.move)
    return jsonify(uci=r.move.uci(), san=san, fen=b.fen())

@app.post("/api/engine/eval")
def engine_eval():
    j = request.json; b = chess.Board(j["fen"])
    pov = chess.WHITE if j.get("pov", "w") == "w" else chess.BLACK
    if b.is_game_over():
        o = b.outcome(); cp = 0 if o.winner is None else (10000 if o.winner == pov else -10000)
        return jsonify(cp=cp, mate=None, best=None)
    info = play_engine.analyse(b, chess.engine.Limit(nodes=int(j.get("nodes", 150000))))
    cp, mate = score_cp(info["score"].pov(pov)); pv = info.get("pv")
    return jsonify(cp=cp, mate=mate, best=pv[0].uci() if pv else None, best_san=b.san(pv[0]) if pv else None)

# ---------- progress ----------
@app.get("/api/stats")
def stats():
    gs = db.rows("SELECT end_time,tc,result,term,blunders,lost_winning,my_rating,analyzed FROM games ORDER BY end_time")
    weeks = {}
    for g in gs:
        d = datetime.date.fromtimestamp(g["end_time"])
        wk = (d - datetime.timedelta(days=d.weekday())).isoformat()
        w = weeks.setdefault(wk, {"week": wk, "games": 0, "an": 0, "blunders": 0, "losses": 0, "lost_winning": 0, "timeouts": 0, "bullet": None, "blitz": None})
        w["games"] += 1
        if g["analyzed"]: w["an"] += 1; w["blunders"] += g["blunders"] or 0
        if g["result"] == "loss":
            w["losses"] += 1; w["lost_winning"] += g["lost_winning"] or 0
            if "time" in (g["term"] or ""): w["timeouts"] += 1
        if g["tc"] == "120+1": w["bullet"] = g["my_rating"]
        if g["tc"] == "180+2": w["blitz"] = g["my_rating"]
    out = list(weeks.values())[-16:]
    for w in out:
        w["bpg"] = round(w["blunders"] / w["an"], 2) if w["an"] else None
        w["lw_share"] = round(100 * w["lost_winning"] / w["losses"]) if w["losses"] else None
    pa = db.one("SELECT COUNT(*) n, SUM(ok) ok FROM attempts WHERE kind='puzzle' AND day>=?", (add_days(-7),))
    ca = db.one("SELECT COUNT(*) n, SUM(ok) ok FROM attempts WHERE kind='conversion' AND day>=?", (add_days(-7),))
    return jsonify(weeks=out, puzzles7={"n": pa["n"], "ok": pa["ok"] or 0}, conv7={"n": ca["n"], "ok": ca["ok"] or 0},
                   stats=json.loads(db.setting("stats_json", "{}") or "{}"))

@app.get("/api/openings")
def opening_node():
    color = "b" if request.args.get("color") == "b" else "w"
    sp = request.args.get("speed", "")
    return jsonify(openings.node(color, request.args.get("path", ""), sp if sp in ("bullet", "blitz", "rapid") else ""))

def _cp(): return "b" if request.args.get("color", request.json.get("color") if request.is_json else "") == "b" else "w"

@app.get("/api/explorer")
def explorer_moves():
    if not explorer.token():
        return jsonify(available=False, reason="no_token")
    b = drill.board_at(request.args.get("path", ""))
    m = explorer.moves(b, chess.WHITE if _cp() == "w" else chess.BLACK)
    if m is None:
        return jsonify(available=False, reason=explorer.STATE["error"] or "Brak danych z Lichess.")
    return jsonify(available=True, **m)

@app.get("/api/drill/opp")
def drill_opp():
    return jsonify(drill.opponent_move(_cp(), " ".join(request.args.get("path", "").split())))

@app.get("/api/drill/rep")
def drill_rep():
    rep = drill.repertoire(_cp(), " ".join(request.args.get("path", "").split()))
    return jsonify(rep=rep is not None, source=rep and rep["source"])

@app.post("/api/openings/choice")
def opening_choice():
    j = request.json
    try:
        san = drill.set_choice(_cp(), " ".join(j.get("path", "").split()), j.get("uci"))
    except ValueError as e:
        return jsonify(error=str(e)), 400
    return jsonify(san=san)

@app.get("/api/openings/weak")
def opening_weak():
    return jsonify(gaps.weak_spots(_cp()))

@app.get("/api/openings/games")
def opening_games():
    sp = request.args.get("speed", "")
    return jsonify(openings.games_at(_cp(), " ".join(request.args.get("path", "").split()), sp if sp in ("bullet", "blitz", "rapid") else ""))

@app.post("/api/drill/answer")
def drill_answer():
    j = request.json; color = _cp(); path = " ".join(j.get("path", "").split())
    res = drill.judge(color, path, j.get("uci", ""))
    if res["result"] == "invalid" or not j.get("first"):
        return jsonify(res)
    # only the first try at a position counts; "also good" moves neither raise nor reset the card
    cid = f"{color}:{path}"
    c = db.one("SELECT * FROM opening_cards WHERE id=?", (cid,))
    if not c:
        db.exec_("INSERT INTO opening_cards(id,color,path,san,expected_san,created,due) VALUES(?,?,?,?,?,?,?)",
                 (cid, color, path, " ".join(openings.node(color, path)["sans"]), res["expected_san"], now(), db.today()))
        c = db.one("SELECT * FROM opening_cards WHERE id=?", (cid,))
    ok = res["result"] == "ok"
    if res["result"] == "alt":
        box, due = c["box"], c["due"] or db.today()
    else:
        box = min(c["box"] + 1, len(INTERVALS) - 1) if ok else 0
        due = add_days(INTERVALS[c["box"]]) if ok else db.today()
    db.exec_("UPDATE opening_cards SET box=?, due=?, seen=seen+1, correct=correct+?, expected_san=?, last_ts=? WHERE id=?",
             (box, due, int(ok), res["expected_san"], now(), cid))
    db.exec_("INSERT INTO attempts(kind,ref_id,ts,day,ok,detail) VALUES('opening',?,?,?,?,?)",
             (cid, now(), db.today(), int(ok), json.dumps({"played": res.get("san"), "result": res["result"]})))
    res.update(box=box, due=due)
    return jsonify(res)

@app.get("/api/drill/due")
def drill_due():
    """Next opening card due for review (any colour), skipping the one just played."""
    c = db.one("""SELECT id, color, path, san FROM opening_cards WHERE due<=? AND id!=?
                  ORDER BY box ASC, COALESCE(last_ts,'') ASC LIMIT 1""", (db.today(), request.args.get("skip", "")))
    n = db.one("SELECT COUNT(*) n FROM opening_cards WHERE due<=?", (db.today(),))["n"]
    return jsonify(card=c, due=n)

# ---------- repertoire deviations and gaps ----------
@app.get("/api/repertoire/deviations")
def rep_deviations():
    from . import repertoire
    return jsonify(repertoire.deviations(request.args.get("color"), int(request.args.get("limit", 30))))

@app.get("/api/repertoire/gaps")
def rep_gaps():
    from . import repertoire
    return jsonify(repertoire.gaps("b" if request.args.get("color") == "b" else "w"))

# ---------- opening tutorial ----------
@app.get("/api/lessons")
def lessons_list():
    from . import lessons
    return jsonify(lessons.overview())

@app.post("/api/lessons/<lid>/check")
def lessons_check(lid):
    from . import lessons
    j = request.json
    return jsonify(lessons.check(lid, int(j.get("ply", 0)), j.get("uci", "")))

@app.post("/api/lessons/<lid>/result")
def lessons_result(lid):
    from . import lessons
    return jsonify(lessons.result(lid, bool(request.json.get("ok")), INTERVALS, add_days, now))

# ---------- endgame trainer ----------
@app.get("/api/endgames")
def endgames_list():
    from . import endgames
    return jsonify(endgames.overview())

@app.post("/api/endgames/<eid>/result")
def endgames_result(eid):
    from . import endgames
    return jsonify(endgames.result(eid, bool(request.json.get("won")), INTERVALS, add_days, now))

# ---------- opponent preparation ----------
@app.post("/api/opponent/fetch")
def opponent_fetch():
    from . import opponent
    n, err = opponent.fetch(request.json.get("user", ""), force=bool(request.json.get("force")))
    if err: return jsonify(error=err), 400
    db.set_setting("last_opponent", request.json.get("user", "").strip())
    return jsonify(games=n)

@app.get("/api/opponent/summary")
def opponent_summary():
    from . import opponent
    return jsonify(opponent.summary(request.args.get("user", "")))

@app.get("/api/opponent/tree")
def opponent_tree():
    from . import opponent
    path = [s for s in request.args.get("path", "").split() if s]
    return jsonify(opponent.tree(request.args.get("user", ""), "b" if request.args.get("color") == "b" else "w", path))

@app.get("/api/opponent/last")
def opponent_last():
    return jsonify(user=db.setting("last_opponent", ""))

@app.get("/api/drill/stats")
def drill_stats():
    color = _cp()
    r = db.one("SELECT COUNT(*) n, COALESCE(SUM(due<=?),0) due, COALESCE(SUM(box>=3),0) solid FROM opening_cards WHERE color=?", (db.today(), color))
    return jsonify(r)

@app.post("/api/sync")
def do_sync():
    started = sync.run_sync(fetch=True)
    return jsonify(started=started, status=sync.STATUS)

@app.route("/api/settings", methods=["GET", "POST"])
def settings():
    if request.method == "POST":
        for k in ("daily_minutes", "username", "defender_elo"):
            if k in request.json: db.set_setting(k, request.json[k])
        if "lichess_token" in request.json:
            tok = (request.json["lichess_token"] or "").strip()
            err = explorer.check_token(tok) if tok else None
            if err: return jsonify(error=err), 400
            db.set_setting("lichess_token", tok)
    out = {k: db.setting(k) for k in ("daily_minutes", "username", "defender_elo")}
    out["lichess_token_set"] = bool(explorer.token())  # the token itself never goes back to the page
    return jsonify(out)

DEFAULT_PORT = 5317  # not 5173: that is Vite's default and clashed with another local project

def port_in_use(port):
    import socket
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        return s.connect_ex(("127.0.0.1", port)) == 0

def is_trainer(port):
    """Whether the program on the port is this app (answers /api/today with our JSON)."""
    import urllib.request
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/today", timeout=2) as r:
            return "goal" in json.loads(r.read())
    except Exception:
        return False

def main():
    port = int(os.environ.get("PORT", DEFAULT_PORT))
    if port_in_use(port):
        if is_trainer(port):
            print(f"Trener już działa (port {port}) – prawdopodobnie w innym oknie Terminala.")
            print("Zamknij tamto okno (albo: lsof -ti:%d | xargs kill) i uruchom start.command ponownie." % port)
        else:
            print(f"Port {port} zajmuje inny program. Zamknij go albo uruchom trenera na innym porcie, np.: PORT=5318 ./start.command")
        raise SystemExit(1)
    db.init()
    if os.environ.get("NO_SYNC") != "1":
        sync.run_sync(fetch=True)
    if os.environ.get("NO_BROWSER") != "1":
        threading.Timer(1.2, lambda: webbrowser.open(f"http://localhost:{port}")).start()
    app.run(host="127.0.0.1", port=port, debug=False, threaded=True)

if __name__ == "__main__":
    main()
