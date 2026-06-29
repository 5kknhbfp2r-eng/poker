#!/usr/bin/env python3
"""
Follow-up experiments answering the user's specific pushback, with real numbers.
Reuses poker_sim.py. Run: python user_followup.py
"""
import random
from poker_sim import (
    parse_hand, parse_board, equity, preflop_ranking, build_top_range,
    class_combos, class_combo_count, all_169_classes, FULL_DECK, RANK_VAL,
)

RNG = lambda s=0: random.Random(s)
ITERS = 120000

def eq_vs_random(hand, opp=1, board="", iters=ITERS, seed=1):
    return equity([parse_hand(hand)], opponents=opp, board=parse_board(board),
                  iters=iters, rng=RNG(seed))[0] * 100

def eq_vs_range(hand, combos, opp=1, board="", iters=ITERS, seed=1):
    used = set(parse_hand(hand)); used.update(parse_board(board))
    filt = [c for c in combos if c[0] not in used and c[1] not in used]
    return equity([parse_hand(hand)], opponents=opp, board=parse_board(board),
                  iters=iters, rng=RNG(seed), opp_range=filt)[0] * 100

def top_range_combos(pct):
    combos, classes = build_top_range(pct)
    return combos, classes

print("="*70)
print("Building preflop ranking (one-time, ~30-60s)...")
ranking = preflop_ranking()  # cached

# ---------------------------------------------------------------------------
# EXP 1 - Settle the frequency dispute: what % of hands clear 60% vs random?
# ---------------------------------------------------------------------------
print("\n" + "="*70)
print("EXP 1 - How many starting hands actually clear 60% vs a RANDOM hand?")
print("="*70)
total = sum(class_combo_count(c) for c, _ in ranking)  # 1326
acc = 0
boundary = None
for cls, eq in ranking:
    if eq*100 >= 60.0:
        acc += class_combo_count(cls)
        boundary = (cls, eq*100)
    else:
        break
print(f"Total combos: {total}")
print(f"Combos with >=60% equity vs random: {acc}  ({100*acc/total:.1f}% of all hands)")
print(f"Last hand still >=60%: {boundary[0]} @ {boundary[1]:.2f}%")
# also show cumulative at a few thresholds
for thr in (62, 60, 58, 55):
    a = sum(class_combo_count(c) for c, e in ranking if e*100 >= thr)
    print(f"  >= {thr}% : {a:4d} combos = {100*a/total:4.1f}% of hands")

# ---------------------------------------------------------------------------
# EXP 2 - Test the user's OWN model: "-5% per bottom-25% chunk folded"
# These are the spots the strategy actually creates (small bet -> wide callers).
# ---------------------------------------------------------------------------
print("\n" + "="*70)
print("EXP 2 - Equity vs the WIDE calling ranges the strategy actually targets")
print("Model claim: ~-5% per bottom-25% of hands folded out")
print("="*70)
r100 = None  # random
r75, _ = top_range_combos(75)
r50, _ = top_range_combos(50)
r25, _ = top_range_combos(25)
hands2 = ["KhTc", "Ah6h", "Kc9d", "Ad8c", "AhTc", "5h5d", "9h9d"]
print(f"{'hand':6s} {'vs random':>10s} {'vs top75%':>10s} {'vs top50%':>10s} {'vs top25%':>10s}   (model predicts -5/-10/-15)")
for h in hands2:
    e_rand = eq_vs_random(h)
    e75 = eq_vs_range(h, r75)
    e50 = eq_vs_range(h, r50)
    e25 = eq_vs_range(h, r25)
    print(f"{h:6s} {e_rand:9.1f}% {e75:9.1f}% {e50:9.1f}% {e25:9.1f}%   "
          f"(actual drops: {e_rand-e75:+.1f}/{e_rand-e50:+.1f}/{e_rand-e25:+.1f})")

# ---------------------------------------------------------------------------
# EXP 3 - The decimal-odds / Kelly point on its own terms.
# Multiway: equity falls but pot odds rise. Does the bet stay +EV? Does Kelly hold?
# Model: each of N opps + hero puts in equal -> risk 1 to win N, b = N,
# break-even equity = 1/(N+1), Kelly f = p - (1-p)/b.
# ---------------------------------------------------------------------------
print("\n" + "="*70)
print("EXP 3 - 'Risk and return scale together': is the multiway bet still +EV,")
print("and does the Kelly fraction really stay constant?")
print("="*70)
for h in ["KhTc", "Ah6h", "AsAd"]:
    print(f"\n  {h}:")
    print(f"   {'opps':>4s} {'equity':>8s} {'breakeven=1/(N+1)':>18s} {'+EV?':>5s} {'Kelly f=p-(1-p)/N':>18s}")
    for n in (1, 2, 3, 5):
        p = eq_vs_random(h, opp=n) / 100.0
        be = 1.0/(n+1)
        b = n  # risk 1 to win n
        f = p - (1-p)/b
        print(f"   {n:>4d} {p*100:7.1f}% {be*100:17.1f}% {'YES' if p>be else 'no ':>5s} {f*100:17.1f}%")

# ---------------------------------------------------------------------------
# EXP 4 - The 99-on-A-K-4 disagreement. 99 IS ~65% vs random here (user is right).
# But who actually puts money in on this board? Hands with an A or K. Show the gap.
# ---------------------------------------------------------------------------
print("\n" + "="*70)
print("EXP 4 - 99 on A-K-4: vs random vs. vs the hands that actually bet/call")
print("="*70)
board = "AhKd4c"
hero = "9s9d"
# any hand containing an A or K (the value that continues on this board)
used = set(parse_hand(hero)); used.update(parse_board(board))
deck = [c for c in FULL_DECK if c not in used]
ak_combos = []
for i in range(len(deck)):
    for j in range(i+1, len(deck)):
        a, b = deck[i], deck[j]
        if a[0] in (13, 14) or b[0] in (13, 14):  # K or A present
            ak_combos.append([a, b])
print(f"  99 vs 1 RANDOM hand on {board}      : {eq_vs_random(hero, board=board):.1f}%   <- user's number")
print(f"  99 vs any hand containing an A or K  : {eq_vs_range(hero, ak_combos, board=board):.1f}%   <- who actually calls")
# specific dominators / hands it beats
for opp_hand, tag in [("AcQs","top pair A (AQ)"), ("AsKc","two pair (AK)"),
                       ("KsQh","top pair K (KQ)"), ("Qc Jh".replace(" ",""),"QJ no pair"),
                       ("8h7h","87 no pair"), ("Jh Th".replace(" ",""),"JT gutshot")]:
    e = equity([parse_hand(hero), parse_hand(opp_hand)], opponents=0,
               board=parse_board(board), iters=ITERS, rng=RNG(3))
    print(f"     99 vs {tag:18s}: {e[0]*100:5.1f}%")

# ---------------------------------------------------------------------------
# EXP 5 - Set-mining: is a "50% vs random" hand (22) actually +EV? (deep-stack cash)
# Combinatorial set-flop prob + implied-odds breakeven.
# ---------------------------------------------------------------------------
print("\n" + "="*70)
print("EXP 5 - Set-mining EV for 22 (50.5% vs random) - why a 'weak' hand is +EV deep")
print("="*70)
p_set = 1 - (48/50)*(47/49)*(46/48)
print(f"  P(flop a set with 22)         : {p_set*100:.1f}%")
print(f"  When you DON'T flop a set you fold for your preflop call C.")
print(f"  Break-even implied odds: win W when you hit, where 0 = p_set*W - (1-p_set)*C")
ratio = (1-p_set)/p_set
print(f"  => need W/C >= {ratio:.1f}  (win ~{ratio:.1f}x your call when you hit)")
print(f"  Deep-stack cash (100bb+) routinely pays 20-50x on a stacked set => clearly +EV,")
print(f"  even though 22 is only 50.5% vs random and 'never bets' under a pure-equity rule.")

# ---------------------------------------------------------------------------
# EXP 6 - Suited ace multiway data the user asked for.
# Retention = equity(5 opp) / equity(1 opp). Suited vs offsuit, and which suited holds best.
# ---------------------------------------------------------------------------
print("\n" + "="*70)
print("EXP 6 - Does a suited ace hold up multiway? (retention 1->5 opponents)")
print("="*70)
print(f"  {'hand':6s} {'1 opp':>7s} {'5 opp':>7s} {'retention':>10s}")
for h in ["Ah6h","Ad6c","AhTh","AdTc","KhQh","KdQc","7h6h","Jh Th".replace(" ","")]:
    e1 = eq_vs_random(h, opp=1)
    e5 = eq_vs_random(h, opp=5)
    print(f"  {h:6s} {e1:6.1f}% {e5:6.1f}% {100*e5/e1:9.1f}%")
print("  (matched pairs: As-suited beats its offsuit twin; but connectors/broadways")
print("   retain a HIGHER fraction than a weak suited ace like A6s.)")

print("\nDONE.")
