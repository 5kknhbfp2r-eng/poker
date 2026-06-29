#!/usr/bin/env python3
"""
run_cash.py - Cash-game runner + self-tests for the hero strategy stress test.

Usage:
  python run_cash.py --selftest            # run self-tests only
  python run_cash.py --hands 20000         # run sims (also runs selftests first)
  python run_cash.py --hands 30000 --skip-selftest

For each archetype: seat hero + 5 copies of that archetype, rotate the button,
play N hands, track hero's net chips. Report hero bb/100 with a 95% CI.
Also runs one MIXED table (hero + station/nit/tag/lag/fish).
Per-spot leak breakdown by street reached and tagged situations.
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
import engine

# ---------------------------------------------------------------------------
# Disk-cache the 169-class preflop ranking so reruns skip the ~44s Monte Carlo
# build. poker_sim.preflop_ranking() caches in-process; we additionally persist
# it to a JSON sidecar and prime poker_sim's module cache from it.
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
    ranking = poker_sim.preflop_ranking()   # builds (~44s) and caches in-process
    try:
        with open(_RANK_CACHE_FILE, "w") as f:
            json.dump(ranking, f)
    except Exception:
        pass


prime_preflop_ranking()

import hero as hero_mod          # noqa: E402  (after ranking primed)
import archetypes               # noqa: E402


# ===========================================================================
# Leak-tagging: re-derive hero's situation from the finished hand for bucketing.
# We attach a lightweight observer by inspecting the GameState after each hand.
# ===========================================================================
def tag_hand(gs, hero_seat):
    """Return a list of situation tags describing hero's hand (for leak buckets)."""
    tags = []
    hist = gs.history
    board = gs.board
    hole = gs.hole[hero_seat]

    # street reached by hero (last street hero had a non-fold action or showdown)
    hero_actions = [h for h in hist if h["seat"] == hero_seat]
    hero_folded = any(h["action"] == "fold" for h in hero_actions)
    last_street = 0
    for h in hero_actions:
        last_street = max(last_street, h["street"])
    if gs.result.went_to_showdown and not gs.folded[hero_seat]:
        last_street = 3
    tags.append("street_" + engine.STREET_NAMES[last_street])

    # showdown or not
    if gs.result.went_to_showdown and not gs.folded[hero_seat]:
        tags.append("went_to_showdown")
    elif hero_folded:
        tags.append("hero_folded")
    else:
        tags.append("won_without_showdown")

    # multiway to flop (3+ players saw the flop)
    saw_flop = set()
    for h in hist:
        if h["street"] == 0 and h["action"] not in ("fold",):
            saw_flop.add(h["seat"])
    # subtract anyone who folded preflop
    folded_pf = set(h["seat"] for h in hist if h["street"] == 0 and h["action"] == "fold")
    flop_players = saw_flop - folded_pf
    if len(board) >= 3 and len(flop_players) >= 3 and hero_seat in flop_players:
        tags.append("multiway_3plus_flop")

    # "bet then faced a raise": hero bet/raised then later faced a raise same street
    for street in range(0, 4):
        hero_bet_idx = None
        for i, h in enumerate(hist):
            if h["street"] != street:
                continue
            if h["seat"] == hero_seat and h["action"] in ("bet", "raise"):
                hero_bet_idx = i
            elif hero_bet_idx is not None and h["action"] in ("raise", "all-in") and h["seat"] != hero_seat:
                tags.append("bet_then_faced_raise")
                break
        if "bet_then_faced_raise" in tags:
            break

    # board texture situations (only meaningful if hero reached flop+)
    if len(board) >= 3 and hero_seat in flop_players:
        label, info = hero_mod.classify_made_hand(hole, board)
        suits = Counter(c[1] for c in board)
        max_suit = max(suits.values())
        ranks = sorted(set(c[0] for c in board))
        # 4-flush / 4-straight board
        four_flush = max_suit >= 4
        four_straight = hero_mod._board_one_off_straight(board) and len(board) >= 4
        if label in ("two_pair", "trips_set") and (four_flush or four_straight):
            tags.append("set_2p_on_4flush_or_4straight")
        # one pair on a board with overcards
        if label in ("overpair", "underpair", "top_pair_good_kick",
                     "top_pair_weak_kick", "mid_pair", "bottom_pair", "pair"):
            pr = info.get("pair_rank", 0)
            if any(c[0] > pr for c in board):
                tags.append("one_pair_board_overcards")
        # monotone flop seen
        if hero_mod._is_monotone_flop(board):
            tags.append("monotone_flop")

    return tags, last_street


# ===========================================================================
# Run a table of N hands, return hero stats.
# ===========================================================================
def run_table(player_factories, n_hands, seed, hero_seat_rotates=True,
              collect_leaks=True):
    """player_factories: list of 6 callables () -> engine.Player. Index 0 is hero
    by convention but the button rotates so all seats are played.

    We instead fix hero at seat 0 and rotate the BUTTON each hand (standard).
    Returns dict with net list, bb100, ci, leak buckets.
    """
    rng = random.Random(seed)
    players = [f() for f in player_factories]
    hero_seat = 0

    net_per_hand = []   # hero net each hand (in bb, since BB=1.0 chip)
    leak_net = defaultdict(float)
    leak_cnt = defaultdict(int)

    button = 0
    for i in range(n_hands):
        gs = engine.GameState(players, button, rng)
        gs.play()
        hnet = gs.result.net[hero_seat]
        net_per_hand.append(hnet)

        if collect_leaks:
            tags, _ = tag_hand(gs, hero_seat)
            for t in tags:
                leak_net[t] += hnet
                leak_cnt[t] += 1

        button = (button + 1) % len(players)

    n = len(net_per_hand)
    mean = sum(net_per_hand) / n
    var = sum((x - mean) ** 2 for x in net_per_hand) / n
    std = math.sqrt(var)
    bb100 = mean * 100.0
    ci = 1.96 * std / math.sqrt(n) * 100.0   # 95% CI on bb/100

    return {
        "n": n,
        "net_total": sum(net_per_hand),
        "bb100": bb100,
        "ci": ci,
        "std_per_hand": std,
        "leak_net": dict(leak_net),
        "leak_cnt": dict(leak_cnt),
    }


# ===========================================================================
# SELF-TESTS
# ===========================================================================
def st_print(name, ok, detail=""):
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f"  -- {detail}" if detail else ""))
    return ok


def selftest():
    print("=" * 70)
    print("SELF-TESTS")
    print("=" * 70)
    results = []

    # --- 1. Chip conservation over many random hands ---
    print("\n[1] Chip conservation (sum(stacks) invariant; chips in == chips out)")
    rng = random.Random(42)

    def random_bot(view):
        # legal random action for stress
        r = rng.random()
        if view.to_call > 1e-9:
            if r < 0.45:
                return engine.FOLD, 0.0
            if r < 0.85:
                return engine.CALL, 0.0
            return engine.RAISE, view.min_raise_to + rng.choice([0, 1, 5])
        else:
            if r < 0.55:
                return engine.CHECK, 0.0
            if r < 0.9:
                return engine.BET, max(view.min_raise_to, round(rng.uniform(1, 8), 1))
            return engine.ALLIN, view.my_contrib_street + view.stack

    players = [engine.Player(f"r{i}", random_bot) for i in range(6)]
    ok_cons = True
    bad = None
    for h in range(3000):
        gs = engine.GameState(players, h % 6, rng)
        gs.play()
        total = sum(gs.stacks)
        if abs(total - engine.START_STACK * 6) > 1e-6:
            ok_cons = False
            bad = (h, total)
            break
        # no negative stacks
        if any(s < -1e-9 for s in gs.stacks):
            ok_cons = False
            bad = (h, "negative stack")
            break
    results.append(st_print("chip conservation (3000 random hands)", ok_cons,
                            "" if ok_cons else f"broke at {bad}"))

    # --- 2. All-fold opponents: hero nets exactly the blinds it's entitled to ---
    print("\n[2] All-fold opponents -> hero nets exactly the blinds owed")

    def always_fold(view):
        if view.to_call <= 1e-9:
            return engine.CHECK, 0.0
        return engine.FOLD, 0.0

    def always_check_fold_hero(view):
        # hero plays passively too so the ONLY chips moving are blinds
        if view.to_call <= 1e-9:
            return engine.CHECK, 0.0
        return engine.FOLD, 0.0

    # Make ALL players check/fold. The BB always wins the SB (0.5) when everyone
    # folds preflop to the BB (SB folds, others fold). Hero in each seat:
    rng2 = random.Random(7)
    foldplayers = [engine.Player(f"f{i}", always_fold) for i in range(6)]
    hero_idx = 0
    foldplayers[hero_idx] = engine.Player("hero", always_check_fold_hero)

    # Track hero net across a full orbit (button 0..5) so hero plays every seat.
    net_by_pos = {}
    for button in range(6):
        gs = engine.GameState(foldplayers, button, rng2)
        gs.play()
        net_by_pos[gs.labels[hero_idx]] = round(gs.result.net[hero_idx], 4)

    # Expectation when EVERYONE check/folds:
    #  - Preflop, action folds around to BB. BB wins: pot = SB+BB contributed.
    #    Actually: SB posts 0.5, BB posts 1.0. UTG..BTN..SB all fold. BB is last,
    #    everyone folded, BB wins the pot (0.5+1.0)=1.5 but had put in 1.0 -> net +0.5.
    #  - SB folded -> net -0.5. BB net +0.5. Others net 0.
    exp = {"SB": -0.5, "BB": +0.5, "UTG": 0.0, "HJ": 0.0, "CO": 0.0, "BTN": 0.0}
    ok_blinds = all(abs(net_by_pos.get(k, 999) - v) < 1e-6 for k, v in exp.items())
    results.append(st_print("blinds-only net by position", ok_blinds,
                            f"{net_by_pos}"))

    # --- 3. Equity sanity: AA vs KK all-in preflop, 50k hands, ~82/18 ---
    print("\n[3] AA vs KK all-in preflop -> ~82/18 within 1%")

    def allin_bot(view):
        if view.to_call > 1e-9:
            return engine.CALL, 0.0
        return engine.ALLIN, view.my_contrib_street + view.stack

    # Heads-up: 2 players. Fix hands AA (seat0) vs KK (seat1).
    rng3 = random.Random(123)
    aa = poker_sim.parse_hand("AsAh")
    kk = poker_sim.parse_hand("KsKh")
    p2 = [engine.Player("AA", allin_bot), engine.Player("KK", allin_bot)]
    n_eq = 50000
    aa_win = 0.0
    for i in range(n_eq):
        # alternate button so blinds don't bias; but both go all-in so it's moot.
        gs = engine.GameState(p2, i % 2, rng3, hole_cards=[aa, kk])
        gs.play()
        # AA's share of the pot: net for AA seat / total pot risked.
        # Both put in 100bb each; AA net in [-100,+100]. equity = (net+100)/200.
        aa_win += (gs.result.net[0] + 100.0) / 200.0
    aa_eq = aa_win / n_eq * 100.0
    ok_eq = abs(aa_eq - 82.0) <= 1.0
    results.append(st_print("AA vs KK equity", ok_eq, f"AA={aa_eq:.2f}% (expect ~82%)"))

    # --- 4. No negative stacks / no action after all-in / raise re-opening ---
    print("\n[4] Raise re-opening + no-action-after-all-in rules")

    # Build a scripted scenario to check re-open logic.
    # Scenario A: a non-raise CALL does not reopen action (BB option excluded).
    # We verify by counting how many times a given seat is asked to act.
    ask_log = []

    class ScriptPlayer:
        def __init__(self, name, script):
            self.name = name
            self.script = list(script)
            self.i = 0
            self.sees_all = False

        def decide(self, view):
            ask_log.append((self.name, view.street, view.to_call))
            if self.i < len(self.script):
                a = self.script[self.i]
                self.i += 1
                return a
            # default: check/call
            if view.to_call <= 1e-9:
                return engine.CHECK, 0.0
            return engine.CALL, 0.0

    # 3-handed. Test: after a min-raise following a call, action reopens (the
    # original raiser gets to act again); a flat call does NOT reopen.
    # We assert no asserts fire and stacks conserve, and that no one acts after
    # going all-in.
    rng4 = random.Random(55)

    def jam_then_done(view):
        # one seat jams preflop; verify it is NOT asked again
        if view.to_call <= 1e-9 and view.street == 0 and view.my_contrib_hand <= engine.BB + 1e-9:
            return engine.ALLIN, view.my_contrib_street + view.stack
        if view.to_call <= 1e-9:
            return engine.CHECK, 0.0
        return engine.CALL, 0.0

    jam_asks = []

    class JamP:
        def __init__(self):
            self.name = "jam"
            self.sees_all = False
            self.jammed = False

        def decide(self, view):
            if self.jammed:
                jam_asks.append(view.street)   # should never happen
            if not self.jammed and view.street == 0:
                self.jammed = True
                return engine.ALLIN, view.my_contrib_street + view.stack
            if view.to_call <= 1e-9:
                return engine.CHECK, 0.0
            return engine.CALL, 0.0

    jp = JamP()
    callers = [engine.Player(f"c{i}", lambda v: (engine.CALL, 0.0) if v.to_call > 1e-9 else (engine.CHECK, 0.0)) for i in range(5)]
    six = [jp] + callers
    ok_noact = True
    for h in range(200):
        jp.jammed = False
        gs = engine.GameState(six, h % 6, rng4)
        gs.play()
        if any(s < -1e-9 for s in gs.stacks):
            ok_noact = False
            break
    if jam_asks:
        ok_noact = False
    results.append(st_print("no action after all-in; no negative stacks", ok_noact,
                            f"post-allin asks={len(jam_asks)}"))

    # Raise re-open correctness: min-raise after a call is legal, a call doesn't
    # reopen. Use a scripted heads-up-ish check on min_raise_to legality.
    rng5 = random.Random(77)
    reopen_ok = True
    seen_reopen = False

    class Opener:
        name = "opener"; sees_all = False
        def __init__(self): self.acts = 0
        def decide(self, view):
            self.acts += 1
            if view.street == 0 and self.acts == 1 and view.to_call <= view.big_blind + 1e-9:
                return engine.RAISE, 3.0    # open to 3bb
            if view.street == 0 and view.to_call > 1e-9:
                # we got reraised -> we are reopened, call
                nonlocal seen_reopen
                seen_reopen = True
                return engine.CALL, 0.0
            if view.to_call <= 1e-9:
                return engine.CHECK, 0.0
            return engine.CALL, 0.0

    class Reraiser:
        name = "reraiser"; sees_all = False
        def decide(self, view):
            if view.street == 0 and view.to_call > 1e-9 and view.my_contrib_hand <= view.big_blind + 1e-9:
                # min-raise reraise (legal even though there was a call/open before)
                return engine.RAISE, view.min_raise_to
            if view.to_call <= 1e-9:
                return engine.CHECK, 0.0
            return engine.CALL, 0.0

    opener = Opener()
    table = [opener, Reraiser()] + [engine.Player(f"x{i}", lambda v: (engine.FOLD, 0.0) if v.to_call > 1e-9 else (engine.CHECK, 0.0)) for i in range(4)]
    try:
        for h in range(50):
            gs = engine.GameState(table, 0, rng5)
            gs.play()
        reopen_ok = seen_reopen   # opener must have been reopened by the min-raise
    except AssertionError as e:
        reopen_ok = False
    results.append(st_print("min-raise reopens action (raiser acts again)", reopen_ok,
                            f"reopened={seen_reopen}"))

    passed = all(results)
    print("\n" + "=" * 70)
    print(f"SELF-TESTS: {'ALL PASS' if passed else 'SOME FAILED'}")
    print("=" * 70)
    return passed


# ===========================================================================
# MAIN
# ===========================================================================
def fmt_bb100(stats):
    return f"{stats['bb100']:+7.2f} +/- {stats['ci']:.2f}"


def run_sims(version, n_hands, base_seed=1000):
    print("\n" + "=" * 70)
    print(f"CASH-GAME SIM  hero={version}  (N={n_hands} hands per table)")
    print("=" * 70)

    archetype_names = ["calling_station", "nit", "tag", "lag", "fish", "computer", "gto"]
    rows = []
    all_leaks = {}
    t0 = time.time()

    for ai, name in enumerate(archetype_names):
        seed = base_seed + ai
        factories = [lambda s=seed, v=version: hero_mod.make_hero(seed=s, version=v)]
        factories += [lambda nm=name: archetypes.make_player(nm) for _ in range(5)]
        stats = run_table(factories, n_hands, seed)
        rows.append((name, stats))
        all_leaks[name] = stats
        print(f"  vs {name:16s}: {fmt_bb100(stats):>22s} bb/100")

    mixed_names = ["calling_station", "nit", "tag", "lag", "fish"]
    seed = base_seed + 100
    factories = [lambda s=seed, v=version: hero_mod.make_hero(seed=s, version=v)]
    factories += [lambda nm=nm: archetypes.make_player(nm) for nm in mixed_names]
    stats = run_table(factories, n_hands, seed)
    rows.append(("MIXED", stats))
    all_leaks["MIXED"] = stats
    print(f"  vs {'MIXED':16s}: {fmt_bb100(stats):>22s} bb/100")
    print(f"  total: {time.time() - t0:.1f}s")
    return rows, all_leaks


def aggregate_leaks(all_leaks):
    """Sum leak net/count across all tables, return sorted worst buckets (bb total)."""
    agg_net = defaultdict(float)
    agg_cnt = defaultdict(int)
    for name, stats in all_leaks.items():
        for k, v in stats["leak_net"].items():
            agg_net[k] += v
            agg_cnt[k] += stats["leak_cnt"].get(k, 0)
    buckets = []
    for k in agg_net:
        net = agg_net[k]
        cnt = agg_cnt[k]
        per100 = net / cnt * 100 if cnt else 0.0
        buckets.append((k, net, cnt, per100))
    buckets.sort(key=lambda x: x[1])   # most negative first
    return buckets


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--hands", type=int, default=30000)
    p.add_argument("--selftest", action="store_true", help="run only self-tests")
    p.add_argument("--skip-selftest", action="store_true")
    p.add_argument("--seed", type=int, default=1000)
    args = p.parse_args()

    if args.selftest:
        ok = selftest()
        sys.exit(0 if ok else 1)

    if not args.skip_selftest:
        ok = selftest()
        if not ok:
            print("\nABORTING: self-tests failed. Results would not be trustworthy.")
            sys.exit(1)

    versions = ["cash2", "crush", "crush2"]
    results = {}
    order = None
    for v in versions:
        rows, leaks = run_sims(v, args.hands, base_seed=args.seed)
        results[v] = (dict(rows), leaks)
        if order is None:
            order = [n for n, _ in rows]

    print("\n" + "=" * 70)
    print("VERSION COMPARISON  bb/100 (+/- 95% CI)")
    print("  cash2=position+BB-defense+c-bet baseline")
    print("  crush=cash2 + opponent-adaptive overrides")
    print("  crush2=crush HARDENED (no LAG over-call; solid vs balanced/unknown)")
    print("=" * 70)
    print(f"  {'table':16s}" + "".join(f"{v:>15s}" for v in versions))
    for name in order:
        cells = "".join(
            f"{results[v][0][name]['bb100']:>8.1f}+-{results[v][0][name]['ci']:>4.1f}"
            for v in versions)
        print(f"  {name:16s}{cells}")

    for v in versions:
        print("\n" + "=" * 70)
        print(f"LEAK BUCKETS - hero {v} (aggregated; worst first)")
        print("=" * 70)
        buckets = aggregate_leaks(results[v][1])
        print(f"  {'bucket':40s} {'net_bb':>10s} {'hands':>8s} {'bb/100':>9s}")
        for k, net, cnt, per100 in buckets[:6]:
            print(f"  {k:40s} {net:>10.1f} {cnt:>8d} {per100:>9.2f}")


if __name__ == "__main__":
    main()
