# Hero Strategy Spec ("The System") — v0.3  [BASELINE]

This is the BASELINE: the strategy you gave me, plus the data-corrected estimates we validated
(sim hero "v3"). It is a disciplined ~breakeven cash strategy and a structurally-losing
tournament strategy. The recommended IMPROVEMENTS that fix its leaks live in
`poker_strategy_improved.md` (position, blind defense, fold equity, and the tournament push/fold
gears). Keep this doc as the reference for the value core + postflop reads.

Format: deep-stack cash (primary), tournaments later. Bankroll = 20-40 buy-ins; OK with
table ruin + rebuy. Kelly is a guideline; deviate on live reads/exploits.

v0.3 changes (all data-confirmed, vs a RANDOM hand = the user's framework):
- two pair / trips / sets are UNAFFECTED by overcards (~93% vs random). Overcard penalty
  applies to ONE PAIR only.
- monotone flop penalty is -15% (uniform across hand types; was -10%).
- straight caps (pair 70 / two-pair-trips 80) CONFIRMED on one-gap boards; full 4-connect
  board = no bet (check/fold).
- set/two-pair on a 4-flush board cap at 60%.
- removed pot-odds draw-calling; if not a value bet, CHECK (optional: peel one <=1/4-pot bet
  with a big draw).
- cheater opponent no longer sees cards (toughest opponent = a strong, non-cheating reg).

## 1. Hand-strength metric & entry
- WR = equity vs ONE random hand. Anchors (~60% line, = the entry bar): QJs, KTo, K9s, A8o,
  A6s, 55. Play these AND anything stronger -> the top ~16.6% of hands (1 in 6).
- Ladder: pairs +3%/level off 55=60; suited kicker +1%/rank off K9s=60. POSITION-INDEPENDENT.

## 2. Preflop sizing & re-raises
- fold_target% = 2.5*(WR-50); adj_WR = WR - 0.2*fold_target; bet_frac = max(0, 2*adj_WR-1) of
  start-of-hand stack. (60->bet 10%; 70->20%; etc. An x% bet folds 2.5x% of villains.)
- Facing a raise: re-evaluate at the new commitment; fold if the hand no longer clears the bar
  vs the (tightened) raising range. ~90% hands are OK stacking off / all-in.  [see LEAKS]

## 3. Multiway
- Compute as heads-up; the rising pot keeps it +EV so you still bet (edge thins multiway).

## 4. Postflop made-hand base WR (hero estimate)
- No pair: not a value bet -> check (see 6).
- One pair (pocket or hole card paired to board): pair ladder, assume good kicker.
- Two pair / trips / set: ~90%.
- Straight / flush+: ~95% (unless board paired or 4-flush).

## 5. Postflop penalties (data-confirmed)
- Overcards: -5% per board card higher than your pair -- ONE PAIR ONLY. Two-pair/trips/sets
  take NO overcard penalty (confirmed ~93% vs random with two overcards).
- Monotone FLOP (3 suited, 2 to come): -15% to ANY hand (uniform; confirmed avg -14).
- Completed 3-flush board (3 of a suit, 4-5 cards): -5% (confirmed).
- 4-flush board (you hold none): one pair -> <50% (fold); two-pair/set -> cap 60%; holding a
  card of the suit (blocker) bumps you up. (Confirmed: 1pair ~40, set/2p ~60.)
- Straight danger, COORDINATED board (3+ ranks within a 5-window, e.g. J-9-8 or Q-J-T): the
  penalty DECAYS by street as the draws die -- FLOP -10%, TURN -5%, RIVER ~0, to ANY hand.
  (Confirmed vs random: flop drop ~10% (uniform across overpair/top-pair/two-pair/set), turn ~6%,
  river ~3%. Apply to your honest read.)
- 4-TO-A-STRAIGHT on board (4 ranks in a 5-window, any street -- e.g. Q-J-T-9): SEVERE, ~-20% vs
  random -> cap non-nut hands at ~55% AND don't commit (fold to a raise/big bet; see no-commit
  rule above). This is your original "board one card from a MADE straight" case.
- NO-COMMIT RULE (4-flush OR 4-to-a-straight board): never put your STACK in (no all-in
  bet/call/raise) unless you actually hold the straight/flush/full-house+. You may value-bet
  SMALL (a set is ~60% vs a checked-down field) but FOLD to a raise or a big bet -- the money on
  those boards has the nuts (set/two-pair is ~20% vs a big bet). Coded in hero.py (_committal_danger).
- BB checked a sub-60 hand then hit: -5% (psychology hedge).

## 6. Decision rule (each street)
1. adj_WR = base - penalties.
2. adj_WR >= 55% -> BET or CALL, sized by the SECTION-2 engine. (Quirk, your rule: a 90%+ hand is
   sized as if it were ~80%, so a monster doesn't over-bet itself and only get called by better.)
   This includes
   CONTINUING a marginal made hand that is still ~55% after penalties, as long as you read the
   calling range as keeping you there (a player-type/feel judgment -- hard to fully code).
3. Else CHECK. NO draw chasing (you don't peel on pot odds).
4. Fold to a bet when adj_WR < 55%.
- Sets are valued at 85% base (your call). Strong made hands (sets/overpairs/two pair) WILL put
  the stack in when raised on a SAFE board -- but NOT on a 4-flush / 4-straight / fully-connected
  board (see the NO-COMMIT rule in section 5).

## 7. Aggression / bluffing
- Rare, SMALL bluff when opponents look weak (checked to in position, dry board), then SHOW it
  at showdown to advertise. Low frequency (~5-8%).
- 3-bet/4-bet wars: under the "~90% hands can go all-in" rule.

## 8. KNOWN LEAKS from the cash sim (to fix in hero v2 and quantify)
- bet_then_faced_raise: ~-40bb/occurrence. "~90% hands stack off" + overconfident estimates
  ship the stack when raised. FIX: into a raise, continue/stack off only with a hand that
  beats a real RAISING range on THIS board (near-nuts), not any 90%-preflop-equity hand.
- set/two-pair on 4-flush or full-connect boards: don't stack off (cap 60 / check-fold).
- one pair on overcard boards: fine vs random for showdown, but a bet only gets called by
  better -> don't value-bet it; check it down.
- blind bleed: position-independent top-16.6% over-folds the BB (a cash leak; tournament: worse).

## 9. Simulation setup (cash)
- 6-max, 100bb equal stacks reset each hand (no side pots), blinds 0.5/1.0.
- Opponents: calling_station, nit, tag, lag, fish, and a strong non-cheating "computer" (solid
  balanced reg). NO card-peeking opponent.
- Report bb/100 +/- 95% CI per table + leak buckets. Compare hero v1 (this spec as-is) vs
  hero v2 (with the section-8 fixes) to price each fix.
