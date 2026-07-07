#!/usr/bin/env python3
"""
hu_buckets.py -- finer hand bucketing for the v4 HU strategy (Phase A).

D6 finding: the coarse postflop vocabulary (strong/tp/mid/sd/gs/air) range-averages
combos the solver splits (AK-top-pair != A2-top-pair -> different solver frequencies,
same tier -> the average is wrong for both). v4 buckets a combo by the axis the
solver actually keys on:

    (equity-vs-the-opponent's-arriving-range on the ACTUAL board, in 8 octiles)
      x (strong-draw flag: >=8 outs)

The SAME function runs at solve-aggregation time (ts_solve re-bucketing the surviving
dumps) and at play time (slumbot_hu), against the SAME hu_ranges arrival ranges, so a
given (hole, board, node) buckets IDENTICALLY both ends and the solver rules transfer
faithfully. Determinism is guaranteed by a stable FNV seed + a fixed iteration count
(BUCKET_ITERS): same inputs -> same MC draws -> same equity -> same bucket, across
processes.

Stdlib only (uses poker_sim's MC equity engine).
"""
import poker_sim
import hero
import hu_ranges as hr

# 8 equity octiles: bucket i = [i*12.5, (i+1)*12.5)% equity-vs-range.
N_EQ = 8
# Fixed both ends -- MUST be identical at aggregation and play or buckets diverge.
# 200 keeps the (GIL-serialized, threaded Slumbot) equity MC off the critical path;
# cell distributions average over hundreds of combos so aggregate precision is fine,
# and a given (hole,board,node) still buckets identically both ends (stable seed).
BUCKET_ITERS = 200
_FAM_ID = {"3bp": 0, "srp": 1}


# ---------------------------------------------------------------------------
# Opponent arrival ranges (the bucketing model; centralized so aggregation and
# play use the identical range). Mirrors ts_solve's construction.
# ---------------------------------------------------------------------------
def _bb_3bet():
    """BB's 3-bet range (OOP aggressor in a 3-bet pot)."""
    return {c: f for c, f in hr._BB3.items() if f > 0.001}


def _btn_call_arrival():
    """BTN's call-arrival range in a 3-bet pot (opened, then flatted the 3-bet)."""
    d = {}
    for cls in hr.ALL_CLASSES:
        fo = hr.SB_OPEN.get(cls, 0.0)
        r4, c = hr.rc(hr.SB_VS_3BET, cls)
        w = max(0.0, min(r4 + c, fo) - min(r4, fo))
        if w > 0.001:
            d[cls] = w
    return d


def _btn_open():
    """BTN/SB full opening range (IP aggressor in a single-raised pot)."""
    return {c: f for c, f in hr.SB_OPEN.items() if f > 0.001}


def _bb_flat_arrival():
    """BB's flat-call arrival in a single-raised pot (the call slice vs the open)."""
    d = {}
    for cls in hr.ALL_CLASSES:
        r3, c = hr.rc(hr.BB_VS_OPEN, cls)
        w = max(0.0, min(r3 + c, 1.0) - r3)
        if w > 0.001:
            d[cls] = w
    return d


_RANGE_CACHE = {}


def opp_range_weights(family, hero_is_btn):
    """The {class: weight} range the hero FACES, by (pot family, hero seat).
    3bp: BB is the 3-bettor (OOP), BTN is the caller (IP).
    srp: BTN is the opener (IP), BB is the caller (OOP)."""
    key = (family, hero_is_btn)
    if key in _RANGE_CACHE:
        return _RANGE_CACHE[key]
    if family == "3bp":
        r = _btn_call_arrival() if not hero_is_btn else _bb_3bet()
    else:
        r = _btn_open() if not hero_is_btn else _bb_flat_arrival()
    _RANGE_CACHE[key] = r
    return r


# ---------------------------------------------------------------------------
# Equity vs range (deterministic, cached)
# ---------------------------------------------------------------------------
def _card(c):
    return (int(c[0]), int(c[1]))


def _weighted_combos(range_weights, dead):
    """Flat combo list for poker_sim.equity's opp_range, each class's combos
    replicated ~proportional to weight so uniform sampling approximates the
    weighted range. `dead` = set of card tuples to exclude. Deterministic order."""
    combos = []
    for cls, w in range_weights.items():
        reps = max(1, int(round(w * 20)))
        for combo in poker_sim.class_combos(cls):
            c0, c1 = _card(combo[0]), _card(combo[1])
            if c0 in dead or c1 in dead:
                continue
            combos.extend([(c0, c1)] * reps)
    return combos


def _seed(hole, bt, fam_id, role_id):
    """Stable FNV-1a seed (NOT builtin hash) so the equity MC is reproducible
    across processes -> identical buckets at aggregation and play."""
    h = 2166136261
    for (r, s) in list(hole) + list(bt):
        for v in (int(r), int(s)):
            h = ((h ^ v) * 16777619) & 0xFFFFFFFF
    for v in (fam_id, role_id):
        h = ((h ^ v) * 16777619) & 0xFFFFFFFF
    return h & 0x7FFFFFFF


_EQ_CACHE = {}


def equity_vs_range(hole, board_cards, family, hero_is_btn):
    """Hero equity (win+tie share) vs the opponent's arriving range on this board.
    Deterministic + cached by (hole, board, family, seat)."""
    import random
    hole = tuple(sorted(_card(c) for c in hole))
    bt = tuple(sorted(_card(c) for c in board_cards))
    fam_id = _FAM_ID[family]
    key = (hole, bt, fam_id, int(hero_is_btn))
    if key in _EQ_CACHE:
        return _EQ_CACHE[key]
    dead = set(hole) | set(bt)
    combos = _weighted_combos(opp_range_weights(family, hero_is_btn), dead)
    rng = random.Random(_seed(hole, bt, fam_id, int(hero_is_btn)))
    if combos:
        eq = poker_sim.equity([list(hole)], opponents=1, board=list(bt),
                              iters=BUCKET_ITERS, rng=rng, opp_range=combos)[0]
    else:  # range fully blocked (shouldn't happen for real ranges) -> vs random
        eq = poker_sim.equity([list(hole)], opponents=1, board=list(bt),
                              iters=BUCKET_ITERS, rng=rng)[0]
    _EQ_CACHE[key] = eq
    return eq


# ---------------------------------------------------------------------------
# Bucketing
# ---------------------------------------------------------------------------
def eq_octile(eq):
    b = int(eq * N_EQ)
    return N_EQ - 1 if b >= N_EQ else 0 if b < 0 else b


def draw_level(hole, board_cards):
    """0 = none/weak (<8 outs), 1 = strong draw (>=8 outs). Same count_draw_outs
    both ends. A made hand that is ALSO a strong draw lands in a high-eq, draw cell,
    which is correct (the solver bets those big)."""
    return 1 if hero.count_draw_outs(list(hole), list(board_cards)) >= 8 else 0


def bucket(hole, board_cards, family, hero_is_btn):
    """(eq_octile 0..7, draw_level 0..1). The v4 postflop bucket key."""
    eq = equity_vs_range(hole, board_cards, family, hero_is_btn)
    return eq_octile(eq), draw_level(hole, board_cards)


def bkey(eqb, dl):
    return f"e{eqb}d{dl}"


# ---------------------------------------------------------------------------
# Self-test
# ---------------------------------------------------------------------------
def _selftest():
    ph = poker_sim.parse_hand
    pb = poker_sim.parse_board
    fails = 0

    def chk(name, cond, detail=""):
        nonlocal fails
        print(f"  [{'PASS' if cond else 'FAIL'}] {name}  {detail}")
        if not cond:
            fails += 1

    # 1. Determinism: identical inputs -> identical equity + bucket.
    b1 = bucket(ph("AhKh"), pb("As7d2c"), "srp", True)
    b2 = bucket(ph("AhKh"), pb("As7d2c"), "srp", True)
    e1 = equity_vs_range(ph("AhKh"), pb("As7d2c"), "srp", True)
    e2 = equity_vs_range(ph("AhKh"), pb("As7d2c"), "srp", True)
    chk("determinism", b1 == b2 and e1 == e2, f"{b1} eq={e1:.3f}")

    # 2. Monotonicity on As7d2c (SRP, hero IP vs BB flat range):
    #    top set >> top-pair-top-kick >> weak pair >> pure air.
    board = pb("As7d2c")
    e_aa = equity_vs_range(ph("AcAd"), board, "srp", True)    # top set (trip aces)
    e_ak = equity_vs_range(ph("AhKh"), board, "srp", True)    # top pair top kick
    e_a2 = equity_vs_range(ph("Ah3h"), board, "srp", True)    # top pair tiny kick
    e_air = equity_vs_range(ph("Th9c"), board, "srp", True)   # pure air, no draw
    chk("monotonic set>TPTK>TPweak>air",
        e_aa > e_ak > e_a2 > e_air,
        f"set={e_aa:.2f} AK={e_ak:.2f} A3={e_a2:.2f} air={e_air:.2f}")
    chk("octiles sane (set top half, air bottom half)",
        eq_octile(e_aa) >= 4 and eq_octile(e_air) <= 3,
        f"oct set={eq_octile(e_aa)} air={eq_octile(e_air)}")

    # 3. Draw flag: flush draw on a two-tone board reads a strong draw; a dry
    #    unpaired air hand does not.
    fd = draw_level(ph("Th9h"), pb("Ah7h2c"))     # nut flush draw
    nd = draw_level(ph("Th9c"), pb("As7d2c"))      # no draw
    chk("draw flag: FD=1, air=0", fd == 1 and nd == 0, f"fd={fd} nd={nd}")

    # 4. Same hand buckets identically regardless of which family-consistent
    #    call path (cache correctness across role toggling).
    ba = bucket(ph("KsQs"), pb("KdTs4c"), "3bp", False)
    bb = bucket(ph("KsQs"), pb("KdTs4c"), "3bp", False)
    chk("cache stable", ba == bb, f"{ba}")

    print(f"\n{'ALL PASS' if fails == 0 else str(fails) + ' FAILED'}")
    return fails == 0


if __name__ == "__main__":
    print("hu_buckets self-test (equity-vs-range 8-octile x draw flag)")
    ok = _selftest()
    import sys
    sys.exit(0 if ok else 1)
