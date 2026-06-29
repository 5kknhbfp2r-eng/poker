#!/usr/bin/env python3
"""Corrected board-danger tests (fixing 3-heart board + clean set on straight board)."""
import random
from poker_sim import parse_hand, parse_board, equity, build_top_range
ITERS = 150000
def R(s=7): return random.Random(s)
def eq(hand, board, opp_range=None, opp=1, seed=7):
    h = parse_hand(hand); b = parse_board(board); used = set(h) | set(b)
    rng = [c for c in (opp_range or []) if c[0] not in used and c[1] not in used] or None
    return equity([h], opponents=opp, board=b, iters=ITERS, rng=R(seed), opp_range=rng)[0]*100
print("Building ranking...")
top50, _ = build_top_range(50); top25, _ = build_top_range(25)
def L(tag, hand, board, rng, rlab):
    print(f"   {tag:32s} {hand} on {board:12s} vs {rlab:7s}: {eq(hand,board,rng):5.1f}%")

print("\n== 3 hearts on a COMPLETE 5-card board (opp needs 2 hearts in hand). Claim -5% ==")
L("control 1-heart board", "KcKd", "7c9dThXX".replace("XX","2s")+"3c"[:0] or "7c9dTd2s3c", None, "random")
L("control board", "KcKd", "7c9dTd2s3c", None, "random")
L("THREE-heart board", "KcKd", "7h9hTh2s3c", None, "random")
L("control board", "KcKd", "7c9dTd2s3c", top50, "top50%")
L("THREE-heart board", "KcKd", "7h9hTh2s3c", top50, "top50%")

print("\n== ONE PAIR (overpair) on a 4-FLUSH board. Claim: <50% ==")
L("KK overpair, 4-flush board", "KcKd", "7h9h2hAh", None, "random")
L("KK overpair, 4-flush board", "KcKd", "7h9h2hAh", top50, "top50%")
L("weak pair (T9, pair 9s)   ", "Tc9d", "9h7h2hAh", None, "random")

print("\n== Clean SET on a 4-straight board (set card NOT part of straight). Claim trips ~80% ==")
L("set of 2s on 5-6-7-8 board", "2c2d", "5h6s7d8c", None, "random")
L("set of 2s on 5-6-7-8 board", "2c2d", "5h6s7d8c", top25, "top25%")
print("\nDONE.")
