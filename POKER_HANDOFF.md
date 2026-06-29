# Poker Strategy Simulator — Handoff (self-contained)

Read this top-to-bottom; it assumes ZERO prior context. Working dir: `C:\Users\explo\claude2\poker`.
Everything is **pure Python 3.10 stdlib** (no pip installs). On Windows; run via `python xxx.py`.

## 1. What this project is
The user (a quantitative recreational poker player) designed his own No-Limit Hold'em strategy by
hand (equity thresholds + a Kelly-style sizing model). We built a from-scratch simulator to
pressure-test and tune it, then to design improved strategies and measure them. The deliverables
are (a) a validated equity engine, (b) cash + tournament sims, (c) several "hero" strategy
versions, (d) opponent bots, (e) a real Nash push/fold solver, and (f) three strategy write-ups.

## 2. Current state — IT ALL WORKS (except one known bug)
Run these to confirm (all should say PASS; each ~5-45s, first run builds caches):
- `python run_cash.py --selftest`      -> cash engine self-tests (chip conservation, AA vs KK=82.9%, etc.)
- `python run_tourney.py --selftest`   -> tournament engine self-tests (side pots, payouts, blind escalation)
- `python poker_sim.py --selftest`     -> equity engine vs known benchmarks
- `python poker_sim.py --validate-eval`-> fast evaluator is order-identical to the reference
- `python push_fold.py`                -> prints the computed Nash push/fold ranges (should match charts)

KNOWN BUG: hero version **`crushT2` HANGS** (a short-stack bet-sizing path loops a hand forever in
the tournament engine). Do NOT run `--versions crushT2`. It is also REDUNDANT (see §5). All other
versions run fine.

ENV NOTE: background shell commands kept getting killed by process teardowns between turns. Run
sims **foreground** (or expect possible orphaning). If multiple python.exe linger, `taskkill //F
//IM python.exe` then re-run. Equity matrices are disk-cached (`preflop_ranking_cache.json`,
`push_fold_equity_cache.json`) so reruns are faster.

## 3. Key files
ENGINES / CORE (don't rewrite; they're validated):
- `poker_sim.py`  — Monte Carlo equity engine + fast `eval7` (mini-PokerStove). CLI: `"AsKh" "QdQc"
  --board 2h7s9c --iters 100000`, `--vs-range top20 --opponents 1`, `--dump-ranking`, `--selftest`,
  `--validate-eval`.
- `engine.py`     — 6-max NLHE CASH engine. Each hand resets all stacks to 100bb (no side pots, by
  design). Defines `PlayerView` (the only thing a bot sees) and `Player`.
- `tourney_engine.py` — single-table SNG: stacks carry over, players bust, blinds escalate, real
  side pots. Builds an `engine.PlayerView` (adds `players_left`).
- `push_fold.py`  — REAL computed Nash push/fold equilibrium (iterated best-response on the 169x169
  all-in equity matrix). `nash_shove_range/pct(M)`, `nash_call_range/pct(M)`. `--selftest`.

STRATEGY / BOTS:
- `hero.py`       — THE hero bot. One class `Hero(version=...)`, dispatched in `decide()`. Versions:
    v1   = user's strategy exactly as stated (value-only, position-independent top ~16.6% range)
    v2   = v1 + data-corrected postflop estimates (caps)
    v3   = v2 + "raise-penalty" rule. THIS IS THE BASELINE (= "the user's strategy, tuned").
    cash2= v3 + position-based opens, big-blind defense, flop c-bets (the CASH improvements)
    tourney = push/fold + steal "gears" for tournaments (uses Nash push/fold)
    crush  = cash2 + opponent-adaptive reads (classifies each opp; exploits the 4 player-types)
    crushT = tourney + the same adaptive reads
    crush2 = crush, HARDENED (fixed a LAG over-call; plays solid vs balanced/unknown). BEST CASH.
    crushT2= crushT + crush2's cash reads. **BUGGY (hangs) + redundant — see §5.**
  Also contains the opponent model (`self.opp`, `_classify` -> loose/tight x passive/aggressive).
- `archetypes.py` — opponents: `calling_station, nit, tag, lag, fish, computer, gto`. `gto` is a
  STRONG reg (uses the Nash push/fold + GTO preflop ranges + MDF postflop). All are now
  TOURNAMENT-AWARE (short-stack push/fold when effective stack <12bb).

RUNNERS:
- `run_cash.py`   — `--hands N [--skip-selftest]`. Currently runs versions `["cash2","crush","crush2"]`
  vs each archetype (incl. gto) + a MIXED table. Prints bb/100 +/- 95% CI + leak buckets.
- `run_tourney.py`— `--tourneys N --versions a,b,c [--skip-selftest]`. Prints ROI/ITM/1st%/avg-finish
  per field + MIXED. (Tournament payout: top-2 of 6 get 65%/35%.)

STRATEGY WRITE-UPS (the human-readable conclusions; read these to understand the strategy):
- `poker_strategy_spec.md`     — BASELINE (v3): the value core + validated postflop reads.
- `poker_strategy_improved.md` — the cash improvements (cash2) + tournament gears (tourney).
- `poker_strategy_crush.md`    — the opponent-adaptive "4-box" exploit framework (crush/crush2).
- `CLAUDE.md`                  — behavioral guidelines for the assistant (think before coding,
  simplicity, surgical changes, verify). FOLLOW THESE.

EXPERIMENT SCRIPTS (one-offs that produced the data behind the rules; keep for reproducibility):
`run_experiments.py, user_followup.py, run_board_tests.py, run_board_tests2.py, run_rules_v2.py,
run_flop_straight.py, run_straight_streets.py`.

CRUFT (safe to delete): `_scratch_multi.py, _scratch_diag.py, _scratch_baseline.py` (left by a
crashed background agent). `__pycache__/`.

## 4. Verified results (the headline findings)
Magnitudes vs these FIXED bots are OPTIMISTIC (real opponents adapt; these don't) — trust the
DIRECTION and the MIXED-table composite, not the eye-popping per-bot numbers.

CASH (bb/100, mixed realistic table):
- v3 (baseline)  ~ +2 to +6   (≈ breakeven)
- cash2          ~ +23        (position + BB defense + c-bets)
- crush2         ~ +45        (adaptive). Crushes exploitable types (station +57, fish +88,
  lag +36); ≈ BREAKEVEN vs the tough ones (nit ~-4, tag ~-3, gto ~+10 — all within CI of 0).

TOURNAMENT (ROI, realistic push/fold villains; 0=breakeven, -1=lose whole buy-in):
- v3 (baseline)  ~ -0.59   (LOSES — gets blinded out; ~90%+ of busts are short-stack grind-downs)
- tourney gears  ~ +0.19   (winner)
- crushT         ~ +0.08   (adaptive ≈ the plain gears — reads DON'T help tournaments)
  NOTE: an earlier run with cash-style (non-tournament) villains gave the gears a fake +0.72; the
  user correctly flagged this, villains were made tournament-aware, and the edge dropped to ~+0.2.

## 5. The big conclusions (these are settled)
1. The user's strategy is a disciplined ~breakeven CASH strategy and a structurally-LOSING
   tournament strategy (no push/fold gear -> blinded out).
2. CASH fix = position + blind defense + fold equity (c-bets) + opponent reads -> clear winner.
3. TOURNAMENT fix = push/fold + steal gears -> winner. Opponent-adaptation adds ~nothing in
   tournaments (EV lives in push/fold). So the tournament "crush" version IS just the gears;
   `crushT2` (bolting cash reads onto the gears) is both buggy AND pointless -> use `crushT`/`tourney`.
4. You CANNOT beat good players (a true-GTO bot / competent reg) for profit — breakeven is the
   ceiling. PROVEN the hard way: trying to force an edge vs the TAG (3-bet-light) spewed -99 bb/100
   and was reverted (see the NOTE comment in hero.py `_preflop_cash2`).
5. The GTO bot is genuinely strong now (Nash push/fold verified vs published charts; `crush` only
   ~breakeven against it). Its POSTFLOP is a strong MDF approximation, not a true solve (pure
   Python can't fairly run a real postflop solver — don't claim otherwise).
6. Data BACKED several of the user's own instincts: 60%-vs-random ≈ top 1-in-6 hands; "+3% per
   pair level"; two-pair is unaffected by overcards vs a random hand; coordinated-FLOP straight
   penalty ≈ -10% (decays -5% turn / ~0 river); his decimal-odds Kelly reasoning. It CORRECTED
   others (equity-vs-random overstates dominated ace-rags/offsuit-broadways vs real ranges; the
   4-flush "everything <50%" only holds for one pair; stacking off too light).

## 6. In-progress / blockers
- `crushT2` hangs (short-stack bet-size loop) + is redundant. NOT fixed. Decision needed (see §7).
- No other blockers. Everything else passes self-tests.

## 7. NEXT STEPS for a fresh session (suggested order)
FIRST, to get oriented: read this file, then `CLAUDE.md`, then the 3 strategy `.md` files in order
(spec -> improved -> crush). Then `python run_cash.py --selftest` and `run_tourney.py --selftest`
to confirm green. Skim `hero.py` (versions + opponent model) and `archetypes.py`. The user's
profile/preferences are in the auto-loaded memory (quantitative; wants data-backed verification on
the vs-random framework; collaborative & values honesty/concessions; OK with ruin; skeptical of
"ranges"; wants MEMORIZABLE rules).

THEN prompt the user with these options (in rough priority order):
  (A) crushT2 cleanup — "crushT2 is buggy (hangs) and redundant; alias it to crushT so the name
      runs, or just delete it?" (small, closes the loop on the last request.)
  (B) "Fold the final verified numbers (§4) into poker_strategy_crush.md as the definitive
      summary?" (the crush doc still cites earlier numbers.)
  (C) "Build a single printable one-page TABLE CARD combining the cash rules + tournament gears +
      the 4-box read grid, in the memorizable form he takes to the table?" (a natural capstone he
      hinted at wanting.)
  (D) "Anything else to tune/test, or call the analysis complete?"

Recommend offering A+B+C together and asking which he wants; the analysis itself is essentially
complete and well-verified.

DO NOT: re-run huge background sims (they get orphaned — run foreground); claim the GTO bot is a
true solver; try to "beat" the GTO/reg bots (it's mathematically impossible — see §5.4).
