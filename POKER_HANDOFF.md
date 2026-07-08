# Poker Strategy Simulator — Handoff (self-contained)

Read top-to-bottom; assumes ZERO prior context. Working dir: `C:\Users\explo\claude2\poker`.
Core sim is **pure Python 3.10 stdlib**. On Windows; run via `python xxx.py`. Two subsystems now:
(A) the original **6-max sim** that pressure-tests the user's strategy (offline, stdlib), and
(B) the **GTO-card project** — a from-scratch heads-up (HU) strategy measured against the real
Slumbot bot + a local TexasSolver/LBR pipeline (needs network + an external solver binary).

---
# §DURABLE KNOWLEDGE (cumulative — append/merge, never wipe)

## D1. What this project is
The user (a quantitative recreational poker player) hand-designed his own No-Limit Hold'em
strategy (equity thresholds + Kelly-style sizing). We built a from-scratch simulator to
pressure-test and tune it, then to design improved strategies, then (latest arc) to push a
heads-up strategy as close to GTO as this hardware allows. Deliverables: validated equity engine,
cash + tournament sims, many "hero" strategy versions, opponent bots, a real Nash push/fold
solver, strategy write-ups, and (this arc) an HU strategy + LBR/TexasSolver/Slumbot toolchain.

## D2. Core sim — VALIDATED, don't rewrite
Confirm green (all PASS; ~5-45s each; first run builds caches):
- `python run_cash.py --selftest`  · `python run_tourney.py --selftest`
- `python poker_sim.py --selftest` · `python poker_sim.py --validate-eval` · `python push_fold.py`

Files:
- `poker_sim.py` — MC equity engine + fast `eval7` (mini-PokerStove). Cards are `(rank_int 2-14,
  suit_int 0-3)`; `RANKS="23456789TJQKA"`, `SUITS="cdhs"`. `parse_hand("AsKh")`, `parse_board`,
  `hand_class`, `preflop_ranking` (cached), `class_combo_count`.
- `engine.py` — 6-max NLHE CASH engine; resets stacks to 100bb each hand (no side pots). Defines
  `PlayerView` (all a bot sees) + `Player`.
- `tourney_engine.py` — single-table SNG: stacks carry, players bust, blinds escalate, real side
  pots. `PlayerView` gains `players_left`.
- `push_fold.py` — REAL computed Nash push/fold equilibrium (iterated best-response on the 169x169
  all-in equity matrix). `nash_shove_range/pct(M)`, `nash_call_range/pct(M)`.
- `hero.py` — THE hero bot; one `Hero(version=...)` dispatched in `decide()`. Versions:
  v1=user's strategy as stated; v2=+data-corrected caps; **v3=+raise-penalty (the tuned baseline)**;
  cash2=v3+position/BB-defense/c-bets; tourney=push/fold+steal gears; crush=cash2+opponent reads;
  crushT=tourney+reads; crush2=crush hardened (BEST general cash); **crushT2=BUGGY (hangs) +
  redundant — do NOT run**; plus this-project additions (D5): **tagmem, tagmemt, crush3**.
  Opponent model: `self.opp`, `_classify` -> loose/tight x passive/aggressive.
- `archetypes.py` — opponents `calling_station, nit, tag, lag, fish, computer, gto`. `gto` is a
  STRONG reg (Nash push/fold + GTO preflop + MDF postflop). All TOURNAMENT-AWARE (short-stack
  push/fold <25bb). `tag`/`nit` are the tough reference opponents.
- Runners: `run_cash.py --hands N`, `run_tourney.py --tourneys N --versions a,b,c`.
- Write-ups: `poker_strategy_spec.md` (v3), `poker_strategy_improved.md` (cash2/tourney),
  `poker_strategy_crush.md` (crush 4-box). `SIM_RESULTS.md`, `TAG_CARD.md` (D5).
  `GTO_CARD_PLAN.md`, `GTO_STUDY_PLAN.md` + `week1_toy_river.py` (D6).

## D3. Verified sim results (magnitudes vs FIXED bots are OPTIMISTIC — trust DIRECTION + MIXED)
CASH bb/100 (mixed table, pooled 125k+): v3 ≈ 0 (breakeven) · cash2 +14 · crush +31 · crush2 +42.
Per-type: crush2 crushes station +113/fish +93/lag +52; ≈breakeven vs nit/tag/gto (within CI).
TOURNAMENT ROI (tournament-aware villains; 0=breakeven, -1=lose buy-in): v3 -0.62 (blinded out) ·
tourney +0.23 · crushT +0.16 (reads add ~nothing in tourneys — EV lives in push/fold).
Protagonist-at-mixed-table leaderboard: tag +52 ≈ nit +51 > gto +32 > computer +20 > lag +5 >
station -40 > fish -83 (tight-aggressive is the winning baseline; PASSIVITY is what loses).

## D4. Big settled conclusions
1. User's strategy = disciplined ~breakeven CASH, structurally-LOSING tournament (no push/fold gear
   -> blinded out). CASH fix = position+BB-defense+c-bets+reads. TOURNEY fix = push/fold+steal gears.
2. You CANNOT beat a competent/balanced reg (true GTO) for profit — **breakeven is the ceiling.**
   Proven twice: 3-bet-light vs the TAG spewed -99 bb/100 (reverted; see NOTE in `_preflop_cash2`);
   crush3 could not beat the tag (D5). The exploitable axis is PASSIVITY, not tightness.
3. The sim `gto` bot is genuinely strong (Nash push/fold verified vs charts) but its POSTFLOP is an
   MDF approximation, NOT a true solve — pure Python can't fairly run a postflop solver.
4. Data BACKED user instincts: 60%-vs-random ≈ top ~16.6% hands; +3%/pair-level; two-pair
   unaffected by overcards vs random; coordinated-flop straight penalty ≈ -10% flop/-5 turn/~0
   river; his decimal-odds Kelly. CORRECTED: equity-vs-random overstates dominated ace-rags/
   offsuit-broadways vs real ranges; 4-flush "everything <50%" holds only for one pair.

## D5. tagmem / tagmemt / crush3 (in hero.py; committed prior; PROVEN)
- **tagmem** = a simple MEMORIZABLE tight-aggressive CASH strategy (positional opens, 3-bet QQ+/AK,
  postflop TIERS: two-pair+=stack off / top-pair=one street / else give up; never pay off a tight
  player; wide button steals). RESULT: crushes weak (station +195, fish +186, lag +54, mixed +58),
  and **slightly BEATS the tag reg +1.16 ±0.49 bb/100 over 22M hands** (CI clear of 0). Write-up:
  `TAG_CARD.md`. Method note: the exploitable axis is passivity; the wide-button steal is the one
  move that flips it positive vs the reg (tight players over-fold blinds w/ no pot-odds defense).
- **tagmemt** = tagmem deep + push/fold gears when short (dispatch in `decide` via
  `_preflop_tagmemt`/`_postflop_tagmem`). RESULT: **positive ROI vs EVERY tournament field through
  CI** (4000 SNGs): nit +0.90, fish +0.77, station +0.46, mixed +0.32, computer +0.31, lag +0.25,
  tag +0.21 (CI floor +0.16). Tournaments are a different game — tight players blind out.
- **crush3** = crush2 + disciplined fold-equity harvest vs classified-tight. BEATS the nit
  +4.8 ±3.3 (300k); does NOT beat the tag (-3.6). Confirms D4.2.
- `SIM_RESULTS.md` is the definitive results record for D3/D5.

## D6. GTO-card project (THIS arc) — infra + findings
GOAL (`GTO_CARD_PLAN.md`): a human-readable HU strategy that does **-10 to -20 bb/100 vs Slumbot**
and crushes humans, then scale to the 9-max→HU × cash+tournament matrix (near-GTO preflop
everywhere + solver-aligned 2-player postflop + explicitly-heuristic multiway).

Infrastructure (all NEW this arc):
- `slumbot_hu.py` — HU harness vs the **Slumbot public API** (near-Nash HUNL bot, 50/100 blinds,
  200bb, resets each hand) + the HU strategy itself (`hu_decide`). NETWORKED (urllib) + threaded.
  `strategy_incr()` is the single entry point (used by both Slumbot play and LBR). Modes:
  `run N conc outfile` (play + log JSONL), `report file` (leak report), `test` (3 verbose hands).
  Env `HU_3BP_OFF=1` disables the solver postflop modules; `USE_3BP` defaults ON.
- `lbr.py` — **Local Best-Response exploiter**: holds the (deterministic) strategy fixed, tracks
  its exact/soft range, computes max-EV counter. `sanity` (fold-victim=+75.00 exactly), `run N P`,
  `report N P`. Fast (~50-380 h/s, 24 cores, paired seeds).
- `ts_solve.py` — **TexasSolver console pipeline** (fully scriptable, no GUI). Generates params
  from `hu_ranges`, runs `console_solver.exe`, parses combo-level JSON, aggregates into our tier
  vocabulary. `TS_FAMILY=3bp|srp`; memory watchdog (kills >18GB). Boards banked to per-family
  `agg.jsonl` in scratchpad.
- `hu_ranges.py` — **research-VERIFIED HU preflop charts** (169-class, with mixing freqs): SB open
  87%, BB defend 77% / 3-bet 18%, SB-vs-3bet, BB-vs-4bet, jam-calls; provenance-tracked 100bb→200bb
  adjustments. `python hu_ranges.py` prints aggregate freqs.
- **TexasSolver** installed at `C:/Users/explo/claude2/ts/TexasSolver-v0.2.0-Windows/` — OUTSIDE
  the repo, NOT tracked (41MB; rebuild = download v0.2.0 Windows zip, see REBUILD.md). CPU/open-
  source build; uses all 24 cores.

KEY RESULTS (vs Slumbot = the real referee; ±~27 at 20k hands, ±~55 at 5k):
- HU strategy trajectory: crude v1 **-75** -> structural v3 **-36** -> +verified charts **-40 ±27**.
- **Solver postflop modules (3BP + SRP, tier-level) HURT.** A/B 20k each: modules ON **-59.5 ±27.5**
  vs OFF **-40.3 ±26.9**. Cause: 5 tiers lump combos the solver splits (AK-top-pair ≠ A2-top-pair);
  "range-average correct" is wrong for the specific hand. **Finer hand buckets (8-10 equity
  buckets) are the PRECONDITION for solver content to help at all.**
- LBR: heuristic preflop **+329** -> charts **+277** (paired, real). BUT LBR exploits the
  deterministic `_mix` (god-mode combo tracking); its number does NOT correlate with Slumbot
  improvement (solver patches moved LBR little/none). LBR = good LEAK-FINDER, BAD keep/revert
  scoreboard. Soft-filter (mixed-strategy) LBR added; still ~+270.

CONCLUSIONS (this arc — settled):
1. A human-readable card **cannot break even vs Slumbot** — that requires ~Slumbot-fidelity = a
   full solve (~2 TB RAM). A rule-card floor at this (5-tier) granularity is ~**-40**.
2. **You don't beat pros with a GTO card** — at -10/-20 vs Slumbot you'd ~break even vs strong
   regs/pros and crush everyone weaker. Beating pros needs the EXPLOIT/read layer (separate).
3. Multiway (3+ to the flop) postflop is **not solvable** — heuristics only (no solver, ill-defined
   equilibrium). Preflop + HU-derived 2-player postflop are the only genuinely GTO-able parts.
4. **MEASUREMENT is the binding constraint**: ±15-precision Slumbot verdicts cost ~60k hands (~2h)
   per arm. Fine per-tweak iteration is not verifiable at reasonable cost -> batch big changes,
   verify with big milestones.

METHODOLOGY LESSONS (hard-won this arc):
- Streets are COUPLED — partial-street solver alignment measures WORSE until its follow-through
  lands (floats that then fold to a turn barrel are worse than folding the flop).
- Leak-bucket SIGNS mislead — a river patch chosen by bucket signs measured **-138** and was
  reverted; a bucket's sign ≠ the marginal EV of the action defining it (counterfactual matters).
- TexasSolver console is viable headless (16s wide-range flop→river to 5min–15min for deep trees).
  The FULL-SPR (200bb) SRP tree OOMs a 31GB machine (~20GB) — watchdog-killed; **this almost
  certainly caused a mid-session Windows crash.** Solve SRP at 100bb effective; single flop size.

## D7. ENV / gotchas (STILL RELEVANT)
- **Background shells get orphaned** across turns/teardowns; a mid-session Windows CRASH also
  happened (see D6 OOM). Long jobs write durable incremental output (JSONL) + are RESUMABLE
  (`ts_solve.py sweep <start>`; slumbot logs append). Prefer foreground for short; for long,
  background + durable file, and re-launch on notification.
- Slumbot API: online-only, ~9-11 hands/s at conc 12; anonymous token; throttle (research/hobby).
- Caches: `preflop_ranking_cache.json` (~3KB, COMMITTED baseline), `push_fold_equity_cache.json`
  (~850KB, gitignored, rebuilt on first run). Scratch files match `_scratch_*.py` (gitignored).

## D8. v4 finer-bucket FLOP layer (poker.3) — built, measured, NO IMPROVEMENT (coupling)
GOAL: fix the D6 leak (5 tiers range-average combos the solver splits) with a finer postflop
vocabulary so solver content can help. Files (all committed, stdlib):
- `hu_buckets.py` — THE fix: bucket a combo by EQUITY-vs-the-arriving-range (8 octiles) x a
  strong-draw flag (>=8 outs). Shared by aggregation AND play; deterministic (stable FNV seed +
  `BUCKET_ITERS=200`) so a (hole,board,node) buckets IDENTICALLY both ends — the load-bearing
  invariant. Opp arrival ranges centralized from `hu_ranges` (mirror `ts_solve`). The D6 split is
  real: on As7d2c, AK(.89->oct7) and A2(.85->oct6) separate where the old vocab lumped both as
  `tp`; strong draws aggress far beyond same-equity made hands.
- `v4_aggregate.py` — re-buckets the SURVIVING TexasSolver dumps (NO re-solve) into
  `rules[fam][role][ctx][tex][bucket]` -> `hu_rules_v4.json` (committed, ~20KB, 265 cells). FLOP
  only this arc (stops at the first chance node). ctx = face(defending) / lead(betting).
- `slumbot_hu._v4_flop` (`HU_V4=1`, default OFF) — play-time dispatch. A MULTI-AGENT REVIEW found
  5 real bugs (all fixed): face cells (built from the solver's 33% bet) MUST be gated to the exact
  solved node — small FIRST bet only (`price<=0.36`), `my_street==0` (not a raise of our own bet),
  `nb in {1,2}`; else fall back to v3. 'r' sized 0.6x pot (the solved raise). E: modal fallthrough.
- MEASURED (poker.3, the real referee): flop-only v4 = **-49 +/-19 vs Slumbot (40k hands, 0 err)**
  vs the standing -40 +/-27 baseline -> INDISTINGUISHABLE, slightly worse point estimate. NO
  improvement. Slumbot leak report: the bleed is DOWNSTREAM (turn/river in SRP pots — BB-SRP-river
  call-and-lose -9.9 @15.5%, BTN-SRP-river bet-and-lose -19.8 @5.9%); the flop nodes themselves are
  minor. This is the D6 COUPLING trap: v4 changes only the flop but sends weaker ranges to later
  streets, where v3 then bets/calls and loses. Finer buckets are NECESSARY but not SUFFICIENT — the
  TURN extension (complete the street sequence) is the make-or-break next test.
- LBR RE-CONFIRMED as a BAD keep/revert scoreboard: buggy v4 read +675 (god-mode punishes the extra
  mixing + the wiring bugs); fixed v4 +275 ~= baseline +188 noise; NEITHER predicted the real -49.
  Trust Slumbot at milestones, not LBR.

---
# §CURRENT STATE / IN-PROGRESS (rewritten each session)

- **Branch `poker.3`** off `main` @ `poker.2`. NOT yet landed on main. Steps committed:
  `poker.3.1` baseline lock (USE_3BP default OFF -> clean -40); `.2` `hu_buckets.py`; `.3`
  re-aggregate -> `hu_rules_v4.json`; `.4` wire `USE_V4` flop + fix 5 review bugs; `.5`
  `BUCKET_ITERS`->200 + re-aggregate; `.6` REBUILD docs. Core sim (D2) untouched, still green.
- **v4 FLOP layer built/reviewed/measured (D8): -49 ±19 vs Slumbot (40k) = NO improvement over
  -40** (coupling — the bleed is downstream turn/river). `USE_V4` defaults OFF; `USE_3BP` OFF.
- **IN PROGRESS — v4 TURN extension (task #5), the make-or-break test.** Chance-node structure
  scoped: turn continuations live in the dump's `dealcards` dict (52 keys; filter dead/empty);
  turn action nodes share the schema (player 1=OOP, 0=IP); two main flop lines (bet33-call,
  check-check) reach the turn; reach-weight combos by flop own-action probs; turn bets 66% +
  allin, raise 60%. NO river solve (dumps are `dump_rounds 2` = flop+turn) -> river stays v3.
- **OVERNIGHT plan (user offered compute for precision):** once the turn layer lands, run the
  COMPLETE flop+turn v4 AND a paired v3 baseline concurrently, large N (~250k -> ±8 decisive),
  durable JSONL + auto-restart wrapper, stop anytime -> compute mean±CI from the JSONL. This is
  the decisive verdict on whether finer buckets help once the coupling is removed.

## START HERE (next session)
1. Read in order: **this file** (esp. D6, D8) → `GTO_CARD_PLAN.md` → `CLAUDE.md`. For v4 detail read
   `hu_buckets.py`, `v4_aggregate.py`, `slumbot_hu.py` (`_v4_flop` + the `USE_V4` dispatch), `hu_rules_v4.json`.
2. Confirm green: `python -c "import slumbot_hu, lbr, hu_ranges, ts_solve, hu_buckets, v4_aggregate"`;
   `python run_cash.py --selftest`; `python hu_buckets.py` (self-test).
3. If the turn extension is mid-build, continue task #5 (D8 + the scoped chance-node notes above).
   Then measure the COMPLETE v4 on Slumbot (overnight, paired vs v3) — the make-or-break verdict.
4. If complete v4 still doesn't beat -40, the honest conclusion is D6.1/D8 (a readable card floors
   ~-40); pivot to advancing the 9max→HU × cash+tourney MATRIX (higher $/hour vs humans) or writing
   the strategy document at the proven level.

DO NOT: claim a card can beat Slumbot/GTO (D6.1-2, D8); run the FULL-SPR SRP solve on 31GB (OOM/crash
— D6); trust LBR for keep/revert (D6, D8 — it read +675/+275 while Slumbot said -49); expect fine
per-tweak Slumbot verdicts (D6.4 — batch + big milestones); flip USE_3BP/USE_V4 defaults silently;
run `crushT2` (hangs).
