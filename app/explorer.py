"""Lichess opening explorer: what players around Max's level play in a position.

The explorer needs a personal Lichess API token (no scopes) since 2025; it is stored only in the local
settings table. Answers are cached in SQLite for 30 days, requests go out one at a time, and a 429
pauses all requests for a minute, as Lichess asks of API clients.
"""
import json, threading, time, datetime
import chess, requests
from . import db

URL = "https://explorer.lichess.ovh/lichess"
SPEEDS = "bullet,blitz"
RATINGS = "1200,1400"          # rating buckets 1200–1399 and 1400–1599
LABEL = "Lichess 1200–1600, bullet i blitz"
CACHE_DAYS = 30
UA = {"User-Agent": "chess-trainer (personal opening practice)"}
_lock = threading.Lock()
_pause_until = 0.0
STATE = {"error": None}        # last problem, shown in the UI

def _key(board):
    # position only (no move counters), plus the filters that shaped the answer
    return " ".join(board.fen().split()[:4]) + f"|{SPEEDS}|{RATINGS}"

def token():
    return (db.setting("lichess_token") or "").strip()

def _fetch(board, tok):
    global _pause_until
    if time.time() < _pause_until:
        return None, "Lichess prosi o przerwę (limit zapytań), spróbuję za minutę."
    try:
        r = requests.get(URL, params={"variant": "standard", "speeds": SPEEDS, "ratings": RATINGS, "fen": board.fen(),
                                      "moves": 12, "topGames": 0, "recentGames": 0},
                         headers={**UA, "Authorization": f"Bearer {tok}"}, timeout=15)
    except requests.RequestException as e:
        return None, f"Brak połączenia z Lichess ({type(e).__name__})."
    if r.status_code == 429:
        _pause_until = time.time() + 60
        return None, "Lichess prosi o przerwę (limit zapytań), spróbuję za minutę."
    if r.status_code in (401, 403):
        return None, "Lichess odrzucił token. Sprawdź go w Ustawieniach."
    if r.status_code != 200:
        return None, f"Lichess odpowiedział błędem {r.status_code}."
    return r.json(), None

def raw(board):
    """Explorer JSON for the position (cached), or None. Never raises."""
    tok = token()
    if not tok:
        return None
    key = _key(board)
    row = db.one("SELECT json, fetched FROM explorer_cache WHERE key=?", (key,))
    if row and row["fetched"] >= (datetime.date.today() - datetime.timedelta(days=CACHE_DAYS)).isoformat():
        return json.loads(row["json"])
    with _lock:  # one request at a time
        data, err = _fetch(board, tok)
    STATE["error"] = err
    if data is None:
        return json.loads(row["json"]) if row else None  # stale cache beats nothing
    db.exec_("INSERT OR REPLACE INTO explorer_cache(key, json, fetched) VALUES(?,?,?)", (key, json.dumps(data), db.today()))
    return data

def moves(board, me):
    """Moves played in the position with share (0–1) and score for `me` (chess.WHITE/BLACK) in %."""
    data = raw(board)
    if not data:
        return None
    out, total = [], sum(m["white"] + m["draws"] + m["black"] for m in data.get("moves", []))
    for m in data.get("moves", []):
        n = m["white"] + m["draws"] + m["black"]
        if not n:
            continue
        mine = m["white"] if me == chess.WHITE else m["black"]
        try:  # SAN, not UCI: Lichess writes castling as king-takes-rook (e1h1), the tree uses e1g1
            uci = board.parse_san(m["san"])
        except ValueError:
            continue
        out.append({"uci": uci.uci(), "san": m["san"], "games": n, "share": n / total,
                    "score": round(100 * (mine + 0.5 * m["draws"]) / n)})
    op = data.get("opening") or {}
    return {"total": total, "moves": out, "opening": op.get("name"), "eco": op.get("eco"), "label": LABEL}

def check_token(tok):
    """Try a token on the start position; returns an error message or None."""
    data, err = _fetch(chess.Board(), tok.strip())
    return err
