"""Thin wrappers around Stockfish (two separate processes: interactive play and background analysis)."""
import chess, chess.engine, math, os, shutil, threading

HERE = os.path.dirname(__file__)

def find_stockfish():
    cand = [os.environ.get("STOCKFISH_PATH"), os.path.join(HERE, "..", "engine", "stockfish"),
            shutil.which("stockfish"), "/usr/local/bin/stockfish", "/opt/homebrew/bin/stockfish"]
    for c in cand:
        if c and os.path.isfile(c) and os.access(c, os.X_OK):
            return os.path.abspath(c)
    raise FileNotFoundError("Nie znaleziono Stockfisha. Uruchom start.command albo ustaw STOCKFISH_PATH.")

def wp(cp):
    """Win probability (0-100) from centipawns, lichess formula."""
    cp = max(-1000, min(1000, cp))
    return 50 + 50 * (2 / (1 + math.exp(-0.00368208 * cp)) - 1)

def score_cp(score):
    if score.is_mate():
        m = score.mate()
        return (10000 - abs(m) * 10) * (1 if m > 0 else -1), m
    return score.score(), None

class Engine:
    def __init__(self, threads=1, hash_mb=64):
        self.lock = threading.Lock()
        self.threads, self.hash_mb = threads, hash_mb
        self.eng = None

    def _get(self):
        if self.eng is None:
            self.eng = chess.engine.SimpleEngine.popen_uci(find_stockfish())
            # Full strength is the baseline; python-chess re-sends it before every command,
            # so a weakened play() below never leaks into later analysis.
            self.eng.configure({"Threads": self.threads, "Hash": self.hash_mb, "UCI_LimitStrength": False})
        return self.eng

    def analyse(self, board, limit, multipv=None):
        with self.lock:
            try:
                return self._get().analyse(board, limit, multipv=multipv) if multipv else self._get().analyse(board, limit)
            except chess.engine.EngineTerminatedError:
                self.eng = None
                return self._get().analyse(board, limit, multipv=multipv) if multipv else self._get().analyse(board, limit)

    def play(self, board, limit, elo=None):
        with self.lock:
            # Limited strength applies to this move only (per-command options).
            opts = {"UCI_LimitStrength": True, "UCI_Elo": max(1320, min(3190, int(elo)))} if elo else {}
            return self._get().play(board, limit, info=chess.engine.INFO_SCORE, options=opts)

    def close(self):
        if self.eng:
            try: self.eng.quit()
            except Exception: pass
            self.eng = None

play_engine = Engine(threads=1, hash_mb=64)
_bg = None

def bg_engine():
    global _bg
    if _bg is None:
        from . import db
        _bg = Engine(threads=int(db.setting("engine_threads", "2") or 2), hash_mb=128)
    return _bg

import atexit
@atexit.register
def _shutdown():
    play_engine.close()
    if _bg: _bg.close()
