#!/usr/bin/env python3
"""
slumbot_hu.py -- play a HEADS-UP, HU-tuned TAG vs Slumbot (real near-Nash HUNL bot)
over its public API. NETWORKED + HEADS-UP ONLY -- deliberately separate from the
offline 6-max core (engine/hero/archetypes). Uses only stdlib (urllib).

Slumbot: blinds 50/100, 200bb (20000) stacks, reset each hand. Bet sizes in the
action string are the chips a player has put in *on that street*.

Usage:
  python slumbot_hu.py test            # 3 verbose hands (validate parsing/sizing)
  python slumbot_hu.py run 1000 6      # 1000 hands across 6 concurrent sessions
"""
import os
import sys
import json
import time
import math
import random
import threading
import urllib.request

# LBR hooks: _MIX_FORCE lets the exploiter query "what would this strategy do at
# mix value u" (to model the strategy as TRULY mixed rather than exploiting the
# deterministic hash).
_MIX_FORCE = None
# The coarse 5-tier solver modules (SRP/3BP flop+turn) measured a NET -19 bb/100 vs
# Slumbot (ON -59.5 vs OFF -40.3, 20k-each A/B, poker.2): 5 tiers range-average
# combos the solver splits. DEFAULT OFF to lock the clean -40 baseline; set HU_3BP=1
# to re-enable them for comparison. (v4 replaces them with finer equity buckets.)
USE_3BP = os.environ.get("HU_3BP") == "1"

# v4: solver-faithful FLOP play from hu_rules_v4.json, dispatched on the finer
# hu_buckets vocabulary (equity-octile x draw). Set HU_V4=1 to enable. Turn/river
# still use the v3 generic logic that produced the -40 baseline (clean single-var
# test of "do finer buckets let flop solver content help?").
USE_V4 = os.environ.get("HU_V4") == "1"
V4_MIN_W = 8.0            # cells thinner than this fall back to v3 generic
_V4_RULES = None


def _v4_rules():
    global _V4_RULES
    if _V4_RULES is None:
        with open("hu_rules_v4.json") as f:
            _V4_RULES = json.load(f)
    return _V4_RULES

import poker_sim
# prime the 169-class preflop ranking from the on-disk cache so hand_pctile works
with open("preflop_ranking_cache.json") as _f:
    poker_sim._PREFLOP_RANK_CACHE = [(c, e) for c, e in json.load(_f)]
import hero  # noqa: E402
import hu_ranges  # noqa: E402  (chart-based preflop, Layer P)
import hu_buckets  # noqa: E402  (v4 finer equity-vs-range buckets, Layer S)
import subprocess  # noqa: E402  (real-time river solver)
import tempfile  # noqa: E402

HOST = "https://slumbot.com/api"
NUM_STREETS = 4
SB = 50
BB = 100
STACK = 20000


# ---------------------------------------------------------------------------
# HTTP (stdlib)
# ---------------------------------------------------------------------------
def _post(endpoint, body):
    req = urllib.request.Request(f"{HOST}/{endpoint}",
                                 data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"},
                                 method="POST")
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def new_hand(token):
    return _post("new_hand", {"token": token} if token else {})


def act(token, incr):
    return _post("act", {"token": token, "incr": incr})


# ---------------------------------------------------------------------------
# Action parser (ported from Slumbot's official sample_api.py)
# ---------------------------------------------------------------------------
def parse_action(action):
    st = 0
    street_last_bet_to = BB
    total_last_bet_to = BB
    last_bet_size = BB - SB
    last_bettor = 0
    pos = 1
    sz = len(action)
    if sz == 0:
        return dict(st=st, pos=pos, street_last_bet_to=street_last_bet_to,
                    total_last_bet_to=total_last_bet_to, last_bet_size=last_bet_size,
                    last_bettor=last_bettor)
    check_or_call_ends_street = False
    i = 0
    while i < sz:
        if st >= NUM_STREETS:
            return {"error": "Unexpected error"}
        c = action[i]; i += 1
        if c == "k":
            if last_bet_size > 0:
                return {"error": "Illegal check"}
            if check_or_call_ends_street:
                if st < NUM_STREETS - 1 and i < sz:
                    if action[i] != "/":
                        return {"error": "Missing slash"}
                    i += 1
                if st == NUM_STREETS - 1:
                    pos = -1
                else:
                    pos = 0; st += 1
                street_last_bet_to = 0
                check_or_call_ends_street = False
            else:
                pos = (pos + 1) % 2
                check_or_call_ends_street = True
        elif c == "c":
            if last_bet_size == 0:
                return {"error": "Illegal call"}
            if total_last_bet_to == STACK:
                if i != sz:
                    for _ in range(st, NUM_STREETS - 1):
                        if i == sz or action[i] != "/":
                            return {"error": "Missing slash"}
                        i += 1
                if i != sz:
                    return {"error": "Extra characters at end of action"}
                return dict(st=NUM_STREETS - 1, pos=-1, street_last_bet_to=street_last_bet_to,
                            total_last_bet_to=total_last_bet_to, last_bet_size=0,
                            last_bettor=last_bettor)
            if check_or_call_ends_street:
                if st < NUM_STREETS - 1 and i < sz:
                    if action[i] != "/":
                        return {"error": "Missing slash"}
                    i += 1
                if st == NUM_STREETS - 1:
                    pos = -1
                else:
                    pos = 0; st += 1
                street_last_bet_to = 0
                check_or_call_ends_street = False
            else:
                pos = (pos + 1) % 2
                check_or_call_ends_street = True
            last_bet_size = 0
            last_bettor = -1
        elif c == "f":
            if last_bet_size == 0:
                return {"error": "Illegal fold"}
            return dict(st=st, pos=-1, street_last_bet_to=street_last_bet_to,
                        total_last_bet_to=total_last_bet_to, last_bet_size=last_bet_size,
                        last_bettor=last_bettor)
        elif c == "b":
            j = i
            while i < sz and "0" <= action[i] <= "9":
                i += 1
            if i == j:
                return {"error": "Missing bet size"}
            new_street_last_bet_to = int(action[j:i])
            new_last_bet_size = new_street_last_bet_to - street_last_bet_to
            last_bet_size = new_last_bet_size
            street_last_bet_to = new_street_last_bet_to
            total_last_bet_to += last_bet_size
            last_bettor = pos
            pos = (pos + 1) % 2
            check_or_call_ends_street = True
        else:
            return {"error": "Unexpected character in action"}
    return dict(st=st, pos=pos, street_last_bet_to=street_last_bet_to,
                total_last_bet_to=total_last_bet_to, last_bet_size=last_bet_size,
                last_bettor=last_bettor)


def _cards(lst):
    return poker_sim.parse_hand("".join(lst)) if len(lst) == 2 else poker_sim.parse_board("".join(lst))


# ---------------------------------------------------------------------------
# HU-tuned TAG  (faithful to TAG_CARD principles, widened for heads-up)
# ---------------------------------------------------------------------------
_STRONG = ("two_pair", "trips_set", "straight", "flush", "full_house", "quads", "straight_flush")
_PAIR = ("overpair", "top_pair_good_kick", "top_pair_weak_kick")
_MIDPAIR = ("mid_pair", "bottom_pair", "underpair")
_SET_PLUS = ("trips_set", "straight", "flush", "full_house", "quads", "straight_flush")


def _mix(cards_hole, cards_board, salt=0):
    """Deterministic per-spot mix in [0,1). Lets us hit target frequencies without
    an rng, so the strategy is balanced and reproducible (a poor-man's solver mix).
    FNV-style hash (NOT builtin hash()) so it is stable across processes/runs --
    required for exact range tracking in the LBR exploiter."""
    if _MIX_FORCE is not None:
        return _MIX_FORCE
    h = 2166136261
    for (r, s) in sorted(cards_hole) + sorted(cards_board):
        for v in (r, ord(s) if isinstance(s, str) else s):
            h = ((h ^ v) * 16777619) & 0xFFFFFFFF
    h = ((h ^ (salt + 1)) * 16777619) & 0xFFFFFFFF
    return (h % 100000) / 100000.0


def _texture(cards_board):
    """Coarse board texture for c-bet planning."""
    from collections import Counter
    rc = Counter(c[0] for c in cards_board)
    sc = Counter(c[1] for c in cards_board)
    ranks = sorted(set(rc))
    wheel = sorted(set(ranks + [1])) if 14 in ranks else ranks
    connected = any(b - a <= 2 for a, b in zip(wheel, wheel[1:]))
    return {
        "hi": max(rc), "paired": any(v >= 2 for v in rc.values()),
        "mono": max(sc.values()) >= 3, "twotone": max(sc.values()) == 2,
        "broadways": sum(1 for r in rc if r >= 10), "low": max(rc) <= 9,
        "connected": connected,
    }


def _v4_texbucket(tex):
    return ("mono" if tex["mono"] else "paired" if tex["paired"]
            else "wet" if (tex["twotone"] or tex["connected"]) else "dry")


def _v4_sample(dist, m, order):
    """Pick an action token from a distribution by cumulative deterministic mix m.
    On rounding-residual mass, fall through to the MODAL listed token (never a
    spurious all-in) -- fixes review finding E."""
    acc = 0.0
    for tok in order:
        acc += dist.get(tok, 0.0)
        if m < acc:
            return tok
    return max(order, key=lambda t: dist.get(t, 0.0))


def _v4_post(street, hole, board, tex, is_btn, facing, nb, to_call, pot,
             my_street, slbt, allin_target, raise_to):
    """v4 FLOP or TURN decision from the aggregated solver rules, or None to fall back
    to v3. Buckets the hero hand by equity-vs-the-arriving-range (the axis the solver
    splits on) and samples the solved distribution for (family,role,street,ctx,tex,bucket).

    The rules cover only the nodes we actually solved: a single-raised (srp) or one-3-bet
    (3bp) pot, hero LEADING (first to act) or DEFENDING a FIRST bet at the solved size
    (33% flop / 66% turn). Anything outside -- 4-bet+ pots, a RAISE of our own bet, or a
    bet larger than the solved size -- returns None so the v3 price-aware logic runs
    (findings A/B/C: face cells must not be applied off-node)."""
    family = "srp" if nb == 1 else "3bp" if nb == 2 else None
    if family is None:
        return None
    if facing:
        # face cells were aggregated ONLY from defending the solved FIRST bet size.
        # Don't apply them to a raise of our own bet (my_street>0) or a bigger bet.
        price = to_call / (pot + to_call) if (pot + to_call) else 1.0
        if my_street > 0 or price > (0.36 if street == "flop" else 0.34):
            return None
    role = "ip" if is_btn else "oop"
    ctx = "face" if facing else "lead"
    e, dl = hu_buckets.bucket(hole, board, family, is_btn)
    cell = (_v4_rules().get(family, {}).get(role, {}).get(street, {}).get(ctx, {})
            .get(_v4_texbucket(tex), {}).get(hu_buckets.bkey(e, dl)))
    if not cell or cell.get("w", 0.0) < V4_MIN_W:
        return None
    if facing:
        order = ("f", "c", "r", "ai")
    elif street == "flop":
        order = ("x", "bs", "bb", "ai")
    else:
        order = ("x", "bt", "ai")
    tok = _v4_sample(cell, _mix(hole, board, 91 if street == "flop" else 92), order)
    if tok == "x":
        return ("k",)
    if tok == "c":
        return ("c",)
    if tok == "f":
        return ("f",)
    if tok == "ai":
        return raise_to(allin_target)
    if tok == "bs":
        return raise_to(my_street + round(0.33 * pot))
    if tok == "bb":
        return raise_to(my_street + round(0.75 * pot))
    if tok == "bt":
        return raise_to(my_street + round(0.66 * pot))     # turn: single 66% barrel
    # "r": raise to the solver's raise size (60% pot; finding D)
    return raise_to(slbt + round(0.6 * (pot + to_call)))


# ---------------------------------------------------------------------------
# Real-time RIVER solver (v5): solve the ACTUAL river spot live instead of a
# bucketed lookup -- the machine analog of a pro interpolating to the exact
# situation. v1 handles hero's NON-facing river decisions (lead / stab), solved
# against the pot-type arrival ranges. Any error/timeout -> None -> v3 fallback,
# so it can only help or be neutral, never crash. Set HU_RTR=1 to enable.
USE_RTR = os.environ.get("HU_RTR") == "1"
_TS = r"C:/Users/explo/claude2/ts/TexasSolver-v0.2.0-Windows/console_solver.exe"
_TSDIR = r"C:/Users/explo/claude2/ts/TexasSolver-v0.2.0-Windows"
_RTR_TMP = os.path.join(tempfile.gettempdir(), "hu_rtr")
_RTR_CTR = [0]
_RTR_RNG = {}

_RIVER_PARAMS = """set_pot {pot}
set_effective_stack {stack}
set_board {board}
set_range_oop {oop}
set_range_ip {ip}
set_bet_sizes oop,river,bet,75
set_bet_sizes ip,river,bet,75
set_bet_sizes oop,river,raise,60
set_bet_sizes ip,river,raise,60
set_bet_sizes oop,river,allin
set_bet_sizes ip,river,allin
set_allin_threshold 0.67
set_raise_limit 2
build_tree
set_thread_num 3
set_accuracy 0.5
set_max_iteration 120
set_use_isomorphism 1
start_solve
set_dump_rounds 1
dump_result {out}
"""


def _river_ranges(family):
    if family not in _RTR_RNG:
        if family == "srp":
            oop, ip = hu_buckets._bb_flat_arrival(), hu_buckets._btn_open()
        else:
            oop, ip = hu_buckets._bb_3bet(), hu_buckets._btn_call_arrival()
        s = lambda d: ",".join(f"{c}:{f:.3f}" for c, f in sorted(d.items()) if f > 0.001)
        _RTR_RNG[family] = (s(oop), s(ip))
    return _RTR_RNG[family]


def _v5_river_live(hole, board, is_btn, facing, nb, pot, my_stack, my_street, raise_to,
                   allin_target):
    """Solve the live river; return hero's sampled action, or None to fall back to v3."""
    if facing or len(board) != 5:
        return None
    family = "srp" if nb == 1 else "3bp" if nb >= 2 else None
    if family is None:
        return None
    pot_bb = round(pot / 100.0, 1)
    stack_bb = round(my_stack / 100.0, 1)
    if stack_bb < 1.0 or pot_bb < 1.0:
        return None
    oop_s, ip_s = _river_ranges(family)
    board5 = ",".join(poker_sim.card_str(c) for c in board)
    os.makedirs(_RTR_TMP, exist_ok=True)
    n = _RTR_CTR[0]; _RTR_CTR[0] += 1
    tag = f"{os.getpid()}_{threading.get_ident()}_{n}"
    pf = os.path.join(_RTR_TMP, f"p_{tag}.txt")
    out = os.path.join(_RTR_TMP, f"o_{tag}.json")
    with open(pf, "w") as f:
        f.write(_RIVER_PARAMS.format(pot=pot_bb, stack=stack_bb, board=board5,
                                     oop=oop_s, ip=ip_s, out=out))
    try:
        subprocess.run([_TS, "--input_file", pf], cwd=_TSDIR, timeout=25,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        d = json.load(open(out))
    except Exception:
        return None
    finally:
        for p in (pf, out):
            try:
                os.remove(p)
            except OSError:
                pass
    # hero's decision node: OOP acts at the root; IP acts after OOP checks.
    node = d
    if is_btn:
        node = None
        for k, v in (d.get("childrens") or {}).items():
            if k.startswith("CHECK"):
                node = v; break
        if node is None:
            return None
    strat = node.get("strategy") or {}
    acts = strat.get("actions") or []
    per = strat.get("strategy") or {}
    cs0, cs1 = poker_sim.card_str(hole[0]), poker_sim.card_str(hole[1])
    probs = per.get(cs0 + cs1) or per.get(cs1 + cs0)
    if not probs:
        return None
    m = _mix(hole, board, 93)
    acc = 0.0
    tok = acts[-1]
    for a, p in zip(acts, probs):
        acc += p
        if m < acc:
            tok = a; break
    v = tok.split()[0]
    if v == "CHECK":
        return ("k",)
    if v == "ALLIN":
        return raise_to(allin_target)
    if v == "BET":
        return raise_to(my_street + round(0.75 * pot))
    return None


def hu_decide(hole_l, board_l, a, client_pos, rng):
    """Return one of: ('f',), ('k',), ('c',), ('b', street_total_target)."""
    st = a["st"]
    slbt = a["street_last_bet_to"]
    tlbt = a["total_last_bet_to"]
    lbs = a["last_bet_size"]
    facing = lbs > 0
    to_call = lbs if facing else 0
    my_street = slbt - lbs                 # chips I've put in THIS street
    my_total = tlbt - lbs                  # chips I've put in this hand
    my_stack = STACK - my_total
    pot = (tlbt) + (tlbt - lbs)            # current pot before my action
    is_btn = (client_pos == 1)

    allin_target = my_street + my_stack    # street-total if I jam

    def raise_to(target):
        min_inc = max(lbs, BB)
        min_target = slbt + min_inc
        t = max(target, min_target)
        if t >= allin_target:
            t = allin_target
        if t <= slbt:                      # can't legally raise -> just continue
            return ("c",) if facing else ("k",)
        return ("b", int(round(t)))

    # ---------------- PREFLOP (chart-based: hu_ranges.py -- Layer P) ----------------
    if st == 0:
        cls = hero.hand_class(_cards(hole_l))
        m = _mix(_cards(hole_l), [], 9)
        nb = a.get("n_bets_pre", 1 if slbt > BB else 0)
        if facing and to_call >= 0.6 * my_stack:          # facing a jam-sized raise
            return ("c",) if m < hu_ranges.CALL_BIG.get(cls, 0.0) else ("f",)
        if nb == 0:
            if is_btn:                                    # first in: open 2.25x or fold
                return raise_to(225) if m < hu_ranges.SB_OPEN.get(cls, 0.0) else ("f",)
            return raise_to(350) if m < hu_ranges.BB_ISO.get(cls, 0.0) else ("k",)
        if nb == 1:                                       # BB vs the open
            r, c = hu_ranges.rc(hu_ranges.BB_VS_OPEN, cls)
            if m < r:
                return raise_to(round(4.4 * slbt))        # 3-bet ~10bb
            return ("c",) if m < r + c else ("f",)
        if nb == 2:                                       # SB vs the 3-bet
            r, c = hu_ranges.rc(hu_ranges.SB_VS_3BET, cls)
            if m < r:
                return raise_to(round(2.3 * slbt))        # 4-bet
            return ("c",) if m < r + c else ("f",)
        if nb == 3:                                       # BB vs the 4-bet
            r, c = hu_ranges.rc(hu_ranges.BB_VS_4BET, cls)
            if m < r:
                return raise_to(allin_target)             # 5-bet jam
            return ("c",) if m < r + c else ("f",)
        return ("c",) if m < hu_ranges.CALL_BIG.get(cls, 0.0) else ("f",)

    # ---------------- POSTFLOP (v3: texture c-bets, BB check-raises, MDF defense) ----------------
    hole = _cards(hole_l); board = _cards(board_l)
    label, _ = hero.classify_made_hand(hole, board)
    outs = hero.count_draw_outs(hole, board)
    strong = label in _STRONG                 # two pair or better
    tp = label in _PAIR                        # top pair / overpair
    midpair = label in _MIDPAIR
    sd = outs >= 8                             # flush draw / OESD
    gs = 4 <= outs < 8                         # gutshot
    tex = _texture(board) if len(board) >= 3 else None

    # ---- v4 FLOP+TURN (solver-faithful, finer equity buckets; river stays v3) ----
    if USE_V4 and st in (1, 2) and tex is not None:
        d = _v4_post("flop" if st == 1 else "turn", hole, board, tex, is_btn, facing,
                     a.get("n_bets_pre", 0), to_call, pot, my_street, slbt,
                     allin_target, raise_to)
        if d is not None:
            return d

    # ---- v5 REAL-TIME RIVER (solve the live spot; None -> v3 fallback) ----
    if USE_RTR and st == 3 and not facing:
        d = _v5_river_live(hole, board, is_btn, facing, a.get("n_bets_pre", 0),
                           pot, my_stack, my_street, raise_to, allin_target)
        if d is not None:
            return d

    # ---- SRP TURN MODULE (solver-aligned follow-through of the flop stab) ----
    if USE_3BP and a.get("n_bets_pre", 0) == 1 and st == 2 and tex is not None:
        m5 = _mix(hole, board, 43)
        if is_btn and not facing:
            # stabber second-barrel after the flop stab was called (solver: barrel
            # tp/mid far more than our generic polarized line did)
            f = (0.77 if strong else 0.60 if tp else 0.72 if sd
                 else 0.50 if gs else 0.40 if midpair else 0.42)
            if m5 < f:
                return raise_to(my_street + round(0.66 * pot))
            return ("k",)
        if (not is_btn) and facing:
            # caller vs the turn barrel: generic thresholds already match the
            # solver here EXCEPT strong raises ~13% -- add that, else fall through
            if strong and m5 < 0.13 and to_call <= 0.8 * pot:
                return raise_to(slbt + round(0.8 * (pot + to_call)))
        # everything else falls through to the generic logic

    # ---- SRP FLOP MODULE (solver-aligned: 12-board sweep at 100bb) ----
    if USE_3BP and a.get("n_bets_pre", 0) == 1 and st == 1 and tex is not None:
        bucket = ("mono" if tex["mono"] else "paired" if tex["paired"]
                  else "wet" if (tex["twotone"] or tex["connected"]) else "dry")
        m4 = _mix(hole, board, 41)
        price = to_call / (pot + to_call) if facing else 0.0
        if is_btn and not facing:
            # IP stab after the BB checks: SMALL (33%) at very high frequency
            f = {"dry": {"s": 0.95, "t": 0.72, "m": 0.69, "d": 0.73, "a": 0.57},
                 "wet": {"s": 0.95, "t": 0.82, "m": 0.73, "d": 0.85, "a": 0.67},
                 "paired": {"s": 0.72, "t": 0.54, "m": 0.50, "d": 0.60, "a": 0.45},
                 "mono": {"s": 0.80, "t": 0.67, "m": 0.50, "d": 0.53, "a": 0.29}}[bucket]
            k = ("s" if strong else "t" if tp else "d" if (sd or gs)
                 else "m" if midpair else "a")
            if m4 < f[k]:
                return raise_to(my_street + round(0.33 * pot))
            return ("k",)
        if (not is_btn) and facing and price <= 0.30:
            # BB vs the small stab: fold ~nothing; x/r strong hands + some draws
            def xr():
                return raise_to(slbt + round(1.0 * (pot + to_call)))
            if strong:
                return xr() if m4 < 0.80 else ("c",)
            if sd:
                return xr() if m4 < 0.35 else ("c",)
            if tp:
                return xr() if m4 < 0.12 else ("c",)
            if midpair:
                return ("c",)
            if gs:
                return xr() if m4 < 0.25 else ("c",)
            return ("c",) if m4 < 0.70 else ("f",)      # air: call most, fold ~30%
        # bigger bets / other SRP flop lines fall through to the generic logic

    # ---- 3-BET POT TURN MODULE (solver-aligned; the flop module's follow-through) ----
    if USE_3BP and a.get("n_bets_pre", 0) >= 2 and st == 2 and tex is not None:
        bucket = ("mono" if tex["mono"] else "paired" if tex["paired"]
                  else "wet" if (tex["twotone"] or tex["connected"]) else "dry")
        m3 = _mix(hole, board, 37)
        price = to_call / (pot + to_call) if facing else 0.0
        if not is_btn and not facing:
            # OOP 3-bettor turn barrel after the flop c-bet was called
            f = (0.55 if strong or tp else 0.72 if sd else 0.45 if gs
                 else 0.28 if midpair else 0.30)
            if m3 < f:
                return raise_to(my_street + round(0.66 * pot))
            return ("k",)
        if is_btn and facing and price <= 0.38:
            # IP caller vs the turn barrel (solver freqs by flop texture)
            if strong:
                return raise_to(slbt + round(0.6 * (pot + to_call))) \
                    if m3 < 0.12 else ("c",)
            if tp:
                cf = 0.40 if bucket == "paired" else 0.85
                return ("c",) if m3 < cf else ("f",)
            if sd:
                cf = 0.55 if bucket == "mono" else 0.80
                return ("c",) if m3 < cf else ("f",)
            if midpair:
                cf = {"dry": 0.58, "wet": 0.44, "paired": 0.27, "mono": 0.24}[bucket]
                return ("c",) if m3 < cf else ("f",)
            if gs:
                return ("c",) if m3 < 0.30 else ("f",)
            return ("c",) if m3 < 0.14 else ("f",)
        if is_btn and facing:
            # jam-sized turn barrel: strong calls, tp mixes, else fold
            if strong:
                return ("c",)
            if tp:
                return ("c",) if m3 < 0.35 else ("f",)
            if sd and price <= 0.50:
                return ("c",) if m3 < 0.5 else ("f",)
            return ("f",)
        # other turn lines fall through to the generic logic below

    # ---- 3-BET POT FLOP MODULE (solver-aligned: TexasSolver 22-board sweep) ----
    if USE_3BP and a.get("n_bets_pre", 0) >= 2 and st == 1 and tex is not None:
        bucket = ("mono" if tex["mono"] else "paired" if tex["paired"]
                  else "wet" if (tex["twotone"] or tex["connected"]) else "dry")
        m3 = _mix(hole, board, 31)
        price = to_call / (pot + to_call) if facing else 0.0

        def bet3(frac):
            return raise_to(my_street + round(frac * pot))

        def raise3():
            return raise_to(slbt + round(0.6 * (pot + to_call)))

        if not is_btn and not facing:
            # OOP as the 3-BETTOR: small (25%) c-bet at solver frequency by texture
            f = {"dry": {"s": 0.92, "t": 0.92, "m": 0.86, "d": 0.95, "a": 0.82},
                 "paired": {"s": 0.87, "t": 0.89, "m": 0.80, "d": 0.85, "a": 0.75},
                 "wet": {"s": 0.78, "t": 0.75, "m": 0.55, "d": 0.74, "a": 0.53},
                 "mono": {"s": 0.67, "t": 0.69, "m": 0.55, "d": 0.65, "a": 0.35}}[bucket]
            k = ("s" if strong else "t" if tp else "d" if (sd or gs)
                 else "m" if midpair else "a")
            if m3 < f[k]:
                return raise_to(my_street + round(0.25 * pot))
            return ("k",)

        if not is_btn and facing:
            # OOP 3-bettor facing the IP stab after our check: x/r value+draws,
            # call mids, fold most air (solver: never fold strong/tp).
            if strong or tp:
                return raise3() if m3 < 0.35 else ("c",)
            if sd:
                return raise3() if m3 < 0.30 else ("c",)
            if midpair:
                return ("c",) if (price <= 0.45 or m3 < 0.5) else ("f",)
            if gs:
                return ("c",) if m3 < 0.55 else ("f",)
            return ("c",) if m3 < 0.18 else ("f",)     # air: mostly give up

        if is_btn and facing:
            # IP CALLER vs the c-bet -- the +128 leak node.
            if price <= 0.27:                          # small bet: never fold a pair
                if strong:
                    return raise3() if m3 < 0.50 else ("c",)
                if tp:
                    ftp = 0.26 if bucket == "paired" else 0.0
                    if m3 < ftp:
                        return ("f",)
                    return raise3() if m3 < ftp + 0.10 else ("c",)
                if midpair:
                    return raise3() if m3 < 0.05 else ("c",)
                if sd:
                    return raise3() if m3 < 0.18 else ("c",)
                if gs:
                    return raise3() if m3 < 0.15 else ("c",)
                cont = {"dry": 0.65, "mono": 0.75, "wet": 0.40, "paired": 0.35}[bucket]
                if m3 < cont * 0.13:                   # small air-raise slice
                    return raise3()
                return ("c",) if m3 < cont else ("f",)
            if price <= 0.42:                          # medium bet: tier discipline
                if strong:
                    return raise3() if m3 < 0.40 else ("c",)
                if tp or sd:
                    return ("c",)
                if midpair:
                    return ("c",) if m3 < 0.60 else ("f",)
                if gs:
                    return ("c",) if m3 < 0.35 else ("f",)
                return ("c",) if m3 < 0.12 else ("f",)
            # jam-sized: strong calls; tp mixes; big draws call on price; else fold
            if strong:
                return ("c",)
            if tp:
                return ("c",) if m3 < 0.40 else ("f",)
            if sd and price <= 0.50:
                return ("c",) if m3 < 0.60 else ("f",)
            return ("f",)

        if is_btn and not facing:
            # IP stab after the 3-bettor checks (solver: value big+small mix,
            # tp/mid small stabs, draws semi-bluff, air ~40%)
            if strong:
                return bet3(0.25) if m3 < 0.55 else bet3(0.75)
            if tp:
                return bet3(0.25) if m3 < 0.45 else ("k",)
            if sd or gs:
                if m3 < 0.35:
                    return bet3(0.25)
                return bet3(0.75) if m3 < 0.50 else ("k",)
            if midpair:
                return bet3(0.25) if m3 < 0.20 else ("k",)
            if m3 < 0.25:
                return bet3(0.25)
            return bet3(0.75) if m3 < 0.40 else ("k",)

    # ----- as the aggressor (checked to us / we hold the lead) -----
    if not facing:
        if not is_btn:                         # OOP non-raiser: check to the raiser
            return ("k",)
        m = _mix(hole, board, st)
        if st == 1:                            # FLOP c-bet BY TEXTURE
            bbadv = tex["mono"] or (tex["low"] and tex["connected"])
            dynamic = tex["broadways"] >= 2 or (tex["twotone"] and tex["connected"])
            if bbadv:                          # BB-favored board: check a lot
                if strong or sd or m < 0.15:
                    return raise_to(my_street + round(0.55 * pot))
                return ("k",)
            if dynamic:                        # polarized, bigger
                if strong or sd:
                    return raise_to(my_street + round(0.72 * pot))
                if (tp or gs) and m < 0.40:
                    return raise_to(my_street + round(0.72 * pot))
                if m < 0.22:
                    return raise_to(my_street + round(0.72 * pot))
                return ("k",)
            # dry / ace-high / paired: range advantage -> SMALL, HIGH frequency
            if strong or tp or sd or gs or m < 0.60:
                return raise_to(my_street + round(0.33 * pot))
            return ("k",)
        if st == 2:                            # TURN barrel (polarized)
            if strong or sd:
                return raise_to(my_street + round(0.70 * pot))
            if m < 0.33:                       # barrel some air, give up the rest
                return raise_to(my_street + round(0.70 * pot))
            return ("k",)
        # RIVER: thin value + a few bluffs (mixed). NOTE: an attempt to tighten
        # this (strong-only value, fewer bluffs, fold tp to big bets) measured
        # -138 vs Slumbot against -40 for this version -- the bluffs and thin
        # value EARN here; do not cut them without river solver data.
        if strong:
            return raise_to(my_street + round(0.72 * pot))
        if tp and m < 0.55:
            return raise_to(my_street + round(0.55 * pot))
        if not (strong or tp or midpair) and m < 0.25:
            return raise_to(my_street + round(0.72 * pot))
        return ("k",)

    # ----- as the defender (facing a bet) -----
    price = to_call / (pot + to_call)
    m = _mix(hole, board, st + 5)
    can_xr = (not is_btn) and st == 1 and tex is not None   # BB check-raises the flop
    if strong:
        if label in _SET_PLUS and to_call <= 0.8 * pot and m < 0.45:
            return raise_to(slbt + round(0.9 * (pot + to_call)))
        if label == "two_pair" and price > 0.55:
            return ("f",)                       # no-commit two pair vs a big bet/raise
        return ("c",)
    if tp:
        if st == 3:                                   # river: top pair = bluff-catcher
            return ("c",) if price <= 0.30 else ("f",)
        return ("c",) if price <= 0.42 else ("f",)    # flop/turn: call one street, fold big
    if sd:                                            # strong draw: semi-bluff-raise or peel
        if m < 0.28 and to_call <= 0.6 * pot:
            return raise_to(slbt + round(0.9 * (pot + to_call)))
        return ("c",) if price < 0.42 else ("f",)
    if midpair:
        if st == 3:
            return ("f",)                             # don't pay off rivers with 2nd/3rd pair
        return ("c",) if price <= 0.30 else ("f",)    # bluff-catch small bets (MDF), fold big
    if gs and price < 0.28 and st in (1, 2):
        return ("c",)
    if can_xr and gs and m < 0.12:                    # rare flop check-raise bluff (credibility)
        return raise_to(slbt + round(0.9 * (pot + to_call)))
    return ("f",)


def _to_incr(decision):
    if decision[0] == "b":
        return "b" + str(decision[1])
    return decision[0]


def strategy_incr(hole_l, board_l, action, client_pos):
    """THE single strategy entry point: (cards, action string, seat) -> incr string.
    Used identically by the Slumbot API harness and the local LBR exploiter, so both
    measure the same strategy. Fully deterministic."""
    a = parse_action(action)
    if "error" in a:
        raise RuntimeError(f"parse error on {action!r}: {a}")
    a["n_bets_pre"] = action.split("/")[0].count("b")   # preflop raise count (chart tier)
    d = hu_decide(hole_l, board_l, a, client_pos, None)
    if d[0] == "k" and a["last_bet_size"] > 0:
        d = ("f",)
    if d[0] == "c" and a["last_bet_size"] == 0:
        d = ("k",)
    return _to_incr(d)


def play_hand(token, rng, verbose=False):
    r = new_hand(token)
    token = r.get("token") or token
    rec = {}
    while True:
        if r.get("winnings") is not None:
            rec.update(w=r["winnings"], action=r.get("action", ""),
                       board=r.get("board", []))
            return token, r["winnings"], rec
        action = r.get("action", "")
        client_pos = r["client_pos"]
        hole = r["hole_cards"]; board = r["board"]
        rec.update(pos=client_pos, hole=hole)
        a = parse_action(action)
        if "error" in a:
            raise RuntimeError(f"parse error on {action!r}: {a}")
        if a["pos"] == -1:
            raise RuntimeError(f"pos -1 but no winnings; action={action!r}")
        incr = strategy_incr(hole, board, action, client_pos)
        if verbose:
            print(f"  pos={'BTN' if client_pos==1 else 'BB'} st={a['st']} "
                  f"hole={hole} board={board} action={action!r} "
                  f"to_call={a['last_bet_size']} -> {incr}")
        r = act(token, incr)
        token = r.get("token") or token


# ---------------------------------------------------------------------------
# Batch runner (threaded sessions) with durable incremental stats
# ---------------------------------------------------------------------------
def run(n, conc, outfile=None):
    lock = threading.Lock()
    results = []
    errors = []
    t0 = time.time()

    def worker(wid):
        token = None
        rng = random.Random(1000 + wid)
        local = 0
        while True:
            with lock:
                if len(results) >= n:
                    return
            try:
                token, w, rec = play_hand(token, rng)
            except Exception as e:
                token = None  # reset session and continue
                with lock:
                    errors.append(f"{type(e).__name__}: {str(e)[:100]}")
                continue
            with lock:
                results.append(w)
                if outfile:
                    with open(outfile, "a") as f:
                        f.write(json.dumps(rec) + "\n")
                k = len(results)
                if k % 100 == 0:
                    mean = sum(results) / k
                    var = sum((x - mean) ** 2 for x in results) / k
                    ci = 1.96 * math.sqrt(var) / math.sqrt(k)
                    print(f"  {k} hands | {mean:+.1f} chips/hand = {mean:+.2f} bb/100 "
                          f"+/- {ci:.2f} | {k/(time.time()-t0):.1f} hands/s", flush=True)
            local += 1

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(conc)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    k = len(results)
    mean = sum(results) / k
    var = sum((x - mean) ** 2 for x in results) / k
    ci = 1.96 * math.sqrt(var) / math.sqrt(k)
    # bb/100 == mean chips per hand (1bb=100 chips, per-100-hands cancels)
    print(f"\nFINAL: {mean:+.3f} bb/100 +/- {ci:.3f}  over {k} hands  "
          f"({time.time()-t0:.0f}s)")
    print(f"errors: {len(errors)}" + (f" | sample: {errors[:3]}" if errors else ""))


def _tokenize(action):
    toks, i = [], 0
    while i < len(action):
        ch = action[i]
        if ch == "/":
            i += 1
            continue
        if ch == "b":
            j = i + 1
            while j < len(action) and action[j].isdigit():
                j += 1
            toks.append((i, action[i:j]))
            i = j
        else:
            toks.append((i, ch))
            i += 1
    return toks


def report(fname):
    """Leak report over LOGGED Slumbot hands (same buckets as lbr.py report)."""
    recs = [json.loads(l) for l in open(fname) if l.strip().startswith("{")]
    POTN = {0: "limp", 1: "SRP", 2: "3BP"}
    STREET = {0: "pre", 1: "flop", 2: "turn", 3: "river"}
    agg = {}
    total = 0.0
    for rec in recs:
        action = rec.get("action", "")
        w = rec["w"]
        total += w
        my_pos = rec.get("pos", 0)
        folder = None
        last_bettor = None
        end_st = 0
        for idx, tok in _tokenize(action):
            st = parse_action(action[:idx])
            actor = st["pos"]
            if tok.startswith("b"):
                last_bettor = actor
            elif tok == "f":
                folder = actor
                end_st = st["st"]
        if folder is None:
            end_st = 3
        nb = action.split("/")[0].count("b")
        if folder == my_pos:
            reason = "we-fold"
        elif folder is not None:
            reason = "slum-fold"
        elif last_bettor is not None and last_bettor != my_pos:
            reason = "sd-they-bet"
        elif last_bettor == my_pos:
            reason = "sd-we-bet"
        else:
            reason = "sd-check"
        seat = "we-BTN" if my_pos == 1 else "we-BB "
        key = (seat, POTN.get(nb, "4BP+"), STREET[end_st], reason)
        s, c = agg.get(key, (0.0, 0))
        agg[key] = (s + w, c + 1)
    k = len(recs)
    print(f"SLUMBOT LEAK REPORT: {total/k:+.1f} bb/100 overall [{k} hands]")
    print(f"  {'our seat':8s} {'pot':5s} {'street':6s} {'ending':12s} "
          f"{'bb/100':>8s} {'hands':>7s} {'%hands':>7s}")
    for (seat, pot, stn, reason), (s, c) in sorted(agg.items(), key=lambda kv: kv[1][0]):
        if abs(s / k) < 0.5:
            continue
        print(f"  {seat:8s} {pot:5s} {stn:6s} {reason:12s} "
              f"{s/k:>+8.1f} {c:>7d} {c/k*100:>6.1f}%")


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "report":
        report(sys.argv[2])
        return
    if len(sys.argv) > 1 and sys.argv[1] == "test":
        rng = random.Random(7)
        tot = 0
        for h in range(3):
            print(f"--- hand {h} ---")
            _, w, _ = play_hand(None, rng, verbose=True)
            print(f"  winnings: {w}")
            tot += w
        print(f"total over 3 hands: {tot}")
        return
    if len(sys.argv) > 1 and sys.argv[1] == "run":
        n = int(sys.argv[2]) if len(sys.argv) > 2 else 500
        conc = int(sys.argv[3]) if len(sys.argv) > 3 else 6
        outfile = sys.argv[4] if len(sys.argv) > 4 else None
        run(n, conc, outfile)


if __name__ == "__main__":
    main()
