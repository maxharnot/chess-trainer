"""Endgame trainer: classic theoretical endgames by level, plus endgame positions from Max's own games.

Max plays the position against full-strength Stockfish; the engine's evaluation decides the outcome
(rules in app.js, onConvMove). Every position below was checked with Stockfish at 3M nodes: 'win'/'mate'
positions are winning for the side to move, 'draw' positions are held only with correct play
(the 'only' field names the move(s) Stockfish found to hold or win where the choice matters).
Goals: 'mate' = deliver mate; 'win' = mate, or win material (+5) with eval >= +8; 'draw' = hold 15 moves.
"""
import chess
from . import db

LEVELS = {1: "Podstawy", 2: "Końcówki pionkowe", 3: "Klasyka: wieże i hetman", 4: "Trudniejsze", 5: "Mistrzowskie"}
POSITIONS = [
    {"id": "kq-k", "level": 1, "goal": "mate", "name": "Mat hetmanem",
     "fen": "8/8/8/4k3/8/8/8/4K2Q w - - 0 1",
     "hint": "Hetman zawęża pole króla (ruch skoczka od króla), własny król podchodzi. Uważaj na pata."},
    {"id": "kr-k", "level": 1, "goal": "mate", "name": "Mat wieżą",
     "fen": "8/8/8/4k3/8/8/8/R3K3 w - - 0 1",
     "hint": "Wieża odcina króla linią, twój król idzie naprzeciw (opozycja), wtedy szach z boku spycha go dalej."},
    {"id": "square", "level": 1, "goal": "draw", "name": "Reguła kwadratu",
     "fen": "7k/8/8/p7/8/8/5K2/8 w - - 0 1",
     "hint": "Narysuj kwadrat od pionka do pola przemiany. Jeśli twój król do niego wejdzie, złapie pionka."},
    {"id": "kp-6th", "level": 2, "goal": "win", "name": "Król przed pionkiem na 6. linii",
     "fen": "4k3/8/4K3/4P3/8/8/8/8 w - - 0 1", "only": "Kd6, Kf6",
     "hint": "Król na 6. linii przed pionkiem wygrywa zawsze. Nie pchaj pionka za wcześnie."},
    {"id": "kp-opposition", "level": 2, "goal": "win", "name": "Opozycja: król przodem",
     "fen": "8/8/4k3/8/8/4K3/4P3/8 w - - 0 1", "only": "Kf4, Ke4",
     "hint": "Najpierw król przed pionka, potem walcz o opozycję. Pionek idzie dopiero na końcu."},
    {"id": "kp-defend", "level": 2, "goal": "draw", "name": "Obrona: opozycja czarnymi",
     "fen": "8/8/4k3/8/8/4K3/4P3/8 b - - 0 1", "only": "Ke5",
     "hint": "Zajmij opozycję: stań naprzeciw króla białych z jednym polem przerwy. Tylko jeden ruch remisuje."},
    {"id": "lucena", "level": 3, "goal": "win", "name": "Pozycja Lucena",
     "fen": "3K4/3P2k1/8/8/8/8/2r5/4R3 w - - 0 1",
     "hint": "Odetnij króla czarnych, wyprowadź swojego króla spod pionka i zbuduj „most” wieżą na 4. linii przeciw szachom."},
    {"id": "philidor", "level": 3, "goal": "draw", "name": "Pozycja Philidora",
     "fen": "3k4/7R/1r6/3PK3/8/8/8/8 b - - 0 1",
     "hint": "Wieża na 6. linii nie wpuszcza króla. Gdy pionek pójdzie na 6., przejdź wieżą do tyłu i szachuj z daleka."},
    {"id": "q-vs-pawn", "level": 3, "goal": "win", "name": "Hetman przeciw pionkowi na 7. linii",
     "fen": "7Q/8/8/8/8/1K6/3p4/4k3 w - - 0 1",
     "hint": "Szachami zmuś króla, żeby stanął przed pionkiem. Każdy taki moment daje tempo, żeby podejść królem."},
    {"id": "two-bishops", "level": 4, "goal": "mate", "name": "Mat dwoma gońcami",
     "fen": "8/8/8/4k3/8/8/8/2B1KB2 w - - 0 1",
     "hint": "Gońce obok siebie tworzą ścianę. Spychaj króla do rogu, król pomaga. Uważaj na pata."},
    {"id": "reti", "level": 4, "goal": "draw", "name": "Studium Rétiego",
     "fen": "7K/8/k1P5/7p/8/8/8/8 w - - 0 1", "only": "Kg7",
     "hint": "Król może gonić dwa cele naraz: idź po przekątnej, w stronę pionka czarnych i w stronę własnego."},
    {"id": "bn-mate", "level": 5, "goal": "mate", "name": "Mat gońcem i skoczkiem",
     "fen": "8/8/8/4k3/8/8/8/1N2KB2 w - - 0 1",
     "hint": "Mat da się dać tylko w rogu koloru gońca. Masz 50 ruchów. Najpierw zepchnij króla na skraj."},
]
GOAL_PL = {"mate": "Daj mata", "win": "Wygraj", "draw": "Zremisuj"}
MAX_PIECES = 4  # own-game endgames: at most this many pieces (no kings, no pawns) on the board

def init():
    db.conn().execute("""CREATE TABLE IF NOT EXISTS endgame_progress(
        id TEXT PRIMARY KEY, box INTEGER DEFAULT 0, due TEXT, seen INTEGER DEFAULT 0, correct INTEGER DEFAULT 0, last_ts TEXT)""")
    db.conn().commit()

def _status(p):
    if not p or not p["seen"]: return "new"
    return "mastered" if p["box"] >= 5 else "solid" if p["box"] >= 3 else "learning"

def overview():
    init()
    prog = {r["id"]: r for r in db.rows("SELECT * FROM endgame_progress")}
    today = db.today(); out = []
    for pos in POSITIONS:
        p = prog.get(pos["id"])
        out.append({**pos, "goal_pl": GOAL_PL[pos["goal"]], "status": _status(p), "correct": p["correct"] if p else 0,
                    "seen": p["seen"] if p else 0, "due": bool(p and p["due"] and p["due"] <= today)})
    own = []
    for c in db.rows("""SELECT c.id, c.fen, c.eval_cp, c.how_lost, c.attempts, c.wins, c.box, g.end_time, g.opp_name, g.tc
                        FROM conversions c LEFT JOIN games g ON g.id=c.game_id ORDER BY g.end_time DESC"""):
        b = chess.Board(c["fen"])
        pieces = sum(1 for pc in b.piece_map().values() if pc.piece_type not in (chess.KING, chess.PAWN))
        if pieces <= MAX_PIECES and not b.pieces(chess.QUEEN, chess.WHITE) and not b.pieces(chess.QUEEN, chess.BLACK):
            own.append(c)
    return {"levels": LEVELS, "positions": out, "own": own[:40]}

def result(eid, ok, intervals, add_days, now):
    init()
    if not any(p["id"] == eid for p in POSITIONS): return {"error": "not found"}
    p = db.one("SELECT * FROM endgame_progress WHERE id=?", (eid,))
    if not p:
        db.exec_("INSERT INTO endgame_progress(id, due) VALUES(?,?)", (eid, db.today()))
        p = db.one("SELECT * FROM endgame_progress WHERE id=?", (eid,))
    box = min(p["box"] + 1, len(intervals) - 1) if ok else 0
    due = add_days(intervals[p["box"]]) if ok else db.today()
    db.exec_("UPDATE endgame_progress SET box=?, due=?, seen=seen+1, correct=correct+?, last_ts=? WHERE id=?", (box, due, int(ok), now(), eid))
    db.exec_("INSERT INTO attempts(kind,ref_id,ts,day,ok) VALUES('endgame',?,?,?,?)", (eid, now(), db.today(), int(ok)))
    return {"box": box, "due": due}
