"""Build data/trainer.sqlite from the analysis already done in the cloud (games, evals, verified puzzles)."""
import json, os, sys, chess
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["TRAINER_DB"] = os.path.join(os.path.dirname(__file__), "..", "data", "trainer.sqlite")
from app import db, sync
from app.engine import wp

SRC = sys.argv[1]  # folder with in/games.pgn, evals.jsonl, puzzles_ex.json
if os.path.exists(os.environ["TRAINER_DB"]): os.remove(os.environ["TRAINER_DB"])
db.init()
raw = open(os.path.join(SRC, "in/games.pgn")).read().strip().split("\n\n\n")
n = sum(1 for r in raw if sync.insert_pgn(r, "maxharnot"))
print("games", n)
for l in open(os.path.join(SRC, "evals.jsonl")):
    e = json.loads(l); gid = sync.game_id(e["link"])
    row = db.one("SELECT * FROM games WHERE id=?", (gid,))
    if not row: continue
    evals = e["evals"]; me = chess.WHITE if row["color"] == "w" else chess.BLACK
    W = [wp(x[0]) for x in evals]
    bl = sum(1 for k in range(len(W) - 1) if (k % 2 == 0) == (me == chess.WHITE) and W[k] - W[k + 1] >= 30 and W[k] > 10)
    maxwp = max(W[:-1]) if len(W) > 1 else 50
    db.exec_("UPDATE games SET evals=?, analyzed=1, blunders=?, max_wp=?, lost_winning=? WHERE id=?",
             (json.dumps(evals), bl, maxwp, 1 if row["result"] != "win" and maxwp >= 80 else 0, gid))
# puzzles already verified + explained
P = json.load(open(os.path.join(SRC, "puzzles_ex.json")))
for p in P:
    gid = sync.game_id(p["link"]); row = db.one("SELECT moves FROM games WHERE id=?", (gid,))
    if not row: continue
    b = chess.Board(); ply = None
    for k, m in enumerate(json.loads(row["moves"])):
        if b.fen() == p["fen"]: ply = k; break
        b.push(chess.Move.from_uci(m))
    if ply is None: continue
    kind = "punish" if p["kind"].startswith("ukarz") else "blunder"
    ex = [s.replace("Rywal właśnie zagrał", "Rywal właśnie zagrał") for s in p["ex"]]
    db.exec_("""INSERT OR IGNORE INTO puzzles(id,game_id,ply,fen,best_uci,best_san,played_san,pv,kind,ex,created,box,due)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,0,?)""",
             (f"{gid}-{ply}", gid, ply, p["fen"], p["best"], p["best_san"], p["played_san"], p["pv"], kind,
              json.dumps(ex, ensure_ascii=False), db.today(), db.today()))
print("puzzles", db.one("SELECT COUNT(*) n FROM puzzles")["n"])
# conversion positions (no engine needed: from stored evals)
for row in db.rows("SELECT * FROM games WHERE analyzed=1 AND result!='win'"):
    me = chess.WHITE if row["color"] == "w" else chess.BLACK
    evals = json.loads(row["evals"]); W = [wp(e[0]) for e in evals]
    b = chess.Board(); best = None
    for k, m in enumerate(json.loads(row["moves"])):
        if b.turn == me and W[k] >= 85 and abs(evals[k][0]) < 9000: best = (k, b.fen(), evals[k][0])
        b.push(chess.Move.from_uci(m))
    if best:
        k, fen, cp = best
        how = "na czas" if "time" in (row["term"] or "") else ("remis" if row["result"] == "draw" else "błąd")
        db.exec_("INSERT OR IGNORE INTO conversions(id,game_id,ply,fen,eval_cp,how_lost,created,due) VALUES(?,?,?,?,?,?,?,?)",
                 (f"{row['id']}-c{k}", row["id"], k, fen, cp, how, db.today(), db.today()))
# games stay un-mined: the app keeps finding new puzzles from them in the background
db.exec_("UPDATE games SET mined=0 WHERE analyzed=1")  # the Mac mines more puzzles in the background
print("conversions", db.one("SELECT COUNT(*) n FROM conversions")["n"])
# spread first-day load: puzzles/conversions due over the next days instead of all today
import random, datetime
random.seed(1)
for tbl, per_day in (("puzzles", 15), ("conversions", 2)):
    ids = [r["id"] for r in db.rows(f"SELECT id FROM {tbl} ORDER BY RANDOM()")]
    for i, pid in enumerate(ids):
        d = (datetime.date.today() + datetime.timedelta(days=i // per_day)).isoformat()
        db.exec_(f"UPDATE {tbl} SET due=? WHERE id=?", (d, pid))
db.conn().execute("VACUUM")
print("ok")
