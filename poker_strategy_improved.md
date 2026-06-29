# Improved Strategy (v1.0) — fixes layered on the baseline

Builds on `poker_strategy_spec.md` (the BASELINE: your value-threshold strategy + the data-
corrected estimates we validated). This doc adds the pieces the simulations showed you're
missing. The baseline's POSTFLOP hand-reading (made-hand caps, straight-by-street -10/-5/0,
4-flush/4-straight no-commit, monotone -15, overcard rules) is UNCHANGED and carries over — the
changes here are about PREFLOP, POSITION, and AGGRESSION, which is where the leaks were.

## Where the baseline falls short (measured, not asserted)
- CASH: ~breakeven vs a realistic table. Biggest cost = folding ~83% of hands and over-folding
  the big blind (the "blind bleed"). No position, no stealing, no fold equity -> readable and
  leaves uncontested-pot money on the table.
- TOURNAMENTS: ROI-negative in every field; ~90-96% of busts are "blinded out" (ground down,
  not stacked off). No push/fold gear, can't convert chip leads, no ICM awareness.

---

## PART A — CASH improvements

A1. POSITION (the single biggest fix). Stop playing one range from every seat:
    - UTG / early: tighten BELOW the baseline (premiums + strong broadways/pairs only).
    - Button / CO / SB, folded to you: widen a LOT — open ~top 35-45% to steal the blinds.
    - Net effect: you fold less OVERALL because you steal more in position. This directly
      attacks the blind-bleed, your biggest cash leak.

A2. DEFEND THE BIG BLIND wider. You've already posted and you close the action, so you're getting
    a price — folding 83% of your BB is a leak. Vs a single raise, defend with any pair, any
    suited broadway/ace, suited connectors, and the better offsuit broadways — far wider than the
    16.6% entry bar.

A3. ADD FOLD EQUITY (you currently win almost nothing without showdown):
    - C-bet ~half pot on most flops when you were the preflop raiser (you have range advantage).
    - Semi-bluff your strong draws (flush / open-ender) — value + fold equity in one bet.
    - Keep the rare-bluff-and-show advertising — it makes your value bets get paid off later.

A4. THE RAISE-PENALTY IS A READ-BASED SWITCH, not a universal rule. The sim measured it at +25bb
    vs passive/honest players and -18bb vs aggressive bluffers:
    - ON vs nits / stations / fish / "only-bets-when-strong" types -> fold to their aggression.
    - OFF vs LAGs / bluffers -> call and re-raise them; do NOT fold to bet size.

A5. GAME SELECTION. Your edge is value vs players who pay off. SEEK passive/loose tables; AVOID
    tables full of aggressive regs. The identical strategy is +EV at one table, breakeven at
    another — table choice is part of the strategy.

A6. Keep ALL baseline postflop reads unchanged (caps, straight -10/-5/0 by street, 4-flush /
    4-straight no-commit, monotone -15, overcard rules). Those are validated; don't touch them.

---

## PART B — TOURNAMENT gears (proven to flip ROI positive)

Switch gears by EFFECTIVE STACK = your chips / the CURRENT big blind:

B1. SHORT (< ~12bb): PUSH OR FOLD. No limping, no min-raising. Shove ~top 20% first-in (MUCH wider
    in late position, 3-handed, or heads-up); call someone else's shove only with a tighter
    ~top 10-15%.

B2. MEDIUM (12-25bb): RAISE OR FOLD. Open to steal in late position; facing a raise, 3-bet SHOVE
    your strong hands or fold — no flat-calling out of position when this shallow.

B3. DEEP (> 25bb, usually early levels): your baseline cash range + WIDER late-position steals
    (button ~top 42%, CO ~top 30%, SB ~top 38%).

B4. ATTACK PASSIVE PLAYERS relentlessly — the tighter they fold, the more you steal. This is where
    the +ROI comes from (sim: you won 60-94% of tournaments vs tight fields by out-aggressing
    them; weaker vs stations/LAGs who don't fold).

B5. ICM / BUBBLE awareness (near the money — e.g. 3 left, top-2 paid): TIGHTEN your all-in CALLS
    (a chip-neutral call near a pay jump is a real-money LOSS), but keep the PRESSURE on (shove on
    opponents who must fold to survive). Don't flip for your tournament life on the bubble.

B6. The measured result: these gears took the strategy from ROI-negative everywhere to ROI-
    positive everywhere, fixing BOTH diagnosed failures — blinded-out% dropped ~90% -> ~33%, and
    average finish when chip-leader went from ~4.2 (bled the lead) to ~2.1 (closed it out).
    Magnitudes are optimistic (bots don't adapt to relentless aggression) but the direction is
    robust poker theory.

---

## One-line summary
- CASH: same tight value core, but PLAY POSITION, DEFEND YOUR BLIND, STEAL LATE, add c-bets and
  semi-bluffs — and pick passive tables.
- TOURNAMENT: PUSH/FOLD when short, RAISE-OR-FOLD when medium, STEAL when deep, ATTACK passive
  players, and play ICM-careful on the bubble.

(In the simulator: baseline = hero "v3"; cash improvements A1-A3 (position, BB defense, c-bets) +
A4 (read-based raise penalty) = hero "cash2"; tournament gears = hero "tourney". MEASURED at 120k
hands: cash2 lifts the MIXED-table winrate from ~+2 (v3) to +20.6 bb/100 -- crushing passive/loose
players (station +50, fish +57, lag +29) where the edge lives, while still losing modestly to
disciplined regs (nit -10, tag -13, hard for any heuristic). A5 game selection isn't codeable but
the per-opponent split shows why it matters: seek loose/passive tables. Both improvement sets
(cash AND tournament) are now coded and PROVEN in sim -- each flips a breakeven/losing strategy
into a clear winner.)
