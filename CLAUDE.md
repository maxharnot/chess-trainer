# chess-trainer – notes for Claude Code

Personal chess improvement app for Max Harnot (chess.com: `maxharnot`). Local macOS app: Flask + SQLite + Stockfish, vanilla JS frontend. Read `docs/ROADMAP.md` for product thinking, findings from the game analysis and planned features.

## Hard rules
- **The engine decides, never an LLM.** Every evaluation, solution, explanation and engine opponent comes from Stockfish (+ python-chess geometry). Do not add LLM-based move judgement or LLM-generated chess explanations.
- **Commits**: author `Max Harnot <169302819+maxharnot@users.noreply.github.com>`. **No `Co-Authored-By`, no "Generated with Claude Code" or any AI attribution in commits or PR descriptions.**
- **Workflow**: never commit to `main`. One branch per change (`feature/…`, `fix/…`, `docs/…`), small logical commits with English messages (imperative, body explains *why*), then open a PR to `main`. Max reviews and merges on GitHub.
- **UI language is Polish**; code, comments, commit messages, README and PRs are English.
- `data/*.sqlite` holds Max's games and training history – never commit it, never delete or reset it. Schema changes must be additive migrations in `db.init()` (see the `ALTER TABLE` pattern).

## Run / test
- Run: `./start.command` (creates `.venv`, installs deps, downloads Stockfish to `engine/`, serves http://localhost:5173 and syncs chess.com in the background).
- Dev run without sync/browser: `NO_SYNC=1 NO_BROWSER=1 .venv/bin/python -m app.server`
- Test against a **copy** of the DB: `TRAINER_DB=/tmp/test.sqlite …` (copy `data/trainer.sqlite*` first, including `-wal`).
- Only one server may run on port 5173; the server exits if the port is taken. After backend changes the server must be restarted, after frontend-only changes a page reload is enough.
- Check UI changes in a real browser (Playwright is fine): solve a puzzle, play a conversion, open Postępy. Watch for JS console errors.

## Architecture
```
app/server.py    Flask routes: /api/today, /api/puzzle/{next,<id>,<id>/answer,<id>/history,check},
                 /api/conversion/{next,<id>/result}, /api/engine/{move,eval}, /api/stats, /api/tracker, /api/sync, /api/settings
app/sync.py      chess.com fetch → per-ply Stockfish evals (40k nodes) → mining:
                 puzzles (own blunders = drop ≥30 win%; unpunished opponent blunders), verified by multipv=2 at 800k nodes,
                 extend_line() builds multi-move combinations; conversions = won positions (≥85%) that were lost/drawn
app/explain.py   Polish explanations from engine lines + board geometry
app/tracker.py   mastery status (from SRS box), motif classification, calendar, blunder motifs in games before/after training
app/engine.py    two Stockfish processes: play_engine (interactive) and bg_engine (analysis, 1 thread)
app/db.py        schema + additive migrations, settings table
app/static/      index.html, app.js (chessground + chess.js, vendored), style.css
```
- Win% formula: lichess `50 + 50*(2/(1+exp(-0.00368208*cp))-1)`, cp clamped to ±1000.
- SRS: Leitner boxes, intervals 1/3/7/14/30/60 days. Clean solve → box+1; any mistake/hint → box 0, due today.
- Mastery: new (unseen) → learning → solid (box ≥3) → mastered (box ≥5).
- Conversion success: mate, or eval ≥ +8 for 3 consecutive user moves; failure: eval < +1.5, draw or flag.

## Known pitfalls
- chessground: after a rejected move always reset `turnColor` with `movable`, otherwise the next move becomes a premove and is ignored.
- python-chess `SimpleEngine` keeps the process alive – `atexit` closes engines; tests that import the app should `os._exit(0)`.
- Static files are served with no-cache; keep it that way so updates show without hard reload.

## About Max (context for product decisions)
- ~1400 blitz/rapid, ~1050 bullet on chess.com; puzzle rating peak ~2000 → tactics knowledge is fine, the problem is **applying it in games**: not checking opponent threats, hanging own pieces, and time trouble.
- Plays mostly bullet 2+1 and blitz 3+2. White: 1.e4 (Italian, Bishop's Opening, Alapin vs Sicilian). Black: Caro-Kann vs 1.e4, **Budapest Gambit** vs 1.d4 (weak spots: 3.d5 and 4.Bf4).
- Goals: get better and more consistent, possibly a Polish V/IV category later. Likes game analysis; wants training to be motivating and to clearly show progress.
- Prefers short, direct answers. Talks Polish.
