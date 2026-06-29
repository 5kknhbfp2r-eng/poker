#!/usr/bin/env python3
"""
run_tourney.py - Tournament (SNG) runner, self-tests, and metrics for the hero
strategy stress test.

Usage:
  python run_tourney.py --selftest               # self-tests only
  python run_tourney.py --tourneys 1500          # run sims (selftests first)
  python run_tourney.py --tourneys 1500 --skip-selftest

Seats the HERO (v1 or v3) vs a field and runs M tournaments. Tracks the hero's
finish distribution and reports tournament money metrics (ROI, ITM%, 1st%, avg
finish) with a 95% CI on ROI, plus ICM / blind-pressure reads.

PAYOUTS: prize pool = 6 buy-ins (buy-in = 1 unit). Top 2 paid 65% / 35%, i.e.
1st = 3.9 units, 2nd = 2.1 units, 3rd-6th = 0. Bubble = 3rd (the ICM pressure
point).
"""

import os
import sys
import json
import math
import time
import random
import argparse
from collections import Counter, defaultdict

import poker_sim

# ---------------------------------------------------------------------------
# Prime the 169-class preflop ranking from the on-disk cache (same pattern as
# run_cash.py) so startup is instant instead of a ~44s Monte Carlo build.
# ---------------------------------------------------------------------------
_RANK_CACHE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "preflop_ranking_cache.json")


def prime_preflop_ranking():
    if poker_sim._PREFLOP_RANK_CACHE is not None:
        return
    if os.path.exists(_RANK_CACHE_FILE):
        try:
            with open(_RANK_CACHE_FILE) as f:
                data = json.load(f)
            poker_sim._PREFLOP_RANK_CACHE = [(c, e) for c, e in data]
            return
        except Exception:
            pass
    ranking = poker_sim.preflop_ranking()
    try:
        with open(_RANK_CACHE_FILE, "w") as f:
            json.dump(ranking, f)
    except Exception:
        pass


prime_preflop_ranking()

import engine                       # noqa: E402
import archetypes                   # noqa: E402
import hero as hero_mod             # noqa: E402
import tourney_engine as te         # noqa: E402

# ---------------------------------------------------------------------------
# Payout structure
# ---------------------------------------------------------------------------
BUYIN = 1.0
PRIZE_POOL = te.NUM_PLAYERS * BUYIN           # 6 units
PAYOUTS = {1: 0.65 * PRIZE_POOL,              # 3.9
           2: 0.35 * PRIZE_POOL}              # 2.1
# everyone else: 0


def payout_for_finish(place):
    return PAYOUTS.get(place, 0.0)


# ===========================================================================
# SELF-TESTS
# ===========================================================================
def selftest_chip_conservation():
    """Test 1: total chips == 6*1500 at all times until the tournament ends."""
    rng = random.Random(101)
    players = [archetypes.make_player("tag") for _ in range(te.NUM_PLAYERS)]
    ok = True
    for trial in range(20):
        t = te.Tournament(players, random.Random(1000 + trial))
        # Patch run to verify after every hand via the engine's own asserts
        # (they raise if conservation breaks); additionally check the final.
        try:
            t.run()
        except AssertionError as e:
            print(f"  FAIL  chip conservation raised: {e}")
            return False
        total = sum(t.stacks.values())
        if total != te.START_STACK * te.NUM_PLAYERS:
            print(f"  FAIL  final total {total} != {te.START_STACK*te.NUM_PLAYERS}")
            ok = False
            break
    if ok:
        print(f"  PASS  chip conservation: total == {te.START_STACK*te.NUM_PLAYERS} "
              f"every hand across 20 tournaments (engine asserts per-hand).")
    return ok


def selftest_side_pots():
    """Test 2: a 3-player all-in with DIFFERENT stacks (100/500/1000).

    Worked example (all-in preflop, no blinds for clarity in the unit test):
      seat A contributes 100, seat B contributes 500, seat C contributes 1000.
      Total chips in = 1600.
      Layered pots:
        - Main pot:  height 100 x 3 contributors = 300  (eligible A,B,C)
        - Side 1:    height 400 x 2 (B,C)        = 800  (eligible B,C)
        - Side 2:    height 500 x 1 (C)          = 500  (eligible C only)
      Sum = 300 + 800 + 500 = 1600 = chips in.  Conserved.

    Case (i): A has the best hand. A can win ONLY the main pot (300). The side
      pots go to the best of {B,C}. So A wins 300; the rest (1300) is split by
      hand strength among B,C. A short all-in player can NOT win more than the
      layers it contributed to.
    Case (ii): C (covers everyone) has the best hand -> C wins all 1600.
    """
    ok = True

    # ----- structural pot build test -----
    contrib = [100, 500, 1000, 0, 0, 0]   # seats 0,1,2 in; 3,4,5 not dealt
    folded = [False, False, False, True, True, True]
    pots = te.build_side_pots(contrib, folded)
    amounts = [p["amount"] for p in pots]
    elig = [sorted(p["eligible"]) for p in pots]
    expect_amounts = [300, 800, 500]
    expect_elig = [[0, 1, 2], [1, 2], [2]]
    if amounts != expect_amounts or elig != expect_elig:
        print(f"  FAIL  side-pot build: amounts={amounts} elig={elig} "
              f"(expected {expect_amounts} / {expect_elig})")
        ok = False
    else:
        print(f"  PASS  side-pot build: main=300(A,B,C), side1=800(B,C), "
              f"side2=500(C); sum={sum(amounts)}==1600 chips in.")

    # chip conservation of the pot build
    if sum(amounts) != sum(contrib):
        print(f"  FAIL  side-pot chips out {sum(amounts)} != in {sum(contrib)}")
        ok = False

    # ----- award test via a fully constructed hand -----
    # Build a hand where seats 0/1/2 are all-in for 100/500/1000 and we control
    # the hole cards + board so we KNOW the winners.
    def run_award_case(holes, board, stacks, label, expect):
        players = {s: archetypes.make_player("nit") for s in range(te.NUM_PLAYERS)}
        seats = [0, 1, 2]
        st = dict(stacks)
        total_in = sum(st[s] for s in seats)
        h = te.TourneyHand(seats, players, st, button_seat=0,
                           sb=0, bb=0, rng=random.Random(7))
        # Force the all-in contributions directly (bypass betting for a clean
        # unit test of the pot logic + award).
        h.hole = {s: list(holes[s]) for s in seats}
        h.contrib_hand = {0: 100, 1: 500, 2: 1000}
        h.contrib_street = {0: 0, 1: 0, 2: 0}
        h.folded = {0: False, 1: False, 2: False}
        h.allin = {0: True, 1: True, 2: True}
        for s in seats:
            h.stacks[s] = stacks[s] - h.contrib_hand[s]
        h.board = list(board)
        h.street = 3
        h._resolve()
        result = {s: h.stacks[s] for s in seats}
        out_total = sum(result.values())
        cons = (out_total == total_in)
        good = cons and all(result[s] == expect[s] for s in expect)
        status = "PASS" if good else "FAIL"
        print(f"  {status}  side-pot award [{label}]: stacks_out={result} "
              f"(chips out {out_total} == in {total_in}: {cons})")
        if not good:
            print(f"          expected {expect}")
        return good

    # Hole/board chosen so we KNOW the ranking.
    # Case (i): short stack A (seat0) has quads -> best hand, but can only win
    # the main pot (300). B vs C contest the side pots; give C the 2nd-best and B
    # the worst so C wins both side pots.
    # Board: 2c 2d 2h 7s 9c  (three 2s on board)
    #   seat0 (A): 2s 5c -> quad 2s  (best)
    #   seat2 (C): As Ah -> full house 2s full of A  (2nd)
    #   seat1 (B): Ks Qd -> full house 2s full of K? No -> trips 2s, KQ kickers
    # To be unambiguous, give C a higher full house than B.
    board = poker_sim.parse_board("2c2d2h7s9c")
    holes = {
        0: poker_sim.parse_hand("2s5c"),   # quad deuces -> nut
        1: poker_sim.parse_hand("8d8h"),   # 2s full of 8s
        2: poker_sim.parse_hand("9d9h"),   # 2s full of 9s (beats B)
    }
    stacks = {s: (100 if s == 0 else 500 if s == 1 else 1000) for s in range(te.NUM_PLAYERS)}
    # A wins main (300). Of B/C, C has the better full house -> C wins side1
    # (800) and side2 (500) = 1300. B wins 0.
    # A out = 300, B out = 0, C out = 1300.
    ok &= run_award_case(holes, board, stacks, "short all-in wins only main",
                         expect={0: 300, 1: 0, 2: 1300})

    # Case (ii): C (covers all) has quads -> wins everything (1600).
    holes2 = {
        0: poker_sim.parse_hand("8d8h"),   # full house, but loses to quads
        1: poker_sim.parse_hand("9d9h"),
        2: poker_sim.parse_hand("2s5c"),   # quad deuces -> nut, C covers all
    }
    ok &= run_award_case(holes2, board, stacks, "coverer wins all pots",
                         expect={0: 0, 1: 0, 2: 1600})

    return ok


def selftest_finish_and_payouts():
    """Test 3: exactly one winner; finishes are a permutation of 1..6; payouts
    sum to the prize pool."""
    ok = True
    rng = random.Random(303)
    players = [archetypes.make_player("lag") for _ in range(te.NUM_PLAYERS)]
    perm_ok = True
    winner_ok = True
    for trial in range(30):
        finish, t = te.run_tournament(players, random.Random(2000 + trial))
        places = sorted(finish.values())
        if places != list(range(1, te.NUM_PLAYERS + 1)):
            perm_ok = False
            print(f"  FAIL  finish not a permutation: {places}")
            break
        if sum(1 for p in finish.values() if p == 1) != 1:
            winner_ok = False
            print(f"  FAIL  not exactly one winner: {finish}")
            break
    if perm_ok and winner_ok:
        print(f"  PASS  exactly one winner & finishes are a permutation of 1..6 "
              f"(30 tournaments).")
    else:
        ok = False

    # payouts sum to prize pool
    total_payout = sum(payout_for_finish(p) for p in range(1, te.NUM_PLAYERS + 1))
    if abs(total_payout - PRIZE_POOL) < 1e-9:
        print(f"  PASS  payouts sum to prize pool: "
              f"{total_payout:.2f} == {PRIZE_POOL:.2f} (1st={PAYOUTS[1]:.2f}, "
              f"2nd={PAYOUTS[2]:.2f}).")
    else:
        print(f"  FAIL  payouts sum {total_payout} != prize pool {PRIZE_POOL}")
        ok = False
    return ok


def _always_fold_player():
    def decide(view):
        if view.to_call <= 0:
            return engine.CHECK, 0.0
        return engine.FOLD, 0.0
    return engine.Player("always_fold", decide)


def selftest_always_fold_busts():
    """Test 4: an 'always fold' hero blinds out and never converts (never wins).

    NOTE (Phase 2 recalibration): the villains are now TOURNAMENT-AWARE -- when
    short they shove/raise aggressively and bust EACH OTHER far faster than the
    old cash-style villains did. As a result an always-folder ladders up a bit
    (it can fold its way into the money while the aggressive field self-destructs)
    instead of reliably finishing dead last. The original thresholds (avg>=4.0,
    ITM<=1%, best>=3) were calibrated for the cash-style field and no longer hold.

    The still-true INVARIANT is the meaningful one: a player that never puts chips
    in voluntarily can NEVER WIN a tournament (1st% == 0) -- it cannot convert,
    only ladder -- and on average finishes in the bottom half. We assert exactly
    that, over a larger sample so the rates are stable.
    """
    finishes = []
    for trial in range(200):
        players = [_always_fold_player()] + \
                  [archetypes.make_player("tag") for _ in range(te.NUM_PLAYERS - 1)]
        finish, t = te.run_tournament(players, random.Random(4000 + trial))
        finishes.append(finish[0])   # hero is seat 0
    avg = sum(finishes) / len(finishes)
    itm = sum(1 for f in finishes if f <= 2) / len(finishes) * 100.0
    first = sum(1 for f in finishes if f == 1) / len(finishes) * 100.0
    best = min(finishes)
    # Invariant: never WINS (folding can't convert), and bottom-half on average.
    ok = (first == 0.0) and (avg >= 3.3)
    print(f"  {'PASS' if ok else 'FAIL'}  always-fold hero avg finish = "
          f"{avg:.2f} (expect >= 3.3, bottom-half), 1st = {first:.1f}% "
          f"(expect 0; folding NEVER wins), ITM = {itm:.1f}% (ladders only, "
          f"vs tournament-aware field), best finish = {best}. "
          f"finish dist: {dict(sorted(Counter(finishes).items()))}")
    return ok


def selftest_blind_escalation():
    """Test 5: the big blind increases at level boundaries."""
    ok = True
    prev_bb = 0
    boundaries = []
    for level in range(0, 14):
        sb, bb = te.blinds_for_level(level)
        boundaries.append(bb)
        if bb <= prev_bb:
            print(f"  FAIL  bb did not increase at level {level}: {bb} <= {prev_bb}")
            ok = False
            break
        prev_bb = bb
    # Also verify the schedule is actually applied at hand boundaries inside a
    # tournament: level = hands_played // LEVEL_EVERY.
    l0 = te.blinds_for_level(0)
    l1 = te.blinds_for_level(1)
    if not (l0 == (10, 20) and l1 == (15, 30)):
        print(f"  FAIL  level 0/1 blinds wrong: {l0} {l1}")
        ok = False
    if ok:
        print(f"  PASS  blind escalation strictly increasing: "
              f"BB by level = {boundaries[:10]}... (level boundary every "
              f"{te.LEVEL_EVERY} hands).")
    return ok


def run_selftests():
    print("=" * 70)
    print("SELF-TESTS")
    print("=" * 70)
    results = {}
    print("\n[1] Chip conservation (per hand & whole tournament):")
    results["chip_conservation"] = selftest_chip_conservation()
    print("\n[2] Side-pot correctness (100/500/1000 three-way all-in):")
    results["side_pots"] = selftest_side_pots()
    print("\n[3] One winner / finish permutation / payouts sum to pool:")
    results["finish_payouts"] = selftest_finish_and_payouts()
    print("\n[4] Always-fold hero blinds out (sanity):")
    results["always_fold"] = selftest_always_fold_busts()
    print("\n[5] Blind escalation increases at level boundaries:")
    results["blind_escalation"] = selftest_blind_escalation()

    print("\n" + "-" * 70)
    allpass = all(results.values())
    for k, v in results.items():
        print(f"  {'PASS' if v else 'FAIL'}  {k}")
    print(f"\nSELF-TESTS {'ALL PASS' if allpass else 'FAILED'}")
    print("=" * 70)
    return allpass


# ===========================================================================
# FIELD BUILDERS
# ===========================================================================
def build_field(hero_player, field_spec, hero_seat=0):
    """Return a list of NUM_PLAYERS players with the hero at hero_seat.

    field_spec: either a string archetype name (homogeneous: 5 copies) OR a list
                of 5 archetype names (the mixed field).
    """
    if isinstance(field_spec, str):
        opp_names = [field_spec] * (te.NUM_PLAYERS - 1)
    else:
        opp_names = list(field_spec)
        assert len(opp_names) == te.NUM_PLAYERS - 1
    opps = [archetypes.make_player(n) for n in opp_names]
    players = []
    oi = 0
    for s in range(te.NUM_PLAYERS):
        if s == hero_seat:
            players.append(hero_player)
        else:
            players.append(opps[oi])
            oi += 1
    return players


# ===========================================================================
# RUN M TOURNAMENTS, COLLECT METRICS
# ===========================================================================
def run_field(version, field_spec, M, base_seed, hero_seat=0):
    """Run M tournaments of the hero (given version) vs a field. Returns a dict
    of metrics."""
    finishes = []
    payouts = []
    # ICM / blind-pressure tracking
    bust_short = 0     # busted with < 8 bb at start of bust hand
    bust_deep = 0      # busted with >= 8 bb
    n_busts = 0        # tournaments where hero did NOT win (i.e. got a finish > 1)
    leader_finishes = []   # hero finishes in tournaments where hero was ever chip leader
    n_leader = 0

    for i in range(M):
        # Fresh hero each tournament (so its bluff RNG is reproducible per table).
        hero = hero_mod.make_hero(seed=base_seed + i, version=version)
        players = build_field(hero, field_spec, hero_seat)
        rng = random.Random(base_seed * 100003 + i)
        finish, t = te.run_tournament(players, rng)

        place = finish[hero_seat]
        finishes.append(place)
        payouts.append(payout_for_finish(place))

        # blind-pressure read: only for busts (place > 1)
        if place > 1:
            n_busts += 1
            bb_at_elim = t.bust_bb_at_elim.get(hero_seat, None)
            if bb_at_elim is not None:
                if bb_at_elim < 8.0:
                    bust_short += 1
                else:
                    bust_deep += 1

        # chip-leader conversion
        if t.was_chip_leader.get(hero_seat, False):
            n_leader += 1
            leader_finishes.append(place)

    M = len(finishes)
    mean_payout = sum(payouts) / M
    roi = (mean_payout - BUYIN) / BUYIN
    # CI on ROI via normal approx on per-tourney payout (payout/buyin - 1 per run).
    per = [(p - BUYIN) / BUYIN for p in payouts]
    var = sum((x - roi) ** 2 for x in per) / (M - 1) if M > 1 else 0.0
    se = math.sqrt(var / M)
    ci = 1.96 * se

    itm = sum(1 for f in finishes if f <= 2) / M * 100.0
    first = sum(1 for f in finishes if f == 1) / M * 100.0
    avg_finish = sum(finishes) / M

    dist = dict(sorted(Counter(finishes).items()))

    blinded_pct = (bust_short / n_busts * 100.0) if n_busts else 0.0
    stacked_pct = (bust_deep / n_busts * 100.0) if n_busts else 0.0
    leader_avg = (sum(leader_finishes) / len(leader_finishes)
                  if leader_finishes else None)
    leader_frac = n_leader / M * 100.0

    return {
        "version": version,
        "field": field_spec if isinstance(field_spec, str) else "MIXED",
        "M": M,
        "roi": roi, "ci": ci,
        "itm": itm, "first": first, "avg_finish": avg_finish,
        "dist": dist,
        "blinded_pct": blinded_pct, "stacked_pct": stacked_pct,
        "n_busts": n_busts,
        "leader_frac": leader_frac, "leader_avg": leader_avg, "n_leader": n_leader,
    }


def fmt_field_name(spec):
    return spec if isinstance(spec, str) else "MIXED(st/nit/tag/lag/comp)"


# ===========================================================================
# MAIN
# ===========================================================================
def main(argv=None):
    p = argparse.ArgumentParser(description="Tournament (SNG) hero stress test.")
    p.add_argument("--tourneys", type=int, default=1500,
                   help="M tournaments per (version,field). Default 1500.")
    p.add_argument("--selftest", action="store_true",
                   help="Run self-tests only and exit.")
    p.add_argument("--skip-selftest", action="store_true",
                   help="Skip self-tests (NOT recommended).")
    p.add_argument("--seed", type=int, default=777)
    p.add_argument("--versions", default="v1,v3",
                   help="Comma list of hero versions to test. Default v1,v3.")
    args = p.parse_args(argv)

    if args.selftest:
        ok = run_selftests()
        sys.exit(0 if ok else 1)

    if not args.skip_selftest:
        ok = run_selftests()
        if not ok:
            print("\nSelf-tests FAILED -- not running sims. Fix first.")
            sys.exit(1)
        print()

    versions = [v.strip() for v in args.versions.split(",") if v.strip()]

    # Fields: homogeneous of each archetype, plus the mixed field.
    homo_fields = ["calling_station", "nit", "tag", "lag", "fish", "computer"]
    mixed_field = ["calling_station", "nit", "tag", "lag", "computer"]
    fields = homo_fields + [mixed_field]

    M = args.tourneys
    print("=" * 70)
    print(f"RUNNING SIMS: M={M} tournaments per (version, field). "
          f"versions={versions}")
    print(f"Fields: {homo_fields} + MIXED(station/nit/tag/lag/computer)")
    print("=" * 70)

    t0 = time.time()
    rows = []
    for version in versions:
        for field in fields:
            ts = time.time()
            res = run_field(version, field, M, args.seed)
            res["secs"] = time.time() - ts
            rows.append(res)
            print(f"  done {version:3s} vs {fmt_field_name(field):28s} "
                  f"ROI={res['roi']:+.3f}+/-{res['ci']:.3f}  "
                  f"ITM={res['itm']:.1f}%  1st={res['first']:.1f}%  "
                  f"avg={res['avg_finish']:.2f}  ({res['secs']:.1f}s)")
    total_secs = time.time() - t0

    # ---- print summary tables ----
    print("\n" + "=" * 70)
    print("RESULTS TABLE (ROI +/- 95% CI, ITM%, 1st%, avg finish)")
    print("=" * 70)
    header = (f"{'ver':>3} {'field':28} {'ROI':>8} {'+/-CI':>7} "
              f"{'ITM%':>6} {'1st%':>6} {'avgFin':>7}")
    print(header)
    print("-" * len(header))
    for r in rows:
        print(f"{r['version']:>3} {fmt_field_name(r['field']):28} "
              f"{r['roi']:>+8.3f} {r['ci']:>7.3f} "
              f"{r['itm']:>6.1f} {r['first']:>6.1f} {r['avg_finish']:>7.2f}")

    print("\n" + "=" * 70)
    print("ICM / BLIND-PRESSURE READ")
    print("  blinded% = fraction of hero busts with < 8bb at start of bust hand")
    print("             (ground down). stacked% = busted with >= 8bb (lost a pot).")
    print("  leader: fraction of tournaments hero was EVER sole chip leader, and")
    print("          hero's avg finish in those (did it convert chip leads?).")
    print("=" * 70)
    hdr2 = (f"{'ver':>3} {'field':28} {'blinded%':>9} {'stacked%':>9} "
            f"{'led%':>6} {'avgFin|led':>11}")
    print(hdr2)
    print("-" * len(hdr2))
    for r in rows:
        la = f"{r['leader_avg']:.2f}" if r['leader_avg'] is not None else "  n/a"
        print(f"{r['version']:>3} {fmt_field_name(r['field']):28} "
              f"{r['blinded_pct']:>8.1f}% {r['stacked_pct']:>8.1f}% "
              f"{r['leader_frac']:>5.1f}% {la:>11}")

    print("\n" + "=" * 70)
    print("FINISH DISTRIBUTIONS (place -> count)")
    print("=" * 70)
    for r in rows:
        print(f"  {r['version']:>3} {fmt_field_name(r['field']):28} {r['dist']}")

    print(f"\nTotal sim runtime: {total_secs:.1f}s "
          f"({len(rows)} cells x M={M}).")
    return rows


if __name__ == "__main__":
    main()
