# Crush Strategy (v2.0) — the opponent-adaptive "exploit" layer

Builds on the improved strategy (cash2 / tourney). The one idea: NO fixed strategy can crush a
MIXED field, because opponent types want opposite things from you (a station wants you to value-
bet-and-never-bluff; a nit wants you to steal-but-never-barrel). So you READ each player and
exploit the type. The memorizable part is the read grid; the bot proves it by tracking each
opponent live (looseness + aggression) and applying the matching exploit.

## The read — two axes, four boxes
Tag every opponent by how OFTEN they play (loose/tight) and whether they BET or CALL
(aggressive/passive):

                 PASSIVE (calls/checks)            AGGRESSIVE (bets/raises)
  LOOSE   Station / Fish                       LAG
          -> VALUE-BET BIG, NEVER BLUFF        -> CALL DOWN LIGHT, trap, 3-bet for value
  TIGHT   Nit                                  TAG / reg
          -> STEAL preflop + one c-bet,        -> play STRAIGHT, minimal bluffs
             then FOLD when they fight back       (or find a softer seat)

## Cash exploits (measured)
- LOOSE-PASSIVE (station/fish): size value bets UP, bet thin, NEVER bluff. They pay and don't
  fold -- your biggest profit source.
- TIGHT-PASSIVE (nit): steal blinds, c-bet once, but GIVE UP when they continue (they only have
  it); tighten your defense vs their raises. Stop paying them off.
- LOOSE-AGGRESSIVE (lag): call down LIGHTER, don't fold to bluffs, value 3-bet.
- TIGHT-AGGRESSIVE (tag) / reg: straightforward value, no fancy bluffs -- there's no exploit
  against balanced play, so this is where GAME SELECTION earns its keep.

## Tournament note
The push/fold + steal gears ("tourney") ALREADY crush. Adding opponent-adaptation ("crushT")
tested as a statistical TIE -- tournament EV lives in the gears, not in reads. The reads that help
at all: shove WIDER vs folders / TIGHTER vs callers, and pressure mid-stacks near the bubble (they
fold to survive). Otherwise the gears ARE the crush version.

## Measured results (sim, verified; self-tests pass, classifier correct)
- CASH, mixed table (bb/100): baseline v3 +6  ->  improved cash2 +23  ->  crush +48.
  Adapting roughly DOUBLES the improved winrate -- crushing the exploitable boxes and no longer
  bleeding to nits/tags.
- TOURNAMENT, mixed (ROI): v3 -0.59  ->  tourney +0.715  ~=  crushT +0.701 (gears do the work).

## Honest caveats
- Magnitudes vs the sim's FIXED bots are OPTIMISTIC -- real players adapt back, which collapses
  static exploits. The DIRECTION (adapt > fixed in cash, especially vs loose-passive) is the point.
- NO edge vs a balanced reg/solver (crush TIES cash2 vs the "computer") -- correct and expected.
- A homogeneous table of LAGs is the one spot crush underperformed cash2 (the "call lighter vs
  loose raisers" rule backfires when five aggressive players gang up). Reads can backfire if you
  misread -- only deviate with a real read; default to the solid baseline.
- Game selection is part of the strategy: seek loose/passive opponents; avoid reg-heavy tables.

(Sim versions: crush = cash adaptive; crushT = tournament adaptive. Opponent model in hero.py:
per-seat looseness = pf-vpip/pf-opportunities, aggression = bets/(bets+calls), + a fold-rate tell
to split nits from tags; classify after >=8 preflop samples, else play the baseline line.)
