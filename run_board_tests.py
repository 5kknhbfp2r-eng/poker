#!/usr/bin/env python3
"""Test the postflop DANGER rules with data: flush penalties, straight caps,
two-pair overcards. We report a made hand's equity on a SCARY board vs a SAFE
control board (same ranks, different suits/texture) so the penalty = the delta.
Shown vs a random hand AND vs a realistic wide continuing range (top 50%)."""
import random
from poker_sim import parse_hand, parse_board, equity, build_top_range

ITERS = 150000
def R(s=7): return random.Random(s)

def eq(hand, board, opp_range=None, opp=1, seed=7):
    h = parse_hand(hand); b = parse_board(board)
    used = set(h) | set(b)
    rng = [c for c in (opp_range or []) if c[0] not in used and c[1] not in used] or None
    return equity([h], opponents=opp, board=b, iters=ITERS, rng=R(seed), opp_range=rng)[0]*100

top50, _ = build_top_range(50)
top25, _ = build_top_range(25)

def line(tag, hand, board, rng=None, rlab="random"):
    print(f"   {tag:34s} {hand} on {board:14s}  vs {rlab:7s}: {eq(hand, board, rng):5.1f}%")

print("Building ranking..."); _ = build_top_range(50)

print("\n" + "="*72)
print("FLUSH RULE TESTS  (hero holds NO card of the flush suit)")
print("="*72)
print(" -- Overpair KcKd, MONOTONE FLOP (3 suited, 2 to come). Claim: -10% --")
line("control rainbow flop", "KcKd", "7h9d2s", None, "random")
line("monotone hearts flop", "KcKd", "7h9h2h", None, "random")
line("control rainbow flop", "KcKd", "7h9d2s", top50, "top50%")
line("monotone hearts flop", "KcKd", "7h9h2h", top50, "top50%")

print("\n -- Overpair KcKd, 3-of-a-suit across FULL 5-card board. Claim: -5% --")
line("control (<=2 suited) board", "KcKd", "7h9d2sTd3c", None, "random")
line("three-heart board        ", "KcKd", "7h9h2sTd3c", None, "random")
line("control (<=2 suited) board", "KcKd", "7h9d2sTd3c", top50, "top50%")
line("three-heart board        ", "KcKd", "7h9h2sTd3c", top50, "top50%")

print("\n -- 4-FLUSH BOARD (4 hearts). Claim: every hand <50% unless full house --")
line("set of 7s, 4-flush board ", "7c7s", "7hKh9h2h", None, "random")
line("set of 7s, 4-flush board ", "7c7s", "7hKh9h2h", top50, "top50%")
line("two pair AK, 4-flush board", "AcKc", "AhKh9h2h", None, "random")
line("set + Ah BLOCKER         ", "7c7h", "7sKh9h2h", None, "random")  # holds the Ah? no, holds 7h
line("flush w/ low heart (7h)  ", "7h6c", "AhKh9h2h", None, "random")

print("\n" + "="*72)
print("STRAIGHT CAP TESTS  (board one card from a straight)")
print("="*72)
print(" Claim: pair capped ~70%, two-pair/trips capped ~80%")
line("overpair KK on 4-straight", "KcKd", "QcJdTh", None, "random")
line("overpair KK on 4-straight", "KcKd", "QcJdTh", top25, "top25%")
line("two pair QJ on 4-straight", "QcJs", "QdJhTh9c", None, "random")  # QJ two pair, board QJT9 = 4 to straight
line("two pair QJ on 4-straight", "QcJs", "QdJhTh9c", top25, "top25%")
line("set of 8s on 4-straight  ", "8c8d", "9hTs6c7d", None, "random")  # board 9 T 6 7 -> needs 8 for straight; hero has set 8s
line("set of 8s on 4-straight  ", "8c8d", "9hTs6c7d", top25, "top25%")

print("\n" + "="*72)
print("TWO-PAIR OVERCARD TEST  (does two pair lose value to overcards?)")
print("="*72)
print(" Hero 9c8d = bottom two pair on a 9-8 board; add overcards.")
line("two pair, NO overcard    ", "9c8d", "9h8s2c", top25, "top25%")
line("two pair, ONE overcard(A)", "9c8d", "9h8sAc", top25, "top25%")
line("two pair, TWO overcards  ", "9c8d", "9h8sAcKd", top25, "top25%")
line("two pair, NO overcard    ", "9c8d", "9h8s2c", top50, "top50%")
line("two pair, TWO overcards  ", "9c8d", "9h8sAcKd", top50, "top50%")
print("\nDONE.")
