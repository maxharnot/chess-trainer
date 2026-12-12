"""Check every opening-tutorial line in app/lessons.json with Stockfish (and optionally Lichess).

- Every move of the learner's side must be within TOL centipawns of Stockfish's best move.
- In trap lines the opponent must make a real mistake (some opponent move loses >= TRAP_DROP cp).
- 'gambit': plies where the learner deliberately gives up more than TOL (the gambit move); reported, not failed.
- 'avoid': [{"ply": n, "san": "...", "min": cp}] moves the notes warn against: they must lose >= min (default TRAP_DROP).
- Writes the eval after each ply ('ev', cp from White's view) back into the file for the UI.
- With --lichess (needs the Lichess token saved in the app settings, so run it on the Mac), prints how often
  each move is played at 1600–2000 on Lichess and flags learner moves that are rare there (not "human" moves).

Usage: .venv/bin/python tools/verify_lessons.py [--lichess] [--nodes 1500000]
Exit code 1 if any line fails.
"""
import json, os, sys, argparse
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import chess, chess.engine
from app.engine import find_stockfish, score_cp

PATH = os.path.join(os.path.dirname(__file__), "..", "app", "lessons.json")
TOL = 40          # cp a learner move may lose against Stockfish's best
TRAP_DROP = 150   # cp the opponent's mistake must cost in a trap line
RARE = 0.05       # learner move played in < 5% of Lichess games at 1600–2000 = flagged

def cp_white(info, board):
    return score_cp(info["score"].white())[0]

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--lichess", action="store_true"); ap.add_argument("--nodes", type=int, default=1500000)
    ap.add_argument("--only", default="", help="comma-separated line ids")
    a = ap.parse_args()
    data = json.load(open(PATH, encoding="utf-8"))
    eng = chess.engine.SimpleEngine.popen_uci(find_stockfish())
    eng.configure({"Threads": max(1, (os.cpu_count() or 2) - 1), "Hash": 256})
    li = None
    if a.lichess:
        from app import db, explorer
        db.init(); explorer.RATINGS = "1600,1800,2000"; li = explorer
    lim = chess.engine.Limit(nodes=a.nodes)
    failed = 0
    for o in data["openings"]:
        learner = chess.WHITE if o["color"] == "w" else chess.BLACK
        for line in o["lines"]:
            if a.only and line["id"] not in a.only.split(","): continue
            avoid = {x["ply"]: x for x in line.get("avoid", [])}
            b = chess.Board(); ev = []; problems = []; worst_opp = 0
            prev = cp_white(eng.analyse(b, lim), b)
            for i, san in enumerate(line["moves"].split()):
                mover = b.turn
                best = eng.analyse(b, lim)
                best_cp = cp_white(best, b); best_san = b.san(best["pv"][0])
                share = None
                if li:
                    m = li.moves(b, mover)
                    if m: share = next((x["share"] for x in m["moves"] if x["san"] == san), 0.0)
                if i + 1 in avoid:
                    x = avoid[i + 1]; bad = b.copy(); bad.push_san(x["san"])
                    bad_cp = 10000 * (1 if mover == chess.WHITE else -1) if bad.is_checkmate() else cp_white(eng.analyse(bad, lim), bad)
                    bad_loss = (1 if mover == chess.WHITE else -1) * (best_cp - bad_cp)
                    print(f"     ostrzeżenie przed {x['san']} (ruch {i + 1}): traci {bad_loss} cp")
                    if bad_loss < x.get("min", TRAP_DROP):
                        problems.append(f"{i + 1}. {x['san']} miał być błędem, a traci tylko {bad_loss} cp")
                mv = b.parse_san(san); b.push(mv)
                if b.is_checkmate(): after = 10000 if mover == chess.WHITE else -10000
                elif b.is_game_over(): after = 0
                else: after = cp_white(eng.analyse(b, lim), b)
                ev.append(after)
                sign = 1 if mover == chess.WHITE else -1
                loss = sign * (best_cp - after)
                tag = f"{i + 1}. {san}"
                if mover == learner:
                    if loss > TOL and not b.is_checkmate():
                        msg = f"{tag}: traci {loss} cp (Stockfish: {best_san})"
                        if i + 1 in line.get("gambit", []): print(f"     gambit {msg}")
                        else: problems.append(msg)
                    if share is not None and share < RARE:
                        problems.append(f"{tag}: rzadki na Lichess 1600–2000 ({100 * share:.1f}%)")
                else:
                    worst_opp = max(worst_opp, loss)
                if share is not None:
                    print(f"    {tag:12} Lichess {100 * share:5.1f}%  eval {after:+}")
            if line.get("trap") and worst_opp < TRAP_DROP:
                problems.append(f"pułapka bez błędu rywala (największa strata {worst_opp} cp)")
            line["ev"] = ev
            status = "OK " if not problems else "BŁĄD"
            print(f"{status} {o['id']}/{line['id']}: końcowa ocena {ev[-1] / 100:+.2f}")
            for p in problems: print("     - " + p)
            failed += bool(problems)
    eng.quit()
    json.dump(data, open(PATH, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print(f"\n{failed} linii z problemami.")
    sys.exit(1 if failed else 0)

if __name__ == "__main__":
    main()
