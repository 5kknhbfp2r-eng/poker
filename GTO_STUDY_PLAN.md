# Week-by-Week GTO Study Plan — Quantitative Deep-Stack Cash Player (+ Tournament/ICM slice)

**How to use this:** ~10–12 weeks, ~4–6 hrs/wk. Each week is one theme with a fixed loop:
**read the theory → derive it closed-form yourself → confirm against a solver → drill to a
measurable milestone.** You already own the primitives (equity, EV, MDF, α, blockers,
polarization, Kelly, exploitability), so treat every chart as an *output you can regenerate
from morphology + indifference + equity-realization*, not a table to memorize. Front-loaded by
EV: preflop and single-raised-pot (SRP) c-betting come first (the 80/20). Cash-weighted;
Weeks 8–9 are the tournament/ICM slice.

**Honest scope limit:** true 6-max *multiway* postflop is not solved and not in these tools.
Keep GTO study to **preflop** (solvable) + **HU-derived postflop** (SRP / 3-bet / 4-bet, one
aggressor vs one caller) + **heuristics** for multiway. When 3+ players see a flop you're
extrapolating, not solving — know which mode you're in.

**Free/local tool baseline:**
- **TexasSolver** — postflop engine (Visual Node Lock, Batch Solver, play-vs-strategy). GPU
  build is free-for-personal-use (proprietary EULA, Windows/NVIDIA); CPU build is open-source
  and uses all 24 cores. Postflop **chip-EV only** — it does *not* solve preflop ranges or
  model ICM. ⚠️ RTX 5070/Blackwell: no CUDA-compat statement found — test in Week 1, fall back
  to the CPU build if the GPU build mismatches.
- **Your own Nash push/fold solver** (`push_fold.py`) — the short-stack cEV case; extend it to
  ICM in Week 8.
- **GTO Wizard free tier** — free blog (best free rigorous theory), free range browsing, plus
  1 postflop spot/day, 10 trainer hands/day, 5 analyzed hands/month. (Node-locking is
  Elite-gated there — don't pay for it; free in TexasSolver.)
- **Preflop Trainer** (prefloptrainer.com) — free, no signup, best free range drill.
- Free chart cross-checks: FreeBetRange, PokerCoaching charts.

---

## Week 1 — Theory backbone + tooling
**Focus:** Range morphology (linear/polar/condensed/merged) and when each is correct; the
indifference machinery behind every frequency; the two closed-form identities that anchor all
solver checks.
**Study:** Read (free GTO Wizard blog): *Preflop Range Morphology, How to Solve Toy Games,
MDF & Alpha, Mathematical Misconceptions in Poker.* Install TexasSolver; fix a standard tree
(33/75/125% + all-in, 100bb). Re-derive by hand: bluff fraction `= s/(2s+1)`, MDF `= 1/(1+s)`.
**Drill:** Run `week1_toy_river.py` (this repo) and/or one TexasSolver river polar spot; confirm
bluff% and call% match your closed forms.
**Milestone:** Name the 4 shapes + which fits RFI / 3bet-OOP-deep / cold-call, and your
closed-form numbers match the solver. (See the per-day breakdown at the bottom.)

## Week 2 — 6-max RFI, all positions, 100bb (biggest single EV block)
**Focus:** Reconstruct opens top-down; *why the boundary hand is the boundary* (playability,
dominatedness, blockers); how rake tightens/polarizes.
**Study:** Browse GTO Wizard's free RFI ranges, cross-check FreeBetRange. Reconstruct each
position *before* looking, then diff and explain every mismatch.
**Drill:** Preflop Trainer, RFI-only, all positions; say the boundary reason before flipping.
**Milestone:** Recite BTN/CO/UTG RFI within a handful of boundary hands + justify each; trainer >90%.

## Week 3 — 3-bet + 4-bet ranges, 100bb (IP & OOP)
**Focus:** Build the polar 3-bet by hand (value + blocker-bluffs A5s/K9s; more linear IP/shallow);
the 4-bet-bluff / flat / fold split from indifference.
**Study:** *First-principles exercise (uses your sim):* derive the 4-bet-bluff frequency that
makes a polar 3-bettor indifferent, then compare to the solver — the delta is
equity-realization, which the toy game omits. Start an **Anki deck keyed to boundaries**, not
whole grids (your sim can auto-generate prompts from solver output).
**Drill:** node-lock a wider 3-bet (add A4s–A2s) and measure the postflop-EV cost.
**Milestone:** place A5s/A4s/KTs/AJo/KQo into 3bet/call/fold with rough freqs + explain the gap;
trainer >85%.

## Week 4 — Blind defense & BvB, 100bb
**Focus:** BB flat (condensed, pot-odds *and* realization); SB 3-bet-or-fold; BvB. Key nuance:
**MDF is a toy-game ceiling assuming 0-equity bluffs** — vs real ranges you defend *less*, and
apply MDF only to actual bluff-catchers.
**Drill:** GTO Wizard's 10 free hands/day on BB-defense/BvB; predict defense freq before revealing.
**Milestone:** your BB defense tracks MDF-adjusted-for-realization and you can say *why* it's below raw MDF.

## Week 5 — SRP c-bet as aggressor (IP), whole-board (the postflop 80/20)
**Focus:** **Range advantage → FREQUENCY; nut advantage + fold-equity → SIZE.** The "wetness
parabola": dry→small (33%), wet/dynamic→large (75%+/overbet), monotone→small/check (nut
advantage collapses).
**Study:** Read (free): *The Mechanics of C-Bet Sizing, Flop Heuristics: IP C-Betting,
Interpreting Equity Distributions.* Batch-solve the BTN-vs-BB flop subset (1,755 strategically
distinct flops); aggregate c-bet%/size **by texture** with a short pandas script. ⚠️ A turnkey
Pio-style aggregate report in the GPU build isn't confirmed — plan to script the aggregation.
**Drill:** predict small-vs-large on 5 named textures, then explain the 3 biggest outliers.
**Milestone:** your report reproduces the wetness parabola; you can explain each outlier.

## Week 6 — SRP defense as caller (BB): MDF vs reality
**Focus:** The continue split (call vs check-raise) is board-driven; check-raise% spikes on
ace-high / low-connected (BB lacks middling hands; blockers). Vs *small* c-bets you deliberately
**over-fold the flop** to reach a competitive turn range.
**Drill:** predict check-raise-heavy vs float-heavy on 3 boards before revealing; state the reason.
**Milestone:** explain why the solver defends *less* than raw MDF and predict raise-heavy vs call-heavy boards.

## Week 7 — Turn & river: barreling, give-ups, blockers
**Focus:** Bluff selection isn't "highest equity" — **barrel your worst and best, give up the
medium middle.** On the river, removal often beats raw strength.
**Study:** Read (free): *From Gutshots to Airballs, Blockers & Unblockers, Principles of River
Play.* Geometric sizing `s = (SPR_final/SPR_now)^(1/streets) − 1`. Use GTO Wizard's Blockers tab
(free) to rank bluffs by Δ-fold.
**Drill:** hand-rank bluff candidates by removal on 5 river nodes *before* solving.
**Milestone:** your top-3 land in the solver's top tier on ≥4/5.

## Week 8 — Tournament/ICM slice, part 1: the math + short-stack push/fold
**Focus:** ICM = **chips won worth less than chips lost.** Two closed forms: **Bubble Factor**
`BF = $EV_lost/$EV_won` and **required call equity `= BF/(BF+1)`.**
**Study:** Read (free): *ICM Basics, What is the Bubble Factor?* *First-principles exercise
(extends `push_fold.py`):* wire Malmuth-Harville ICM valuation into your sim (recursive finish
probabilities) and reproduce `BF/(BF+1)` for a 3–4-handed bubble — turns your chip-EV Nash code
into ICM-Nash. Cross-check **HRC's free Nash ICM calc** (holdemresources.net/nashicm).
**Milestone:** your ICM-Nash ranges match HRC within a couple combos; ICM threshold matches the
worked example (`100/84.44 = 1.18 → 54%`).

## Week 9 — Tournament/ICM slice, part 2: bubble matrix, ante-widening, 12–25bb
**Focus:** ICM *restructures* ranges, not just tightens: covered mediums over-fold vs the big
stack's wide jam; antes widen everything; the 12–25bb band is past pure push/fold (postflop +
ICM) so closed-form charts break. Concrete: 10bb UTG shoves ~11.4% cEV but ~8% shove + ~7%
min-raise under ICM — the *shape* changes.
**Study:** Read (free): *How Stack Sizes Change Your Range, Short-Stacked Play in MTTs.* Tabulate
the pairwise bubble-factor matrix (HRC 14-day trial, or Classic ~$16.66/mo — vendor-confirmed,
re-check). Free drilling: DTO Poker free ICM spots.
**Milestone:** you can *compute* the cEV→ICM adjustment and name where BF is highest
(medium-vs-big), lowest (big-vs-short).

## Week 10 — 3-bet & 4-bet pots postflop, deep (100 & 200bb)
**Focus:** Back to cash. Deeper → more polar 3-bets, bigger 4-bets (IP 4-bet ~3× the 3-bet at
200bb vs ~2× at 100bb); 4-bet-pot c-bets stay small (≤½ pot).
**Study:** Read (free): *Crush 3-bet Pots OOP, IP/OOP 4-betting Deep, Defending Tiny 3-bets.*
Solve SB/BTN-vs-BB 3-bet pots at 100 & 200bb; then IP & OOP 4-bet pots at 200bb.
**Milestone:** predict, before solving, that 200bb → more polar 3-bets + bigger 4-bets + small
4-bet-pot c-bets, and your size bands match.

## Week 11 — Integration + exploitation via node-locking
**Focus:** Connect the GTO baseline to exploitative deviation. Read the limits first.
**Study:** Read (free): *Introducing Nodelocking* and — critical — *The Limits of Nodelocking.*
A single lock isn't a maximal exploit; the solver shifts its counter to another street. Correct
method is **iterative/layered locking** (lock the leak → see where the adjustment lands → lock a
realistic response → stop after ~2–3 streets); outputs are **directional, not exact**. In
TexasSolver Visual Node Lock, lock two real population leaks (BB under-check-raises flops;
villain over-folds turn to big bets) and read before/after EV.
**Milestone:** for each lock, state the EV gain, the specific strategy change, and why the
second-order adjustment appears on a different street.

## Week 12 — Own-hand review + consolidation
**Focus:** Turn solver knowledge into table heuristics via *your own* hands; spaced-rep re-test.
**Study:** Review tagged hands: **filter to systematic leaks, rank by EV loss (bb/100), not
frequency mismatch** — mixed strategies make many "wrong" actions ~0 EV; chase only high-EV-loss
errors. For each, run the loop (aggregate report → "why" via the four levers → node-lock). Full
spaced-rep re-test of Weeks 2–7.
**Milestone:** a **one-page personal heuristic sheet** per spot-family, written from solved data.

---

## Ongoing habits
Short daily reps beat long weekly sessions — 15–20 min/day in Preflop Trainer + Anki boundary
cards, always answering *"why is this the boundary hand?"* before flipping. Tag live hands only
where you were genuinely unsure/surprised (never results-based); weekly review ranked by EV loss.
Drill each node to >90% accuracy and <~0.5 bb/100 EV loss, then re-test next day and a few days
later (spaced repetition). Re-solve *families*, not one-off exact hands.

## What to skip
Rules / hand-rankings / basic pot-odds (you own them); rote full-grid chart memorization
(reconstruct instead); generic "GTO in 2026" SEO explainers; paying GTO Wizard *for node-locking*
(free in TexasSolver); expecting TexasSolver to output preflop ranges or ICM (use HRC + your own
solver); trying to "solve" multiway (use heuristics).

## ⚠️ Pricing flagged uncertain — verify live before paying
GTO Wizard tier prices are genuinely unresolved (two contradictory published tables — one
~$26–206/mo, one ~$49–279/mo; official page hides raw prices). **The free tier + your local tools
cover ~90% of the plan, so this doesn't block you.** Confirmed free: GTO Wizard blog + range
browsing + free-tier limits, Preflop Trainer, TexasSolver (both builds), HRC's Nash ICM calc.
Confirmed paid (re-check at checkout): HRC Classic ~$16.66/mo ($119.90/yr); DTO Beginner
~$9.99/mo; ICMIZER Pro ~$179.99/yr.

---

## Week 1 — per-day schedule (~5 hrs total)

| Day | Time | Goal | Do |
|---|---|---|---|
| **1** | ~50 min | Name the 4 range shapes | Read *Preflop Range Morphology* + *Mathematical Misconceptions*. Write a 4-line note: one example spot per shape. |
| **2** | ~60 min | Derive the two identities by hand | Read *How to Solve Toy Games* + *MDF & Alpha*. On paper, derive bluff fraction `s/(1+2s)` and MDF `1/(1+s)` from the indifference condition. |
| **3** | ~40 min | See the identities *emerge* from a solver | Run `python week1_toy_river.py`. It fictitious-plays the river toy game to equilibrium; the solver columns match your closed forms across bet sizes. Change the bet-size list; predict before running. |
| **4** | ~75 min | Working solver + a saved tree | Install TexasSolver (see repo notes). Test the GPU build on the 5070; if CUDA/arch error, use the CPU build (all 24 cores). Fix your standard tree (flop 33/75, turn/river 75/125 + all-in, 100bb). |
| **5** | ~60 min | Week-1 milestone | In TexasSolver build a river polar spot (polar bettor vs bluff-catchers, blank river, one bet size s). Read its bluff% + caller call%; confirm they match `s/(1+2s)` and `1/(1+s)` and your toy solver. |
| **6** | ~30 min (opt) | Consolidate | Write the one-liner: which shape for RFI / 3bet-OOP-deep / cold-call. Note anything that didn't click to revisit. |
