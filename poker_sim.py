#!/usr/bin/env python3
"""
poker_sim.py - Dependency-free Monte Carlo Texas Hold'em equity engine.

Pure Python 3.10 standard library only (itertools, random, collections, sys, argparse).

Features:
  - Correct 7-card hand evaluator (best 5 of 7).
  - Equity of one or more specific hole-card hands vs each other and/or vs random
    opponents, with an optional community board, via Monte Carlo.
  - Opponent RANGES defined as "top X%" of starting hands, using a preflop
    hand-strength ranking derived from heads-up equity vs a random hand
    (all 169 starting-hand classes ranked by equity, "top X%" = strongest X%
    by COMBO count). See PREFLOP_RANK_ORDER / build_top_range().
  - Self-test mode (--selftest) against known benchmarks.

CLI examples:
  python poker_sim.py "AsKh" "QdQc" --board "2h7s9c" --iters 100000
  python poker_sim.py "Kd9c" --vs-range top20 --opponents 1 --iters 100000
  python poker_sim.py --selftest
"""

import sys
import random
import argparse
from itertools import combinations
from collections import Counter

# ---------------------------------------------------------------------------
# Card representation
# ---------------------------------------------------------------------------
RANKS = "23456789TJQKA"
SUITS = "cdhs"
RANK_VAL = {r: i for i, r in enumerate(RANKS, start=2)}  # 2..14

# A full 52-card deck as integer-encoded cards: index = rank_idx*4 + suit_idx
# but we keep cards as (rank_val, suit_idx) tuples for clarity; speed is fine.
FULL_DECK = [(RANK_VAL[r], s) for r in RANKS for s in range(4)]


def parse_card(c):
    """Parse a 2-char card string like 'As' -> (14, 3)."""
    c = c.strip()
    if len(c) != 2:
        raise ValueError(f"Bad card: {c!r}")
    r, s = c[0].upper(), c[1].lower()
    if r not in RANK_VAL or s not in SUITS:
        raise ValueError(f"Bad card: {c!r}")
    return (RANK_VAL[r], SUITS.index(s))


def parse_hand(h):
    """Parse a 4-char hand string like 'AsKh' -> [(14,3),(13,2)]."""
    h = h.strip()
    if len(h) != 4:
        raise ValueError(f"Bad hand: {h!r} (need 4 chars like 'AsKh')")
    return [parse_card(h[0:2]), parse_card(h[2:4])]


def parse_board(b):
    if not b:
        return []
    b = b.strip().replace(" ", "")
    if len(b) % 2 != 0:
        raise ValueError(f"Bad board: {b!r}")
    return [parse_card(b[i:i+2]) for i in range(0, len(b), 2)]


def card_str(card):
    r, s = card
    return RANKS[r - 2] + SUITS[s]


# ---------------------------------------------------------------------------
# 7-card hand evaluator (best 5 of 7).
# Returns a comparable tuple: (category, tiebreakers...). Higher = better.
# Categories: 8=straight flush, 7=quads, 6=full house, 5=flush,
#             4=straight, 3=trips, 2=two pair, 1=one pair, 0=high card
# ---------------------------------------------------------------------------
def eval7_slow(cards):
    """Reference evaluator (kept for validating the fast path via validate_eval()).
    Evaluate the best 5-card poker hand from 7 cards. cards: list of
    (rank_val, suit_idx). len 5..7 supported. Returns a tuple comparable by >.
    """
    ranks = [c[0] for c in cards]
    suits = [c[1] for c in cards]

    rank_counts = Counter(ranks)
    suit_counts = Counter(suits)

    # ---- Flush / straight-flush detection ----
    flush_suit = None
    for s, cnt in suit_counts.items():
        if cnt >= 5:
            flush_suit = s
            break

    if flush_suit is not None:
        flush_ranks = sorted((c[0] for c in cards if c[1] == flush_suit), reverse=True)
        sf_high = straight_high(flush_ranks)
        if sf_high is not None:
            return (8, sf_high)

    # ---- Count-based hand groups ----
    # Sort by (count, rank) descending so we get the strongest groups first.
    groups = sorted(rank_counts.items(), key=lambda kv: (kv[1], kv[0]), reverse=True)
    counts_sorted = [g[1] for g in groups]
    ranks_by_group = [g[0] for g in groups]

    # Four of a kind
    if counts_sorted[0] == 4:
        quad = ranks_by_group[0]
        kicker = max(r for r in ranks if r != quad)
        return (7, quad, kicker)

    # Full house (trips + a pair, or two trips)
    if counts_sorted[0] == 3:
        trips = ranks_by_group[0]
        # find best pair (or second trips used as pair)
        pair = None
        for r, cnt in groups[1:]:
            if cnt >= 2:
                pair = r
                break
        if pair is not None:
            return (6, trips, pair)

    # Flush (non-straight)
    if flush_suit is not None:
        flush_ranks = sorted((c[0] for c in cards if c[1] == flush_suit), reverse=True)
        return (5,) + tuple(flush_ranks[:5])

    # Straight
    sh = straight_high(sorted(set(ranks), reverse=True))
    if sh is not None:
        return (4, sh)

    # Three of a kind
    if counts_sorted[0] == 3:
        trips = ranks_by_group[0]
        kickers = sorted((r for r in ranks if r != trips), reverse=True)[:2]
        return (3, trips) + tuple(kickers)

    # Two pair / one pair
    if counts_sorted[0] == 2:
        pairs = [r for r, cnt in groups if cnt == 2]
        if len(pairs) >= 2:
            top2 = sorted(pairs, reverse=True)[:2]
            kicker = max(r for r in ranks if r not in top2)
            return (2, top2[0], top2[1], kicker)
        else:
            pair = pairs[0]
            kickers = sorted((r for r in ranks if r != pair), reverse=True)[:3]
            return (1, pair) + tuple(kickers)

    # High card
    return (0,) + tuple(sorted(ranks, reverse=True)[:5])


def straight_high(sorted_unique_desc):
    """Given rank values sorted descending (may contain dups; we de-dup),
    return the high card of the best straight, or None.
    Handles the wheel (A-2-3-4-5)."""
    rs = sorted(set(sorted_unique_desc), reverse=True)
    if len(rs) < 5:
        # could still be wheel if A present, handled below after expand
        pass
    # Add low-ace for wheel detection
    if 14 in rs:
        rs = rs + [1]
    # scan for 5 consecutive
    run = 1
    for i in range(1, len(rs)):
        if rs[i] == rs[i-1] - 1:
            run += 1
            if run >= 5:
                return rs[i] + 4
        else:
            run = 1
    return None


# ---------------------------------------------------------------------------
# Fast 7-card evaluator (bitmask-based). Order-isomorphic to eval7_slow (verified
# by validate_eval()). Returns a fixed-length tuple (cat, t1..t5) so [0] is still
# the hand category and comparison stays lexicographic, but it avoids Counter/
# sorted and is several times faster. eval7 is wired to this below.
# ---------------------------------------------------------------------------
_POPCOUNT = [bin(i).count("1") for i in range(1 << 15)]


def _straight_high_bits(mask):
    """Highest straight in a rank bitmask (bit index = rank value 2..14). Wheel-aware."""
    if mask & (1 << 14):
        mask |= (1 << 1)            # low ace for A-2-3-4-5
    for high in range(14, 4, -1):
        window = 0b11111 << (high - 4)
        if (mask & window) == window:
            return high
    return 0


def eval7_fast(cards):
    rank_cnt = [0] * 15
    suit_mask = [0, 0, 0, 0]
    rank_mask = 0
    for r, s in cards:
        rank_cnt[r] += 1
        suit_mask[s] |= (1 << r)
        rank_mask |= (1 << r)

    flush_suit = -1
    for s in range(4):
        if _POPCOUNT[suit_mask[s]] >= 5:
            flush_suit = s
            break

    if flush_suit >= 0:
        sf = _straight_high_bits(suit_mask[flush_suit])
        if sf:
            return (8, sf, 0, 0, 0, 0)

    quad = 0
    trips = []
    pairs = []
    for r in range(14, 1, -1):
        c = rank_cnt[r]
        if c == 4:
            quad = r
        elif c == 3:
            trips.append(r)
        elif c == 2:
            pairs.append(r)

    if quad:
        for r in range(14, 1, -1):
            if r != quad and rank_cnt[r]:
                return (7, quad, r, 0, 0, 0)
        return (7, quad, 0, 0, 0, 0)

    if trips:
        t = trips[0]
        pcand = trips[1] if len(trips) >= 2 else 0
        if pairs and pairs[0] > pcand:
            pcand = pairs[0]
        if pcand:
            return (6, t, pcand, 0, 0, 0)

    if flush_suit >= 0:
        fr = []
        m = suit_mask[flush_suit]
        for r in range(14, 1, -1):
            if m & (1 << r):
                fr.append(r)
                if len(fr) == 5:
                    break
        return (5, fr[0], fr[1], fr[2], fr[3], fr[4])

    sh = _straight_high_bits(rank_mask)
    if sh:
        return (4, sh, 0, 0, 0, 0)

    if trips:
        t = trips[0]
        ks = []
        for r in range(14, 1, -1):
            if r != t and rank_cnt[r]:
                ks.append(r)
                if len(ks) == 2:
                    break
        return (3, t, ks[0], ks[1], 0, 0)

    if len(pairs) >= 2:
        p1, p2 = pairs[0], pairs[1]
        for r in range(14, 1, -1):
            if r != p1 and r != p2 and rank_cnt[r]:
                return (2, p1, p2, r, 0, 0)
        return (2, p1, p2, 0, 0, 0)

    if len(pairs) == 1:
        p = pairs[0]
        ks = []
        for r in range(14, 1, -1):
            if r != p and rank_cnt[r]:
                ks.append(r)
                if len(ks) == 3:
                    break
        return (1, p, ks[0], ks[1], ks[2], 0)

    hc = []
    for r in range(14, 1, -1):
        if rank_cnt[r]:
            hc.append(r)
            if len(hc) == 5:
                break
    return (0, hc[0], hc[1], hc[2], hc[3], hc[4])


# Wire the fast evaluator in as the default; eval7_slow remains for validation.
eval7 = eval7_fast


# ---------------------------------------------------------------------------
# Preflop hand-strength ranking (all 169 classes by HU equity vs random).
# Computed once (cached) and used to build "top X%" ranges.
# ---------------------------------------------------------------------------
def all_169_classes():
    """Return list of 169 starting-hand class strings: 'AKs','AKo','TT', etc."""
    classes = []
    rorder = RANKS[::-1]  # 'AKQ...2'
    for i, hi in enumerate(rorder):
        for j, lo in enumerate(rorder):
            if i == j:
                classes.append(hi + lo)         # pair
            elif i < j:
                classes.append(hi + lo + "s")   # suited
            else:
                classes.append(lo + hi + "o")   # offsuit (hi is the higher index char)
    return classes


def class_combos(cls):
    """Expand a starting-hand class into concrete 2-card combos (list of [card,card])."""
    combos = []
    if len(cls) == 2:  # pair
        r = RANK_VAL[cls[0]]
        for s1, s2 in combinations(range(4), 2):
            combos.append([(r, s1), (r, s2)])
    else:
        r1 = RANK_VAL[cls[0]]
        r2 = RANK_VAL[cls[1]]
        suited = cls[2] == "s"
        if suited:
            for s in range(4):
                combos.append([(r1, s), (r2, s)])
        else:
            for s1 in range(4):
                for s2 in range(4):
                    if s1 != s2:
                        combos.append([(r1, s1), (r2, s2)])
    return combos


def class_combo_count(cls):
    if len(cls) == 2:
        return 6
    return 4 if cls[2] == "s" else 12


_PREFLOP_RANK_CACHE = None


def preflop_ranking(iters_per_class=20000, seed=12345):
    """Rank all 169 classes by heads-up equity vs a random hand (Monte Carlo).
    Cached. Returns list of (cls, equity) sorted strongest first."""
    global _PREFLOP_RANK_CACHE
    if _PREFLOP_RANK_CACHE is not None:
        return _PREFLOP_RANK_CACHE
    rng = random.Random(seed)
    results = []
    for cls in all_169_classes():
        combo = class_combos(cls)[0]  # representative combo (equity is symmetric over suits for HU vs random)
        eq = equity([combo], opponents=1, board=[], iters=iters_per_class, rng=rng)[0]
        results.append((cls, eq))
    results.sort(key=lambda x: x[1], reverse=True)
    _PREFLOP_RANK_CACHE = results
    return results


# Precomputed ranking order (by HU equity vs random) so ranges are deterministic
# and fast without recomputing. Generated by preflop_ranking(); see --dump-ranking.
# This is the standard ordering: pairs high, big aces, etc. We compute lazily,
# but also cache to a module-level constant after first build.

def build_top_range(pct, exclude_cards=None):
    """Return concrete combos for the top `pct` percent of starting hands by
    combo count, using preflop_ranking(). pct in (0,100].
    exclude_cards: set of cards to remove (e.g. hero's cards + board)."""
    ranking = preflop_ranking()
    total_combos = sum(class_combo_count(c) for c, _ in ranking)  # 1326
    target = total_combos * pct / 100.0
    chosen = []
    acc = 0
    for cls, _eq in ranking:
        if acc >= target:
            break
        chosen.append(cls)
        acc += class_combo_count(cls)
    # expand to combos, removing excluded cards
    exclude = exclude_cards or set()
    combos = []
    for cls in chosen:
        for combo in class_combos(cls):
            if combo[0] in exclude or combo[1] in exclude:
                continue
            combos.append(combo)
    return combos, chosen


# ---------------------------------------------------------------------------
# Monte Carlo equity
# ---------------------------------------------------------------------------
def equity(hero_hands, opponents=0, board=None, iters=100000, rng=None,
           opp_range=None):
    """
    Compute equity via Monte Carlo.

    hero_hands: list of hands, each a list of 2 cards (rank,suit). These are
                the KNOWN/specified hands that compete against each other AND
                against random/range opponents.
    opponents:  number of additional RANDOM opponents (each dealt 2 random cards).
    board:      list of community cards already on the board (0..5).
    iters:      Monte Carlo iterations.
    opp_range:  optional list of candidate combos for the RANDOM opponents
                (sampled uniformly, rejecting card conflicts). If None, fully random.

    Returns: list of equities (win + tie share) for each hero hand, as fractions.
    If there is exactly one hero hand and >=1 opponent, returns [equity_of_that_hand].
    """
    if rng is None:
        rng = random.Random()
    board = board or []

    n_hero = len(hero_hands)
    used = set()
    for h in hero_hands:
        for c in h:
            used.add(c)
    for c in board:
        used.add(c)

    # base deck minus known cards
    base_deck = [c for c in FULL_DECK if c not in used]

    need_board = 5 - len(board)
    wins = [0.0] * n_hero
    n_total_players = n_hero + opponents

    range_list = opp_range  # list of combos or None

    for _ in range(iters):
        # deal opponents (from range or random) + complete board, all from base_deck
        # We sample without replacement.
        if range_list is None:
            # need opponents*2 + need_board cards
            draw = rng.sample(base_deck, opponents * 2 + need_board)
            opp_hands = [draw[2*i:2*i+2] for i in range(opponents)]
            new_board = draw[opponents*2:]
        else:
            # sample each opponent from the range, rejecting conflicts
            local_used = set(used)
            opp_hands = []
            ok = True
            for _o in range(opponents):
                attempts = 0
                chosen = None
                while attempts < 200:
                    cand = range_list[rng.randrange(len(range_list))]
                    if cand[0] not in local_used and cand[1] not in local_used:
                        chosen = cand
                        break
                    attempts += 1
                if chosen is None:
                    ok = False
                    break
                opp_hands.append(list(chosen))
                local_used.add(chosen[0])
                local_used.add(chosen[1])
            if not ok:
                continue
            # complete board from remaining
            remaining = [c for c in base_deck if c not in local_used]
            new_board = rng.sample(remaining, need_board)

        full_board = board + new_board

        # evaluate all hands
        hero_scores = [eval7(h + full_board) for h in hero_hands]
        opp_scores = [eval7(oh + full_board) for oh in opp_hands]

        best_hero = max(hero_scores) if hero_scores else None
        best_opp = max(opp_scores) if opp_scores else None

        # Determine overall best among all players for win/tie accounting.
        if best_opp is None:
            overall = best_hero
        elif best_hero is None:
            overall = best_opp
        else:
            overall = max(best_hero, best_opp)

        # number of players tied at overall best (for split-pot equity)
        winners = 0
        for s in hero_scores:
            if s == overall:
                winners += 1
        for s in opp_scores:
            if s == overall:
                winners += 1
        if winners == 0:
            continue
        share = 1.0 / winners
        for i, s in enumerate(hero_scores):
            if s == overall:
                wins[i] += share

    return [w / iters for w in wins]


# ---------------------------------------------------------------------------
# Validation: fast evaluator must be order-isomorphic to the reference
# ---------------------------------------------------------------------------
def validate_eval(n=300000, seed=2024):
    """eval7_fast must induce the SAME ordering (and ties) as eval7_slow. We check
    the mapping is a bijection on observed hand-classes and preserves order."""
    rng = random.Random(seed)
    slow_to_fast = {}
    fast_to_slow = {}
    sizes = [7, 7, 7, 7, 6, 5]
    for i in range(n):
        k = sizes[i % len(sizes)]
        hand = rng.sample(FULL_DECK, k)
        sl = eval7_slow(hand)
        fa = eval7_fast(hand)
        if slow_to_fast.setdefault(sl, fa) != fa:
            print(f"  FAIL: reference {sl} maps to two fast values "
                  f"({slow_to_fast[sl]} and {fa}) on {[card_str(c) for c in hand]}")
            return False
        if fast_to_slow.setdefault(fa, sl) != sl:
            print(f"  FAIL: fast {fa} maps to two reference values "
                  f"({fast_to_slow[fa]} and {sl})")
            return False
    distinct = sorted(slow_to_fast.items())   # sorted by reference (slow) order
    last = None
    for sl, fa in distinct:
        if last is not None and not (fa > last):
            print(f"  FAIL: order broken — reference {sl} -> fast {fa}, prev fast {last}")
            return False
        last = fa
    print(f"  PASS: order-isomorphic over {n} samples, {len(distinct)} distinct classes")
    return True


# ---------------------------------------------------------------------------
# Self-test
# ---------------------------------------------------------------------------
def selftest(iters=200000):
    rng = random.Random(999)
    print("Running self-test ({} iters/case)...".format(iters))
    checks = []

    def chk(name, got, expected, tol=0.6):
        ok = abs(got*100 - expected) <= tol
        checks.append(ok)
        print(f"  {'PASS' if ok else 'FAIL'}  {name}: got {got*100:.2f}%  expected ~{expected}%  (tol {tol})")
        return ok

    # AA vs KK
    aa = parse_hand("AsAh")
    kk = parse_hand("KsKh")
    e = equity([aa, kk], opponents=0, board=[], iters=iters, rng=rng)
    chk("AA vs KK (AA side)", e[0], 82.0, 0.8)
    chk("AA vs KK (KK side)", e[1], 18.0, 0.8)

    # AA vs random
    e = equity([parse_hand("AsAh")], opponents=1, board=[], iters=iters, rng=rng)
    chk("AA vs random", e[0], 85.2, 0.8)

    # AKs vs random
    e = equity([parse_hand("AsKs")], opponents=1, board=[], iters=iters, rng=rng)
    chk("AKs vs random", e[0], 67.0, 0.8)

    # AK vs 22 (classic race). NOTE: the often-quoted ~46/54 "slight dog coinflip"
    # is AK-OFFSUIT vs 22. AK-SUITED vs 22 is essentially dead even (~50/50)
    # because the flush/straight outs offset the pair's made-hand edge. We assert
    # both so the validation is unambiguous and reproducible.
    e = equity([parse_hand("AsKh"), parse_hand("2c2d")], opponents=0, board=[], iters=iters, rng=rng)
    chk("AKo vs 22 (AKo side)", e[0], 46.9, 1.0)
    chk("AKo vs 22 (22 side)", e[1], 53.1, 1.0)
    e = equity([parse_hand("AsKs"), parse_hand("2c2d")], opponents=0, board=[], iters=iters, rng=rng)
    chk("AKs vs 22 (AKs side, ~coinflip)", e[0], 50.0, 1.0)

    # 72o vs random
    e = equity([parse_hand("7d2c")], opponents=1, board=[], iters=iters, rng=rng)
    chk("72o vs random", e[0], 35.4, 1.0)

    passed = all(checks)
    print("\nSELF-TEST {}".format("PASSED" if passed else "FAILED"))
    return passed


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def main(argv=None):
    p = argparse.ArgumentParser(description="Monte Carlo Texas Hold'em equity engine (stdlib only).")
    p.add_argument("hands", nargs="*", help="Hole-card hands like AsKh QdQc")
    p.add_argument("--board", default="", help="Community cards e.g. 2h7s9c")
    p.add_argument("--opponents", type=int, default=0, help="Number of random/range opponents")
    p.add_argument("--vs-range", default=None, help="Opponent range e.g. top20 (uses --opponents count)")
    p.add_argument("--iters", type=int, default=100000)
    p.add_argument("--seed", type=int, default=None)
    p.add_argument("--selftest", action="store_true")
    p.add_argument("--validate-eval", action="store_true", help="Validate fast evaluator vs reference")
    p.add_argument("--dump-ranking", action="store_true", help="Print the 169-class preflop ranking and exit")
    args = p.parse_args(argv)

    if args.validate_eval:
        print("Validating fast evaluator vs reference...")
        sys.exit(0 if validate_eval() else 1)

    if args.selftest:
        ok = selftest()
        sys.exit(0 if ok else 1)

    if args.dump_ranking:
        ranking = preflop_ranking()
        for i, (cls, eq) in enumerate(ranking, 1):
            print(f"{i:3d}. {cls:4s} {eq*100:.2f}%")
        return

    rng = random.Random(args.seed)
    board = parse_board(args.board)
    hero_hands = [parse_hand(h) for h in args.hands]
    if not hero_hands:
        p.error("Provide at least one hand, or use --selftest")

    opp_range = None
    range_label = None
    opponents = args.opponents
    if args.vs_range:
        lbl = args.vs_range.lower().replace("top", "")
        pct = float(lbl)
        used = set()
        for h in hero_hands:
            used.update(h)
        used.update(board)
        opp_range, chosen = build_top_range(pct, exclude_cards=used)
        range_label = f"top{pct:g}% ({len(chosen)} classes)"
        if opponents == 0:
            opponents = 1

    res = equity(hero_hands, opponents=opponents, board=board, iters=args.iters,
                 rng=rng, opp_range=opp_range)

    print(f"Board: {' '.join(card_str(c) for c in board) if board else '(none)'}")
    if range_label:
        print(f"Opponent range: {range_label} x{opponents}")
    elif opponents:
        print(f"Random opponents: {opponents}")
    for h, eq in zip(hero_hands, res):
        hs = card_str(h[0]) + card_str(h[1])
        print(f"  {hs}: {eq*100:.2f}%")


if __name__ == "__main__":
    main()
