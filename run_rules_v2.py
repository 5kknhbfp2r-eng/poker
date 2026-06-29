#!/usr/bin/env python3
"""Round 2 rule tests, on the USER'S framework (vs a random hand first):
  (A) two pair + overcards on a COMPLETE board, vs random AND vs a range
  (B) monotone flop: penalty across many hand types -> find a general rule
  (C) straight 'one-gap' boards (not full 4-connect)
"""
import random
from poker_sim import parse_hand, parse_board, equity, build_top_range
ITERS = 150000
def R(s=11): return random.Random(s)
def eq(hand, board, opp_range=None, opp=1, seed=11):
    h = parse_hand(hand); b = parse_board(board); used = set(h) | set(b)
    rng = [c for c in (opp_range or []) if c[0] not in used and c[1] not in used] or None
    return equity([h], opponents=opp, board=b, iters=ITERS, rng=R(seed), opp_range=rng)[0]*100
print("Building ranking..."); top25,_ = build_top_range(25)

print("\n" + "="*70)
print("(A) TWO PAIR + OVERCARDS on a COMPLETE 5-card board (no flush/straight)")
print("    Your claim: two pair is UNAFFECTED by overcards (~90%) vs random.")
print("="*70)
cases = [
    ("9c8d","9h8s2c3d5s","98 two pair, NO overcard"),
    ("9c8d","9h8sAc2d5s","98 two pair, ONE overcard (A)"),
    ("9c8d","9h8sAcKd2s","98 two pair, TWO overcards (A,K)"),
]
for hand, board, tag in cases:
    print(f"   {tag:34s} vs random : {eq(hand,board):5.1f}%   vs top25%: {eq(hand,board,top25):5.1f}%")

print("\n" + "="*70)
print("(B) MONOTONE FLOP penalty across hand types (vs random). Find a general rule.")
print("    penalty = control(rainbow) - monotone, same ranks.")
print("="*70)
mono = [
    ("AcAd","7h9h2h","7h9d2s","AA overpair"),
    ("KcKd","7h9h2h","7h9d2s","KK overpair"),
    ("QcQd","7h9h2h","7h9d2s","QQ overpair"),
    ("JcJd","7h9h2h","7h9d2s","JJ overpair"),
    ("AsKc","Kh9h2h","Kd9s2c","AK top pair K"),
    ("9c8d","9h8h2h","9s8c2d","98 two pair"),
    ("7c7d","7h9h2h","7s9d2c","77 set"),
]
penalties = []
for hand, mb, cb, tag in mono:
    c = eq(hand, cb); m = eq(hand, mb); pen = c - m; penalties.append(pen)
    print(f"   {tag:16s} control {c:5.1f}% -> monotone {m:5.1f}%   penalty {pen:+5.1f}")
avg = sum(penalties)/len(penalties)
print(f"   --> average monotone-flop penalty: {avg:+.1f}%  (range {min(penalties):+.1f} to {max(penalties):+.1f})")

print("\n" + "="*70)
print("(C) STRAIGHT 'one-gap' board J-9-8 (gap at T), not a full 4-connect.")
print("="*70)
gap = [
    ("AcAd","Jh9c8d","AA overpair"),
    ("Jc9d","Jh8c... ".strip()[:0] or "Js9h8d","J9 two pair"),  # hero Jc9d on Js9h8d -> two pair
    ("8c8s","Jh9c8d","88 set"),
]
for hand, board, tag in gap:
    print(f"   {tag:16s} on {board:8s} vs random : {eq(hand,board):5.1f}%   vs top25%: {eq(hand,board,top25):5.1f}%")
print("\nDONE.")
