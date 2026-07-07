# Plan: The Full-Matrix Near-GTO Strategy Document
## 9-max → HU × Cash + Tournament — breakeven-vs-pro level, fastest path on this machine

**Goal.** Produce a human-readable, multi-page strategy document covering every table size
(9-max down to heads-up) in both cash and tournaments, built as:
**near-GTO preflop everywhere + solver-aligned 2-player postflop + explicitly-heuristic multiway.**
Target quality: ~breakeven vs professional/near-GTO play in the segments where that is
measurable, crushing vs everything weaker.

**Hard ceilings (accepted up front, so nothing below over-promises):**
- No card breaks even vs a full solve. HU target = **−10 to −20 bb/100 vs Slumbot** (current: ~−38).
- Multiway (3+ to the flop) has **no GTO** — those sections are labeled HEURISTIC, validated
  in-sim only. In 9-max a large share of pots is multiway; that share of the document is
  principled but unprovable.
- 6/9-max "vs pro" cannot be externally refereed (no obtainable 6/9-max GTO bot). Proxy =
  LBR exploitability (below) + the sim's Nash-based `gto` bot + tournament-aware fields.
- This machine (24 cores / 31 GB / RTX 5070) can: run TexasSolver postflop solves, LBR search,
  and all sims. It cannot: run full preflop solves (needs ≥64 GB) — preflop comes from
  published solver charts instead. No hardware upgrades assumed.

---

## Architecture — three layers, one indexing trick

**Layer P — Preflop (near-GTO, the real thing).** Source published GTO solutions (free chart
sources + GTO Wizard free-tier browsing; HRC for ICM). Encode as machine-readable ranges in the
repo; render as charts in the document.
**The indexing trick that collapses the matrix:** ranges are indexed by **position relative to
the button** (BTN, CO, HJ, ... , blinds). A 9-max table is a 6-max table with three extra early
seats; as players leave, seats *drop off the front* and the remaining ranges barely move. So
9-max → HU is ONE parameterized range table + an early-seat extension + a "tighten ~1 notch per
extra player behind" rule — not 8 separate strategies. This is also exactly the tournament
table-shrink spectrum (9 → 2 as players bust) — one encoding serves both.

**Layer S — 2-player postflop (solver-aligned).** SRP / 3-bet / 4-bet pots, one aggressor vs one
caller. TexasSolver batch-solves on this machine; aggregate outputs into texture-indexed rules
(the Week-5 method from GTO_STUDY_PLAN.md: range advantage → frequency, nut advantage → size).
Key reuse: 2-player postflop play depends on the *ranges that arrived*, not the table size — so
one postflop rule-set, parameterized by (pot type, position, ranges), covers every table size.

**Layer M — Multiway postflop (explicit heuristics).** No solver exists. Principled rules
(value shifts up ~a tier, bluff frequency → near zero, MDF splits across callers, position
premium grows), each tagged HEURISTIC in the document and validated only by sim EV vs fields.

**Layer T — Tournament overlay.** Stack-depth gears (reuse `push_fold.py` Nash for cEV) +
**ICM-Nash extension** (Malmuth-Harville into `push_fold.py`; cross-check HRC's free Nash calc)
+ bubble-factor adjustments + the table-shrink spectrum from Layer P.

---

## The measurement stack (what "breakeven vs pro" means, per segment)

| Segment | Referee | Target |
|---|---|---|
| HU cash | **Slumbot API** (external, near-Nash) | −10 to −20 bb/100 |
| Any 2-player node | **LBR exploiter** (build once, Phase 0) | exploitability falling per patch; plateau < ~30 bb/100 (lower bound) |
| 6/9-max cash | sim `gto` bot + archetype fields + LBR per-node | ≥ breakeven vs `gto`, crush fields |
| Tournament | tournament-aware fields incl. Nash `gto`; ICM ranges vs HRC | ROI > 0 all fields; ICM ranges match HRC within combos |

**The LBR exploiter is the single most important build** — it replaces the 75-min/±40-bb noise
loop of testing vs Slumbot with a deterministic exploitability number computed locally in
seconds. Design: hold our strategy fixed as a known function; the exploiter, at each decision,
Monte-Carlo-rollouts each abstract action (fold / call / bet 33 / bet 75 / bet 150 / all-in)
against our *known* response function and picks max-EV. That is a **lower bound** on true
exploitability — perfect for iterate-and-watch-it-fall, honest about not being the full number.

---

## Phases (ordered for fastest path: measurability first, reuse first)

### Phase 0 — Infrastructure (the scoreboard) — ~1–2 sessions
1. **Build the LBR exploiter** (HU first; it generalizes to any 2-player node).
2. Extend `engine.py`/`tourney_engine.py` from fixed 6 seats to **N ∈ [2..9]** (validation
   fields at every table size).
3. Regression harness: one command that reports (LBR exploitability, sim EVs, and — on demand —
   a Slumbot batch) for any strategy version.
**Exit:** LBR number for the current HU v3/v4 strategy reproduces its known weakness ordering;
9-max and HU sim tables run green.

### Phase 1 — HU cash vertical slice (prove the pipeline) — ~2–4 sessions
Order rule: **known-best content FIRST, then measure, then patch what remains** — never
hand-patch a leak that solver content is about to overwrite.
1. Baseline LBR on HU v3/v4 (done: **+329 ±73**; ~−38 vs Slumbot).
2. **Import HU preflop GTO ranges** (published charts) to replace the heuristic
   percentiles — the single biggest content upgrade, done before any patching.
3. Re-run LBR (see the drop from the chart import).
4. **The core loop — LBR triages, TexasSolver fixes, LBR confirms** (one loop, not two
   steps): leak report ranks postflop spot-families by EV bled → solve the top family in
   TexasSolver (with the imported chart ranges as inputs; user drives GUI or we script the
   console build) → compress the solve into rules → LBR re-score (47s, paired seeds) →
   keep/revert → next family. Heuristic patches only where a solve isn't practical.
5. **Validate vs Slumbot** once per milestone, not per tweak (~40k hands when it matters).
**Exit:** Slumbot ∈ [−20, −10]. This proves every tool in the chain; everything after is
scaling content, not inventing method.

**MEASURED REALITY (2026-07-07), after preflop charts + 3BP flop/turn + SRP flop/turn
solver modules:** Slumbot readings cluster at −38 to −69 with ±55 CIs at 5k hands —
**no content push since the v3 structural rewrite (−36) has measurably moved the real
benchmark.** Three lessons now proven: (1) streets are coupled — partial-street
alignment measures worse until its follow-through lands; (2) leak-bucket signs mislead
(a river patch by bucket signs measured −138 and was reverted); (3) the binding
constraint is MEASUREMENT: ±15-precision Slumbot verdicts cost ~60k hands (~2h) per
arm, so fine-grained patch iteration is not verifiable at reasonable cost. A definitive
20k-per-arm A/B (modules on/off) decides the default config; the honest hypothesis is
that rule-granularity translation loss ~cancels the solver content's edge, and −38 ±15
is close to this architecture's demonstrated level vs a near-Nash opponent.

### Phase 2 — Preflop layer, full matrix — ~2–3 sessions
1. Encode published 6-max + 9-max cash 100bb charts into button-relative range tables
   (machine-readable JSON in repo; rendered charts in the document).
2. Verify the button-relative collapse: diff 9-max vs 6-max vs HU charts per seat-from-button;
   encode the residual "players-behind tightening" rule.
3. Depth bands: 200 / 100 / 50 / 25 / ≤12bb (the last two reuse `push_fold.py` Nash).
**Exit:** one range function `range(seats_left, pos_from_btn, depth, action_facing)` backing
the whole matrix; sim win-rates at 6-max don't regress vs tagmem's current preflop.

### Phase 3 — 2-player postflop alignment — the long middle — ~4–8 sessions
1. Batch-solve the priority families in TexasSolver (BTN-vs-BB SRP first — highest frequency —
   then blinds-vs-late SRP, 3-bet pots, 4-bet pots; 100bb first, then 50/200).
2. Aggregate solver output → texture-indexed rules (script the aggregation; pandas).
3. Each family: patch rules → LBR re-score → keep/revert. The loop from Phase 1, per family.
**Exit:** LBR plateau per family; 6-max sim EV vs `gto` bot ≥ breakeven with the new postflop.

### Phase 4 — Multiway heuristics (explicit, honest) — ~1–2 sessions
Value-up-a-tier / no-bluff / split-MDF / position-premium rules, tested vs 3-way+ sim fields at
9-max and 6-max. Every rule tagged HEURISTIC in the document.
**Exit:** multiway leak buckets in sim no worse than tagmem's; document section written.

### Phase 5 — Tournament overlay — ~2–3 sessions
1. **ICM-Nash**: wire Malmuth-Harville into `push_fold.py`; reproduce bubble-factor math;
   cross-check HRC free calc (optional: HRC 14-day trial for the bubble matrix, ~$17/mo after).
2. Stack-depth gears + table-shrink spectrum (Layer P already gives 9→2).
3. Validate: ROI vs tournament-aware fields at 9-max, 6-max, short-handed, HU endgame.
**Exit:** positive ROI every field/size; ICM ranges match HRC within a couple combos.

### Phase 6 — The document + final validation — ~2 sessions
Assemble `GTO_STRATEGY.md` (as long as it needs to be):
1. **Part I — Preflop atlas**: button-relative charts × depth bands × cash/ICM overlays.
2. **Part II — 2-player postflop**: per spot-family, texture-indexed rules with frequencies
   (the solver-aligned layer), each with its "why" (range/nut advantage, MDF, blockers).
3. **Part III — Multiway** (tagged heuristic) and **Part IV — Tournament overlay** (gears,
   ICM, table-shrink spectrum).
4. **Part V — Exploit deviations** (the crush layer vs humans: the existing 4-box reads).
Final validation table printed in the doc: Slumbot number, LBR numbers, sim matrix (all table
sizes × cash/tourney), each with CI.

---

## Effort + division of labor

Total ≈ **14–24 working sessions**. Fastest-path choices baked in: LBR before content (kills
the noise bottleneck), preflop before postflop (reused everywhere, biggest EV), HU slice before
breadth (only externally-refereed segment), button-relative indexing (collapses 8 table sizes
into one table + a rule).

- **Claude does:** LBR exploiter, engine N-seat extension, range encoding, aggregation scripts,
  patch-remeasure loops, sims, Slumbot batches, document assembly.
- **User does:** TexasSolver GUI driving (or approves scripting the console build), sourcing
  chart access where needed (GTO Wizard free tier login), optional HRC trial, and the judgment
  calls (which leaks are worth document complexity — every patch makes the doc longer).

## Risk register
- **RTX 5070 vs TexasSolver GPU** unverified → CPU build fallback (24 cores, fine for study-scale solves).
- **LBR is a lower bound** — a plateau doesn't prove unexploitability; Slumbot milestones keep us honest (HU only).
- **Chart licensing**: encode ranges for personal use; the published document paraphrases ranges rather than reproducing a vendor's charts verbatim.
- **Slumbot availability/ToU**: throttle batches, keep them milestone-only.
- **Scope creep**: the matrix is big; the phase exits are the guardrails — no phase starts until the previous exit is green.

## Current assets (already built this project)
`slumbot_hu.py` HU harness + v3/v4 strategy (~−38 vs Slumbot) · `push_fold.py` real Nash push/fold
· validated 6-max cash + tournament engines and fields (`engine.py`, `tourney_engine.py`,
`archetypes.py` incl. Nash-based `gto` bot) · tagmem/tagmemt baselines + SIM_RESULTS.md ·
GTO_STUDY_PLAN.md (the theory you'll need to *use* the document well).
