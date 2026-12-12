# Roadmap and product notes

## Why this app exists – findings from analysing 2080 games (Dec 2025 – Dec 2026)
Stockfish 17.1, ~40k nodes per position, ~62k own moves.

- **Thrown-away wins are the #1 rating leak.** Bullet: 354 of 783 losses (45%) came from positions with ≥80% win chance; 264 of those were lost on time. Blitz: 64 such losses (~30%).
- **The clock triples the error rate.** Blunder rate per move: 1.2% with >60 s on the clock, 3.7% with <10 s.
- **Decisive mistakes are own pieces, not opponent tricks.** In losses the deciding error was: moving a piece onto an attacked square or leaving one undefended (~1/3), allowing mate (~16%), forks (~10%). Most often a knight is lost.
- **Phase**: almost no errors in the opening (0.4% of moves); most between moves 21–40 (2/3 of decisive errors in the middlegame).
- **~1/3 of opponent blunders go unpunished** (punished 66% bullet, 69% blitz).
- **Openings are not the problem** – after 10 moves all repertoire lines are equal or better (Budapest 49%, French 58% in blitz). Poor results come from the middlegame plans that follow.
- Session effects: bullet after 22:00 scores 44% vs ~54% during the day; first 3 games of a session score best.
- Puzzle rating peak 2019 vs blitz 1412 → knowledge ≠ application.

## Done
- v1: chess.com sync, Stockfish analysis, puzzles from own mistakes with SRS, convert-the-win vs Stockfish, daily plan + streak, progress charts.
- Multi-move combinations with alternative-move acceptance (#1), stale-server fix (#2), progress tracker with mastery/motifs/calendar/game impact (#3), hidden combination length (#4).
- Bug fixes: free play from a puzzle (#7), defender Elo no longer weakens later analysis (#6).
- "Co grozi rywal?" trainer (roadmap item 2): threat tasks from ignored threats, two-step solve, SRS, daily goal, Postępy section.
- Opening drill (roadmap item 1, part 2): Lichess explorer with local cache, drill mode against popular opponent moves, repertoire repairs from Stockfish, SRS cards.
- Opening tutorial ("Samouczek"): Budapest, Caro-Kann (classical, advance, Fantasy, exchange, 5.Qe2 trap), Bishop's Opening, Italian, Ruy Lopez, London, Alapin vs the Sicilian, Scandinavian incl. Max's 4.b4 gambit and its traps. Short idea notes, all moves verified by Stockfish, learn + practice mode with SRS, reading links per opening.
- Opening tree (roadmap item 1, part 1): "Debiuty" tab with Max's repertoire per colour and speed, results and Stockfish eval per move, flags for own inaccuracies, opponent mistakes and lines that lose points despite a fine position.

## Next (in priority order)

### 1. Advanced opening trainer
- ~~Build a repertoire tree from Max's own games (per colour), with results and Stockfish eval at every branch.~~ Done ("Debiuty" tab).
- ~~What opponents at his level actually play: Lichess opening explorer API (`explorer.lichess.ovh/lichess`, filter ratings 1200–1600, speeds bullet/blitz). chess.com has no explorer API.~~ Done; the explorer needs a Lichess token since 2025.
- ~~Drill mode: the app plays the opponent, choosing moves weighted by popularity at his level; Max answers from memory; mistakes go into SRS (same Leitner logic as puzzles).~~ Done. Follow-ups: count drill moves in the daily plan, a "due only" drill that starts at due positions.
- ~~Deviation detection~~ Done ("Gdzie schodzisz z teorii" in Debiuty: first move off the tutorial line or repertoire in recent games, with its eval cost and a link to the lesson).
- ~~Gap finder~~ Done ("Dziury w debiutach": positions with the most points lost vs 50%, a fresh Stockfish search says whether the usual move needs a repair or the points go later).
- Opening explanations must come from engine + statistics, not an LLM.

### 2. "What does the opponent threaten?" trainer – done, possible follow-ups
- Control positions without a real threat (answer "nic nie grozi"), so the task does not always imply that a threat exists.
- Also use positions where the threat existed but Max blundered differently, and positions from games where he did not blunder at all.
- Timed mode (e.g. 10 s per task) to train the check under bullet conditions.

### 3. Clock-management insights
- Per game: time spent per move vs position complexity (eval spread of top moves); flag long thinks in simple positions and fast moves in critical ones.
- Conversion mode already supports a clock; add a "simplify when winning" coaching metric (trades made while ahead).

### 4. Motivation polish
- "Points saved" estimate (rating impact of fixed mistake types), weekly summary, badges tied to real improvements (e.g. 10 converted wins in a row).

## Ready-to-use prompts for Claude Code
Start each session in the repo folder (`cd ~/Projects/chess-trainer && claude`). CLAUDE.md is loaded automatically.

1. **Orientation** – "Read CLAUDE.md and docs/ROADMAP.md, look through app/ and summarise the architecture in 5 points. Then run the app without sync on a copy of the database and check that puzzles, conversion and Postępy work."
2. **Opening trainer, step 1** – "Implement roadmap item 1, part 1: build Max's repertoire tree from his games (both colours), store it in SQLite, and add a 'Debiuty' tab that shows the tree with game counts, score and Stockfish eval per node. Branch feature/opening-tree, PR at the end."
3. **Opening trainer, step 2** – "Add the Lichess explorer (ratings 1200–1600, bullet+blitz) as a data source with local caching, and a drill mode where the app plays opponent moves weighted by popularity and Max answers from memory; reuse the SRS from puzzles."
4. **Threat trainer** – "Implement roadmap item 2 as a new puzzle type 'Co grozi rywal?'."
5. **Clock insights** – "Implement roadmap item 3 and add it to Postępy."
