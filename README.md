# chess-trainer

A personal chess improvement app for macOS that trains you on **your own games** from chess.com. Every evaluation, solution and explanation comes from **Stockfish** – no LLM judges any position.

The idea: instead of generic puzzles, find the exact mistakes you keep making (hanging pieces, unpunished opponent blunders, throwing away won positions) and drill them until they stick.

## Features
- **Automatic sync** – on every start the app downloads new games from the chess.com public API and analyses them with Stockfish in the background.
- **Puzzles from your own mistakes** – positions where you blundered or missed an opponent's blunder, verified with a deeper multi-PV search so each one has a single clearly best move. Spaced repetition (1 → 3 → 7 → 14 → 30 → 60 days); missed puzzles come back the same day.
- **Engine-based explanations** – what the opponent threatened, what the best move does (capture, fork, mate, saving a hanging piece), and what your game move allowed. Built purely from engine lines and board geometry.
- **"What does your opponent threaten?"** – positions from your games where the opponent had a threat and you ignored it (found with a Stockfish null-move search). First show the threat by moving the opponent's piece, then play a move that deals with it. Any threat or answer that Stockfish rates (almost) as good as the best one is accepted; a wrong answer shows the opponent's punishing reply.
- **Convert the win** – positions where you were clearly winning but lost or drew. Play them out against Stockfish (adjustable strength, optional clock). Success = mate or holding +8 for three moves; failure = advantage drops below +1.5, draw or flag.
- **Opening tree** – your repertoire built from your own games, per colour and speed (first 12 moves): games, score and Stockfish eval for every move, the engine's preferred move, your inaccuracies, opponent mistakes, and lines where the position is fine but you still lose points.
- **Opening drill** – the app plays the opponent with the moves you actually meet (your opponents' choices blended with Lichess games at 1200–1600, bullet and blitz) and you answer with your repertoire from memory. Repertoire moves that Stockfish rates as a mistake are replaced by the engine's repair. Where your games run out, the line goes on with Stockfish's moves ("new theory") for up to three of your moves. Positions you miss come back with spaced repetition. Any move can be marked as your own choice (★), which beats both your statistics and Stockfish's repair, e.g. to keep a gambit. Lichess statistics need a personal Lichess API token (no scopes), set in Settings and stored only locally.
- **Opening weak spots** – your frequent moves Stockfish rates half a pawn worse (train the repair or keep your move), popular opponent moves on Lichess you have (almost) never met (prepare an answer), and lines where the position is fine but you score 40% or less (with the games, linked to chess.com).
- **Daily plan & streaks** – a daily goal (puzzles + threats + one conversion), streak counter and weekly overview.
- **Progress dashboard** – blunders per game, share of losses from winning positions and rating, week by week.

## Running it (macOS)
1. Double-click `start.command` (first time: right-click → Open).
2. The first run creates a virtual environment, installs dependencies and downloads Stockfish 17.1 for your CPU (Apple Silicon / Intel AVX2 / Intel SSE4.1).
3. The app opens at http://localhost:5317 (another port: `PORT=5318 ./start.command`). Closing the Terminal window stops it.

Your data lives locally in `data/trainer.sqlite` and is not part of the repository. With an empty database the app imports the last 12 months of games; analysing ~2000 games takes a few hours in the background, and puzzles appear gradually.

## Stack
Python (Flask, python-chess), SQLite, Stockfish 17.1, vanilla JS frontend (chessground + chess.js), chess.com public API.

## Project layout
```
app/server.py    Flask API + static frontend
app/sync.py      chess.com download, Stockfish analysis, puzzle & conversion mining
app/threats.py   "What does your opponent threaten?" mining, explanations and live move checks
app/openings.py  opening tree from your games (rebuilt after each sync)
app/explorer.py  Lichess opening explorer client with local cache
app/drill.py     opening drill: opponent move choice, repertoire, answer judging
app/gaps.py      opening weak spots (repairs, missing theory, poor results)
app/explain.py   engine-based explanations (no LLM)
app/engine.py    Stockfish process wrappers
app/db.py        SQLite schema and helpers
app/static/      UI (index.html, app.js, style.css, vendored chessground/chess.js)
tools/           helper scripts
```

## Roadmap
- Advanced opening trainer: deviation detection after each game, gap finder.
- Clock-management insights.

## License
GPL-3.0 (required by chessground and Stockfish). chess.js is BSD-2-Clause.
