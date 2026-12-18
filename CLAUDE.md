# chess-trainer – notes for Claude Code

Personal chess improvement app for Max Harnot (chess.com: `maxharnot`). Local macOS app: Flask + SQLite + Stockfish, vanilla JS frontend. Read `docs/ROADMAP.md` for product thinking, findings from the game analysis and planned features. Personal preferences and player context live in `CLAUDE.local.md` (not committed).

## Hard rules
- **The engine decides, never an LLM.** Every evaluation, solution, explanation and engine opponent comes from Stockfish (+ python-chess geometry). Do not add LLM-based move judgement or LLM-generated chess explanations.
  One agreed exception: the opening tutorial (`app/lessons.json`) has short hand-written idea notes. Every move in it, and every move a note warns against, must pass `tools/verify_lessons.py` (Stockfish); run it after any change to the file.
  Endgame trainer: the positions in `app/endgames.py` were checked with Stockfish (3M nodes) and the outcome of each attempt is judged by Stockfish's eval; the short hints are general textbook principles (no concrete moves except the engine-found `only` moves). Re-check any new position with Stockfish before adding it.
- **Workflow**: never commit to `main`. One branch per change (`feature/…`, `fix/…`, `docs/…`), small logical commits with English messages (imperative, body explains *why*), then open a PR to `main`. Max reviews and merges on GitHub.
- **UI language is Polish**; code, comments, commit messages, README and PRs are English.
- `data/*.sqlite` holds Max's games and training history – never commit it, never delete or reset it. Schema changes must be additive migrations in `db.init()` (see the `ALTER TABLE` pattern).

## Run / test
- Run: `./start.command` (creates `.venv`, installs deps, downloads Stockfish to `engine/`, serves http://localhost:5317 (override with `PORT=`) and syncs chess.com in the background).
- Dev run without sync/browser: `NO_SYNC=1 NO_BROWSER=1 .venv/bin/python -m app.server`
- Test against a **copy** of the DB: `TRAINER_DB=/tmp/test.sqlite …` (copy `data/trainer.sqlite*` first, including `-wal`).
- Only one server may run on port 5317; the server exits if the port is taken. After backend changes the server must be restarted, after frontend-only changes a page reload is enough.
- Check UI changes in a real browser (Playwright is fine): solve a puzzle, play a conversion, open Postępy. Watch for JS console errors.

## Architecture
```
app/server.py    Flask routes: /api/today, /api/puzzle/{next,<id>,<id>/answer,<id>/history,check},
                 /api/threat/{next,<id>,<id>/answer,<id>/history,check},
                 /api/conversion/{next,<id>/result}, /api/plan/{next,<id>/check,<id>/answer}, /api/lessons{,/<id>/check,/<id>/result}, /api/endgames{,/<id>/result}, /api/repertoire/{deviations,gaps}, /api/clock, /api/opponent/{fetch,summary,tree,last}, /api/engine/{move,eval}, /api/openings{,/weak,/games,/choice}, /api/explorer, /api/drill/{opp,rep,answer,stats,due}, /api/stats, /api/tracker, /api/sync, /api/settings
app/sync.py      chess.com fetch → per-ply Stockfish evals (40k nodes) → mining:
                 puzzles (own blunders = drop ≥30 win%; unpunished opponent blunders), verified by multipv=2 at 800k nodes,
                 extend_line() builds multi-move combinations; conversions = won positions (≥85%) that were lost/drawn
app/threats.py   "Co grozi rywal?": null-move search finds the opponent's threat in positions where Max blundered and the
                 engine's punishing reply was that threat; stores accepted threats/defences (±8 win%), live checks for others
app/openings.py  opening tree: games aggregated by move path (first 24 plies) per colour and speed into `opening_nodes`,
                 with results and median stored eval; rebuilt at the end of sync analysis and lazily when the game set changed
app/explorer.py  Lichess explorer (1200/1400 buckets, bullet+blitz); needs `lichess_token` setting (401 without it since 2025),
                 30-day cache in `explorer_cache`, one request at a time, 60 s pause after 429; moves parsed via SAN
app/drill.py     opening drill: opponent moves weighted by own-games share + Lichess share (due branches ×3),
                 repertoire = most played move (+ moves ≥25%) unless its stored eval drop ≤ -50 cp → Stockfish's move;
                 other moves checked live (≤30 cp loss = "also good", no SRS change); cards in `opening_cards` (Leitner);
                 `repertoire_choice` (★ / "Zostaję przy") overrides both; beyond own games Stockfish's move (1.5M nodes,
                 cached in `engine_best`) is the "new theory" for up to 3 of Max's moves
app/gaps.py      weak spots: repairs (≥3 games, drop ≤ -50 cp), coverage (Lichess ≥10% replies Max met ≤1×, fetched in
                 a background thread), results (eval ≥0 but score ≤40%, one entry per line)
app/explain.py   Polish explanations from engine lines + board geometry
app/tracker.py   mastery status (from SRS box), motif classification, calendar, blunder motifs in games before/after training
app/plans.py     middlegame plans ("Plany"): quiet positions (moves 11–35, |eval| ≤ 2.5) where Max's move lost 0.3–1.5 and
                 Stockfish's best move is quiet; multipv=3 at 300k nodes, mined last in the sync (`games.plans_mined`,
                 ~0.6 s/game); any move within 30 cp of the best is good; engine PV shown as the plan; Leitner SRS in `plans`
app/endgames.py  endgame trainer ("Końcówki"): 12 classic positions in 5 levels (goal mate/win/draw, rules in app.js egVerdict:
                 win = material +5 and eval ≥ +8, draw = hold 15 moves above −3), per-position Leitner SRS in `endgame_progress`,
                 plus low-material conversions from Max's games
app/lessons.py   opening tutorial ("Samouczek"): lines + notes from app/lessons.json (learn mode with arrows, practice from
                 memory, live Stockfish check of other moves, per-line Leitner SRS in `lesson_progress`);
                 tools/verify_lessons.py checks every line with Stockfish (+ --lichess: popularity at 1600–2000)
app/repertoire.py deviations (first own move off a tutorial line or the repertoire in recent games, cost = stored eval drop)
                 and gaps (Max-to-move positions with most points lost vs 50%, ≥4 games; usual move vs Stockfish at 600k
                 nodes, cached in `gaps_cache` until the tree changes)
app/clock.py     clock insights: per own move time spent, clock left and criticality (multipv=2 gap at 20k nodes,
                 mined last in the background sync, `games.clock_info`); blunder rate by clock, fast moves in critical
                 positions, long thinks in simple ones, lost-on-time-from-winning, piece trades while winning
app/opponent.py  opponent preparation ("Rywal"): a chess.com player's public games (6 months, first 20 plies as SAN in
                 `opp_games`, refetched once a day), head-to-head vs Max, his opening tree per colour, and the likely line
                 (his most played move vs Max's repertoire move). Statistics only, no engine.
app/engine.py    two Stockfish processes: play_engine (interactive) and bg_engine (analysis, 1 thread)
app/db.py        schema + additive migrations, settings table
app/static/      index.html, app.js (chessground + chess.js, vendored), style.css
```
- Win% formula: lichess `50 + 50*(2/(1+exp(-0.00368208*cp))-1)`, cp clamped to ±1000.
- SRS: Leitner boxes, intervals 1/3/7/14/30/60 days. Clean solve → box+1; any mistake/hint → box 0, due today.
- Mastery: new (unseen) → learning → solid (box ≥3) → mastered (box ≥5).
- Daily goal: puzzles max(5, min/2), threats max(3, min/4) (only from the `threats_since` day on, so older streaks stay valid), openings 5 (3 below 20 min) first tries in the drill or tutorial lines (from `openings_since`), 1 conversion if ≥15 min.
- Threat tasks: step 1 = move the opponent's piece to show the threat, step 2 = own answer. Clean = no wrong try and no "Pokaż". Mined after puzzles in the background sync (`games.threats_mined`), ~1 s per game.
- Conversion success: mate, or eval ≥ +8 for 3 consecutive user moves; failure: eval < +1.5, draw or flag.

## Known pitfalls
- chessground: after a rejected move always reset `turnColor` with `movable`, otherwise the next move becomes a premove and is ignored.
- Null-move positions: build a fresh `chess.Board(fen)` (see `threats.null_board`) instead of pushing `Move.null()` before an engine call; python-chess cannot send null moves in the move history. Only valid when the side to move is not in check.
- python-chess `SimpleEngine` keeps the process alive – `atexit` closes engines; tests that import the app should `os._exit(0)`.
- Static files are served with no-cache; keep it that way so updates show without hard reload.
