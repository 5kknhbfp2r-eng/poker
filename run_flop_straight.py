#!/usr/bin/env python3
"""Is a straight-y FLOP a flat -X% to all hands, or ceiling-like (caps)?
Measure each made-hand type on a one-gap flop vs a matched DRY flop, vs random.
penalty = dry - coord. Uniform penalty -> flat rule; varying -> caps."""
import random
from poker_sim import parse_hand, parse_board, equity
ITERS = 200000
def eq(hand, board, seed=5):
    return equity([parse_hand(hand)], opponents=1, board=parse_board(board),
                  iters=ITERS, rng=random.Random(seed))[0] * 100

cases = [
    # (label, hand, coord_flop(J-9-8 one-gap), dry_flop matched)
    ("overpair AA",   "AcAd", "Jh9c8d", "Kh7c2d"),
    ("top pair (KJ)", "KdJc", "Jh9c8d", "Jh5c2d"),
    ("two pair 98",   "9s8h", "Jh9c8d", "9c8d3s"),   # dry: 9-8-3 (not flagged one-gap)
    ("set of 8s",     "8c8s", "Jh9c8d", "Kh8d2c"),
]
print(f"{'hand':14s} {'coord(J-9-8)':>12s} {'dry':>8s} {'drop':>7s}")
drops = []
for lab, h, cb, db in cases:
    c = eq(h, cb); d = eq(h, db); drop = d - c
    drops.append(drop)
    print(f"{lab:14s} {c:11.1f}% {d:7.1f}% {drop:+6.1f}")
print(f"\naverage drop: {sum(drops)/len(drops):+.1f}%   range {min(drops):+.1f} to {max(drops):+.1f}")
print("uniform drop -> a flat penalty is fine; spread-out drop -> caps fit better.")
