"""Opponent preparation: a chess.com player's openings, head-to-head results, and the line most likely to appear
against Max (the opponent's most played move meets Max's repertoire move, step by step).

Statistics only: which moves the opponent plays and how he scores with them. No engine judgement here; the
positions can be checked in the Debiuty tree or the Lichess analysis board.
"""
import io, json, time, datetime
import chess, chess.pgn, requests
from . import db, drill

UA = {"User-Agent": "chess-trainer (personal use; chess.com user maxharnot, opponent preparation)"}
PLIES = 20
MONTHS = 6

def _norm(u): return (u or "").strip().lower()

def fetch(user, months=MONTHS, force=False):
    """Download the player's public games of the last `months` months (once per day). Returns (count, error)."""
    user = _norm(user)
    if not user: return 0, "Podaj nick z chess.com."
    if not force and db.setting(f"opp_fetched:{user}") == db.today():
        return db.one("SELECT COUNT(*) n FROM opp_games WHERE opp=?", (user,))["n"], None
    try:
        r = requests.get(f"https://api.chess.com/pub/player/{user}/games/archives", headers=UA, timeout=30)
    except requests.RequestException as e:
        return 0, f"Brak połączenia z chess.com ({type(e).__name__})."
    if r.status_code == 404: return 0, f"Nie ma gracza „{user}” na chess.com."
    if r.status_code != 200: return 0, f"chess.com odpowiedział błędem {r.status_code}."
    n = datetime.date.today(); y, m = n.year, n.month - months + 1
    while m <= 0: m += 12; y -= 1
    start = y * 100 + m
    rows = []
    for url in r.json().get("archives", []):
        yy, mm = map(int, url.rstrip("/").split("/")[-2:])
        if yy * 100 + mm < start: continue
        try:
            games = requests.get(url, headers=UA, timeout=60).json().get("games", [])
        except (requests.RequestException, ValueError):
            continue
        for g in games:
            if g.get("rules") != "chess" or not g.get("pgn"): continue
            pg = chess.pgn.read_game(io.StringIO(g["pgn"]))
            if pg is None or pg.headers.get("SetUp") == "1": continue
            b = pg.board(); sans = []
            for mv in pg.mainline_moves():
                if len(sans) >= PLIES: break
                sans.append(b.san(mv)); b.push(mv)
            rows.append((f'{user}:{g.get("url") or pg.headers.get("Link")}', user, g.get("url"), g.get("end_time", 0), g.get("time_control"),
                         _norm(g["white"]["username"]), _norm(g["black"]["username"]), pg.headers.get("Result"), json.dumps(sans)))
        time.sleep(0.3)
    c = db.conn()
    c.execute("DELETE FROM opp_games WHERE opp=?", (user,))
    c.executemany("INSERT OR REPLACE INTO opp_games(id,opp,link,end_time,tc,white,black,result,sans) VALUES(?,?,?,?,?,?,?,?,?)", rows)
    c.commit()
    db.set_setting(f"opp_fetched:{user}", db.today())
    return len(rows), None

def _games(user, color):
    """Opponent's games where he had `color` ('w'/'b'), with his score (1/0.5/0)."""
    col = "white" if color == "w" else "black"
    out = []
    for g in db.rows(f"SELECT * FROM opp_games WHERE opp=? AND {col}=?", (user, user)):
        res = g["result"]
        sc = 0.5 if res == "1/2-1/2" else (1.0 if (res == "1-0") == (color == "w") else 0.0)
        out.append({**g, "sans": json.loads(g["sans"]), "score": sc})
    return out

def tree(user, color, path):
    """Moves played after `path` (SAN list) in the opponent's games with `color`."""
    user = _norm(user); gs = [g for g in _games(user, color) if g["sans"][:len(path)] == path]
    kids = {}
    for g in gs:
        if len(g["sans"]) <= len(path): continue
        k = kids.setdefault(g["sans"][len(path)], {"san": g["sans"][len(path)], "games": 0, "pts": 0.0})
        k["games"] += 1; k["pts"] += g["score"]
    total = sum(k["games"] for k in kids.values())
    for k in kids.values():
        k["share"] = round(100 * k["games"] / total) if total else 0
        k["score"] = round(100 * k["pts"] / k["games"])
    b = chess.Board()
    for s in path: b.push_san(s)
    his_turn = (b.turn == chess.WHITE) == (color == "w")
    return {"games": len(gs), "fen": b.fen(), "his_turn": his_turn,
            "children": sorted(kids.values(), key=lambda k: -k["games"])}

def likely_line(user, color, max_plies=16):
    """Opponent with `color` plays his most common move; Max answers with his repertoire move (Debiuty tree)."""
    me_color = "b" if color == "w" else "w"
    b = chess.Board(); sans, path, plain = [], [], []
    while len(sans) < max_plies:
        his = (b.turn == chess.WHITE) == (color == "w")
        if his:
            t = tree(user, color, plain)
            if not t["children"] or t["children"][0]["games"] < 2: break
            san = t["children"][0]["san"]; note = f'{t["children"][0]["share"]}% z {sum(k["games"] for k in t["children"])}'
        else:
            rep = drill.repertoire(me_color, " ".join(path), engine=False)  # statistics only: no Stockfish "new theory" here
            if not rep: break
            san = rep["expected_san"]; note = "twój repertuar"
        mv = b.parse_san(san)
        sans.append({"san": san, "who": "on" if his else "ty", "note": note}); plain.append(san); path.append(mv.uci()); b.push(mv)
    return {"moves": sans, "path": " ".join(path), "fen": b.fen()}

def summary(user):
    user = _norm(user); me = _norm(db.setting("username", "maxharnot"))
    all_g = db.rows("SELECT * FROM opp_games WHERE opp=? ORDER BY end_time DESC", (user,))
    h2h = []
    for g in all_g:
        if me not in (g["white"], g["black"]): continue
        my_w = g["white"] == me; res = g["result"]
        r = "draw" if res == "1/2-1/2" else ("win" if (res == "1-0") == my_w else "loss")
        h2h.append({"link": g["link"], "end_time": g["end_time"], "tc": g["tc"], "my_color": "w" if my_w else "b", "result": r,
                    "opening": " ".join(json.loads(g["sans"])[:6])})
    by = {}
    for c in ("w", "b"):
        gs = _games(user, c)
        by[c] = {"games": len(gs), "score": round(100 * sum(g["score"] for g in gs) / len(gs)) if gs else None,
                 "likely": likely_line(user, c)}
    return {"user": user, "games": len(all_g), "fetched": db.setting(f"opp_fetched:{user}"), "h2h": h2h,
            "h2h_score": {k: sum(1 for x in h2h if x["result"] == k) for k in ("win", "draw", "loss")}, "by_color": by}
