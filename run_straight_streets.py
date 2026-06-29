#!/usr/bin/env python3
"""Does the flat -10% straight penalty hold on TURN/RIVER coordinated boards (not
just flops)? And is a real 4-to-a-straight board meaningfully worse (justifying a
separate no-commit rule)? vs a random hand."""
import random
from poker_sim import parse_hand, parse_board, equity
ITERS = 200000
def eq(hand, board, seed=5):
    return equity([parse_hand(hand)], opponents=1, board=parse_board(board),
                  iters=ITERS, rng=random.Random(seed))[0] * 100

print("=== Coordinated (Q-J-T + bricks, 3-connected) vs DRY, by street ===")
rows = [
    ("AA overpair  TURN ", "AcAd", "QhJcTd4s",   "Kh8c4d2s"),
    ("AA overpair  RIVER", "AcAd", "QhJcTd4s2c", "Kh8c4d2s6h"),
    ("TT set       TURN ", "TcTs", "QhJcTd4s",   "Td5h2cKd"),
    ("TT set       RIVER", "TcTs", "QhJcTd4s2c", "Td5h2cKd7s"),
]
drops = []
for lab, h, cb, db in rows:
    c = eq(h, cb); d = eq(h, db); drop = d - c; drops.append(drop)
    print(f"  {lab}: coord {c:5.1f}%  dry {d:5.1f}%  drop {drop:+5.1f}")
print(f"  --> avg drop {sum(drops)/len(drops):+.1f}%  (range {min(drops):+.1f} to {max(drops):+.1f})")

print("\n=== Real 4-TO-A-STRAIGHT board (Q-J-T-9) -- should be much worse than the coord -10% ===")
for lab, h in [("AA overpair", "AcAd"), ("TT set", "TcTs")]:
    coord = eq(h, "QhJcTd4s")          # 3-connected (the -10% case)
    four  = eq(h, "QhJcTd9s")          # 4-to-a-straight (the no-commit case)
    print(f"  {lab}: 3-connected {coord:5.1f}%  ->  4-to-straight {four:5.1f}%  ({four-coord:+.1f})")
