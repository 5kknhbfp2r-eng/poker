#!/usr/bin/env python3
"""
lbr.py -- Local Best Response (LBR) exploiter: a fast, LOCAL measure of how
exploitable our HU strategy is, replacing slow/noisy Slumbot testing for the
patch-remeasure loop (GTO_CARD_PLAN.md Phase 0).

METHOD (DeepStack-style LBR, a LOWER BOUND on true exploitability):
  - The victim strategy is slumbot_hu.strategy_incr -- fully deterministic, so
    the exploiter can track the victim's EXACT hand range by simulating every
    combo through the observed actions.
  - At each decision the exploiter estimates the EV of fold / check-call and a
    few bet sizes (0.5 pot, 1 pot, all-in) against that range: fold-outs are
    computed EXACTLY (query the strategy per combo); showdown equity comes from
    Monte-Carlo runouts (exact enumeration on the turn, direct eval on river).
    After betting it assumes check/call-to-showdown (the "local" simplification).
  - Deals are seeded, so two strategy versions are compared on IDENTICAL deals
    (paired comparison -> tiny noise vs the Slumbot API loop).

Result units: exploiter's mean chips/hand == bb/100 (BB=100). POSITIVE = the
victim is exploitable by at least that much. Slumbot conventions throughout
(50/100 blinds, 20k stacks).

Usage:
  python lbr.py sanity                 # fold/station victims: known answers
  python lbr.py run 2000 20           # exploit our strategy: N hands, P procs
"""
import sys
import time
import math
import random
import multiprocessing as mp

import poker_sim
from slumbot_hu import (parse_action, strategy_incr, SB, BB, STACK)

RANK_CH = {r: poker_sim.RANKS[r - 2] for r in range(2, 15)}
N_RUNOUTS_PRE = 16      # 5-card runout samples preflop
N_RUNOUTS_FLOP = 24     # 2-card runout samples on the flop
MAX_RANGE_SAMPLE = 110  # combos sampled from the range for EV estimation
BET_FRACS = (0.5, 1.0)  # candidate bet sizes (pot fractions) + all-in


def card_str(c):
    return RANK_CH[c[0]] + poker_sim.SUITS[c[1]]


def cards_strs(cards):
    return [card_str(c) for c in cards]


# ---------------------------------------------------------------------------
# Victims (all take: hole cards as tuples, board tuples, action str, pos)
# ---------------------------------------------------------------------------
def victim_hu(hole, board, action, pos):
    return strategy_incr(cards_strs(hole), cards_strs(board), action, pos)


def victim_fold(hole, board, action, pos):
    a = parse_action(action)
    return "f" if a["last_bet_size"] > 0 else "k"


def victim_station(hole, board, action, pos):
    a = parse_action(action)
    return "c" if a["last_bet_size"] > 0 else "k"


VICTIMS = {"hu": victim_hu, "fold": victim_fold, "station": victim_station}

MIX_K = 8      # mix-grid resolution for querying the strategy's action DISTRIBUTION


def victim_dist(victim, hole, board, action, pos):
    """Action distribution for a combo, treating the strategy's mix as truly
    random (fair-adversary semantics): evaluate at MIX_K forced mix values.
    Deterministic victims (no _mix use) collapse to a single action."""
    import slumbot_hu as sh
    out = {}
    try:
        for i in range(MIX_K):
            sh._MIX_FORCE = (i + 0.5) / MIX_K
            incr = victim(hole, board, action, pos)
            out[incr] = out.get(incr, 0.0) + 1.0 / MIX_K
            if i == 0 and len(out) == 1 and not action:
                pass
    finally:
        sh._MIX_FORCE = None
    return out


# ---------------------------------------------------------------------------
# Equity matrix: my hand vs each combo, over runouts (no peeking at real board)
# ---------------------------------------------------------------------------
def equity_matrix(my_hole, board_now, combos, rng):
    need = 5 - len(board_now)
    used = set(my_hole) | set(board_now)
    deck = [c for c in poker_sim.FULL_DECK if c not in used]
    W = {}
    if need == 0:
        my = poker_sim.eval7(list(my_hole) + list(board_now))
        for o in combos:
            th = poker_sim.eval7(list(o) + list(board_now))
            W[o] = 1.0 if my > th else (0.5 if my == th else 0.0)
        return W
    if need == 1:
        runouts = [[c] for c in deck]
    else:
        n = N_RUNOUTS_PRE if need >= 5 else N_RUNOUTS_FLOP
        runouts = [rng.sample(deck, need) for _ in range(n)]
    acc = {o: 0.0 for o in combos}
    cnt = {o: 0 for o in combos}
    for run in runouts:
        fb = list(board_now) + run
        my = poker_sim.eval7(list(my_hole) + fb)
        rs = set(run)
        for o in combos:
            if o[0] in rs or o[1] in rs:
                continue
            th = poker_sim.eval7(list(o) + fb)
            acc[o] += 1.0 if my > th else (0.5 if my == th else 0.0)
            cnt[o] += 1
    for o in combos:
        W[o] = acc[o] / cnt[o] if cnt[o] else 0.5
    return W


# ---------------------------------------------------------------------------
# One LBR decision
# ---------------------------------------------------------------------------
def lbr_act(my_hole, board_now, action, st_state, range_w, contrib, victim, opp_pos, rng):
    """range_w: {combo: weight} -- the victim's SOFT (mixed-strategy) range."""
    slbt = st_state["street_last_bet_to"]
    lbs = st_state["last_bet_size"]
    my_pos = st_state["pos"]
    facing = lbs > 0
    to_call = lbs
    my_street = slbt - lbs if facing else slbt
    my_total = contrib[my_pos]
    my_stack = STACK - my_total
    pot = contrib[0] + contrib[1]

    live = [(o, w) for o, w in range_w.items()
            if o[0] not in board_now and o[1] not in board_now
            and o[0] not in my_hole and o[1] not in my_hole]
    if not live:
        return "c" if facing else "k"
    if len(live) > MAX_RANGE_SAMPLE:                 # weighted downsample
        combos_all = [o for o, _ in live]
        weights = [w for _, w in live]
        picks = rng.choices(combos_all, weights=weights, k=MAX_RANGE_SAMPLE)
        cnt = {}
        for o in picks:
            cnt[o] = cnt.get(o, 0) + 1
        live = list(cnt.items())                     # multiplicity = weight
    combos = [o for o, _ in live]
    wts = {o: w for o, w in live}
    wsum = sum(wts.values())

    W = equity_matrix(my_hole, board_now, combos, rng)
    eq_all = sum(wts[o] * W[o] for o in combos) / wsum

    evs = {}
    if facing:
        evs["f"] = 0.0
        evs["c"] = eq_all * (pot + to_call) - to_call
    else:
        evs["k"] = eq_all * pot

    # candidate bet/raise street-totals
    min_inc = max(lbs, BB)
    allin_T = my_street + my_stack
    targets = set()
    for frac in BET_FRACS:
        T = slbt + int(round(frac * (pot + to_call)))
        T = max(T, slbt + min_inc)
        targets.add(min(T, allin_T))
    targets.add(allin_T)

    for T in targets:
        if T <= slbt:
            continue
        d_me = T - my_street
        if d_me <= 0 or d_me > my_stack:
            continue
        prefix2 = action + f"b{T}"
        tot = 0.0
        for o in combos:
            dist = victim_dist(victim, o, board_now, prefix2, opp_pos)
            ev_o = 0.0
            for resp, p in dist.items():
                if resp == "f":
                    ev_o += p * pot
                elif resp == "c":
                    pf = pot + d_me + (T - slbt)
                    ev_o += p * (W[o] * pf - d_me)
                else:                            # raise to R: assume we call
                    R = int(resp[1:])
                    my_add = min(R - my_street, my_stack)
                    pf = pot + my_add + (R - slbt)
                    ev_o += p * (W[o] * pf - my_add)
            tot += wts[o] * ev_o
        evs[f"b{T}"] = tot / wsum

    return max(evs, key=evs.get)


# ---------------------------------------------------------------------------
# Play one LBR hand locally (Slumbot string conventions via parse_action)
# ---------------------------------------------------------------------------
def play_hand(victim, hand_seed, expl_pos):
    rng = random.Random(hand_seed)
    deck = list(poker_sim.FULL_DECK)
    rng.shuffle(deck)
    holes = {1: tuple(deck[0:2]), 0: tuple(deck[2:4])}   # pos1=SB/BTN, pos0=BB
    board5 = deck[4:9]
    vict_pos = 1 - expl_pos
    my_hole = holes[expl_pos]

    contrib = {0: BB, 1: SB}
    action = ""
    range_ = {(a, b): 1.0 for i, a in enumerate(poker_sim.FULL_DECK)
              for b in poker_sim.FULL_DECK[i + 1:]
              if a not in my_hole and b not in my_hole}
    dec_rng = random.Random(hand_seed ^ 0x5EED)

    folder = None
    last_bettor = None
    end_st = 0
    while True:
        st = parse_action(action)
        if "error" in st:
            raise RuntimeError(f"parse error: {action!r} {st}")
        if st["pos"] == -1:
            break
        actor = st["pos"]
        end_st = st["st"]
        board_now = tuple(board5[:(0, 3, 4, 5)[st["st"]]])
        if actor == vict_pos:
            incr = victim(holes[vict_pos], board_now, action, vict_pos)
            # SOFT range update: w *= P(observed action | combo) under the mix
            new_r = {}
            for o, w in range_.items():
                if o[0] in board_now or o[1] in board_now:
                    continue
                p = victim_dist(victim, o, board_now, action, vict_pos).get(incr, 0.0)
                if w * p > 1e-4:
                    new_r[o] = w * p
            range_ = new_r
        else:
            incr = lbr_act(my_hole, board_now, action, st, range_,
                           contrib, victim, vict_pos, dec_rng)
        prev_st = st["st"]
        action += incr
        ns = parse_action(action)
        if "error" in ns:
            raise RuntimeError(f"illegal move {incr!r} on {action!r}: {ns}")
        if incr == "c" or incr.startswith("b"):
            contrib[actor] = ns["total_last_bet_to"]
        if incr.startswith("b"):
            last_bettor = actor
        if incr == "f":
            folder = actor
        if ns["pos"] != -1 and ns["st"] > prev_st:
            action += "/"

    # leak-report metadata: (exploiter seat, pot type, end street, how it ended)
    nb_pre = action.split("/")[0].count("b")
    if folder == vict_pos:
        reason = "we-fold"
    elif folder == expl_pos:
        reason = "lbr-fold"
    elif last_bettor == expl_pos:
        reason = "sd-they-bet"     # showdown where LBR was last aggressor (we paid)
    elif last_bettor == vict_pos:
        reason = "sd-we-bet"       # showdown where WE were last aggressor
    else:
        reason = "sd-check"
    if folder is None:
        end_st = 3
    meta = (expl_pos, nb_pre, end_st, reason)

    # settle
    if folder is not None:
        win = 1 - folder
        net = contrib[folder] if win == expl_pos else -contrib[expl_pos]
        return net, meta
    me = poker_sim.eval7(list(my_hole) + board5)
    th = poker_sim.eval7(list(holes[vict_pos]) + board5)
    if me > th:
        return contrib[vict_pos], meta
    if me < th:
        return -contrib[expl_pos], meta
    return 0.0, meta


def worker(args):
    victim_name, seeds = args
    victim = VICTIMS[victim_name]
    out = []
    for s in seeds:
        out.append(play_hand(victim, s, s % 2))   # alternate exploiter seat
    return out


def _collect(victim_name, n, procs, seed0=1):
    t0 = time.time()
    seeds = list(range(seed0, seed0 + n))
    chunks = [seeds[i::procs] for i in range(procs)]
    if procs <= 1:
        recs = [x for c in chunks for x in worker((victim_name, c))]
    else:
        with mp.Pool(procs) as p:
            recs = [x for part in p.map(worker, [(victim_name, c) for c in chunks])
                    for x in part]
    return recs, time.time() - t0


def run(victim_name, n, procs, seed0=1):
    recs, dt = _collect(victim_name, n, procs, seed0)
    results = [r[0] for r in recs]
    k = len(results)
    mean = sum(results) / k
    var = sum((x - mean) ** 2 for x in results) / k
    ci = 1.96 * math.sqrt(var / k)
    print(f"LBR vs {victim_name}: +{mean:.2f} exploitability lower bound (bb/100) "
          f"+/- {ci:.2f}  [{k} hands, {dt:.0f}s, {k/dt:.1f} h/s]"
          if mean >= 0 else
          f"LBR vs {victim_name}: {mean:+.2f} bb/100 +/- {ci:.2f} "
          f"[{k} hands, {dt:.0f}s, {k/dt:.1f} h/s] (negative: LBR too weak here)")
    return mean, ci


def report(victim_name, n, procs, seed0=1):
    """Leak report: attribute LBR's winnings by (our seat, pot type, street, how
    the hand ended). Positive contribution = a bucket WE bleed in. Ranks the
    spot-families for TexasSolver alignment (GTO_CARD_PLAN Phase 1 step 4)."""
    recs, dt = _collect(victim_name, n, procs, seed0)
    k = len(recs)
    total = sum(r[0] for r in recs)
    POT = {0: "limp", 1: "SRP", 2: "3BP"}
    STREET = {0: "pre", 1: "flop", 2: "turn", 3: "river"}
    agg = {}
    for net, (expl_pos, nb, end_st, reason) in recs:
        seat = "we-BTN" if (1 - expl_pos) == 1 else "we-BB "
        key = (seat, POT.get(nb, "4BP+"), STREET[end_st], reason)
        s, c = agg.get(key, (0.0, 0))
        agg[key] = (s + net, c + 1)
    print(f"LEAK REPORT vs {victim_name}: {total/k:+.1f} bb/100 overall "
          f"[{k} hands, {dt:.0f}s]")
    print(f"  {'our seat':8s} {'pot':5s} {'street':6s} {'ending':12s} "
          f"{'bb/100':>8s} {'hands':>7s} {'%hands':>7s}")
    rows = sorted(agg.items(), key=lambda kv: -kv[1][0])
    for (seat, pot, stn, reason), (s, c) in rows:
        if abs(s / k) < 0.5:          # chips/hand == bb/100 contribution
            continue
        print(f"  {seat:8s} {pot:5s} {stn:6s} {reason:12s} "
              f"{s/k:>+8.1f} {c:>7d} {c/k*100:>6.1f}%")
    return rows


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "sanity":
        print("Expected: fold victim ~ +75 bb/100 (wins the blinds every hand);")
        print("station victim: large positive (pure value-betting prints).")
        run("fold", 400, 1)
        run("station", 300, 1)
    elif len(sys.argv) > 1 and sys.argv[1] == "run":
        n = int(sys.argv[2]) if len(sys.argv) > 2 else 2000
        procs = int(sys.argv[3]) if len(sys.argv) > 3 else 20
        run("hu", n, procs)
    elif len(sys.argv) > 1 and sys.argv[1] == "report":
        n = int(sys.argv[2]) if len(sys.argv) > 2 else 12000
        procs = int(sys.argv[3]) if len(sys.argv) > 3 else 22
        report("hu", n, procs)
