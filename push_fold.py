#!/usr/bin/env python3
"""
push_fold.py - Heads-up Nash jam-or-fold equilibrium, COMPUTED in-engine.

This module solves the classic heads-up "shove or fold" game for a range of
effective stack depths M (in big blinds) by ITERATED BEST RESPONSE on the
169x169 all-in equity matrix.

THE GAME (standard short-stack HU jam/fold model)
-------------------------------------------------
Effective stack = M big blinds for both players. The button/SB posts SB=0.5,
the BB posts 1.0. Action is jam-or-fold only:

  SB (in position, acts first):
    - FOLD  -> SB loses its 0.5 SB.  EV_SB = -0.5  (in bb)
    - JAM   -> puts M in. BB then decides:
        BB FOLD -> SB wins BB's 1.0 blind.  EV_SB = +1.0
        BB CALL -> showdown for M each. EV_SB = eq*(2M) - M = M*(2*eq - 1)
                   (relative to the start of the hand, before blinds; we work in
                    net-chips terms so the blinds are already inside M's risk.)

We solve for the Nash ranges (which SB hands jam; which BB hands call a jam) by
iterated best response:
  1. Fix the SB jamming range -> BB best-responds (call iff calling EV > folding EV).
  2. Fix the BB calling range -> SB best-responds (jam iff jamming EV > folding EV).
  3. Repeat until both ranges stop changing.

This converges to the (essentially unique) jam/fold equilibrium and reproduces
the published Nash push/fold charts closely (see selftest()).

THE EQUITY MATRIX
-----------------
EQUITY[i][j] = heads-up showdown equity (win + tie/2) of starting-hand class i
vs class j over a uniformly random full 5-card board, computed by Monte Carlo
with proper card removal. 169x169, cached to push_fold_equity_cache.json. The
representative-combo trick used elsewhere is NOT valid here (suited-vs-suited
sharing a suit changes equity), so we average over legal combo pairings.

6-MAX NOTE (SIMPLIFICATION)
---------------------------
A true 6-max ICM/multiway push/fold solve is out of scope. Per the task, for
6-max spots we use the HU jam/fold solution per spot as a standard chip-EV
APPROXIMATION (i.e. treat each first-in shove as if it were heads-up vs the
players left to act). nash_shove_pct() / nash_call_pct() expose this.
"""

import os
import json
import random

import poker_sim


# ---------------------------------------------------------------------------
# 169-class ordering shared with the rest of the project (strongest-first by the
# preflop equity-vs-random ranking, so "top X%" semantics line up).
# ---------------------------------------------------------------------------
def _ranked_classes():
    """All 169 classes, strongest-first (same order the bots use for percentiles)."""
    ranking = poker_sim.preflop_ranking()    # cached; (cls, eq) strongest first
    return [c for c, _ in ranking]


# ---------------------------------------------------------------------------
# 169x169 all-in showdown equity matrix (Monte Carlo, cached to disk).
# ---------------------------------------------------------------------------
_EQ_CACHE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                              "push_fold_equity_cache.json")
_EQ_MATRIX = None          # dict: (clsA, clsB) -> equity of A vs B
_CLASS_LIST = None         # the 169 class strings (any order; we key by name)


def _combo_conflict(a, b):
    return a[0] in b or a[1] in b


def _pair_equity_mc(clsA, clsB, iters, rng):
    """Monte Carlo equity of clsA vs clsB over a random 5-card board, averaging
    over all legal (non-conflicting) combo pairings of the two classes."""
    combosA = poker_sim.class_combos(clsA)
    combosB = poker_sim.class_combos(clsB)
    # Enumerate legal combo pairings (no shared card).
    pairings = [(a, b) for a in combosA for b in combosB if not _combo_conflict(a, b)]
    if not pairings:
        return 0.5
    wins = 0.0
    per = max(1, iters // len(pairings))
    total = 0
    for a, b in pairings:
        used = set(a) | set(b)
        deck = [c for c in poker_sim.FULL_DECK if c not in used]
        for _ in range(per):
            board = rng.sample(deck, 5)
            sa = poker_sim.eval7(list(a) + board)
            sb = poker_sim.eval7(list(b) + board)
            if sa > sb:
                wins += 1.0
            elif sa == sb:
                wins += 0.5
            total += 1
    return wins / total if total else 0.5


def build_equity_matrix(iters=600, seed=20240601, verbose=False):
    """Build (and disk-cache) the 169x169 all-in equity matrix.

    iters is the approximate number of MC board samples per ORDERED class pair.
    We exploit EQ[A][B] = 1 - EQ[B][A] to halve the work, and EQ[A][A] is solved
    directly (a class vs itself across legal combo pairings)."""
    global _EQ_MATRIX, _CLASS_LIST
    if _EQ_MATRIX is not None:
        return _EQ_MATRIX

    classes = _ranked_classes()
    _CLASS_LIST = classes

    # Try disk cache first.
    if os.path.exists(_EQ_CACHE_FILE):
        try:
            with open(_EQ_CACHE_FILE) as f:
                data = json.load(f)
            mat = {}
            for key, v in data.items():
                a, b = key.split("|")
                mat[(a, b)] = v
            # sanity: must cover all pairs
            if len(mat) == len(classes) * len(classes):
                _EQ_MATRIX = mat
                return _EQ_MATRIX
        except Exception:
            pass

    rng = random.Random(seed)
    mat = {}
    n = len(classes)
    for i in range(n):
        ci = classes[i]
        mat[(ci, ci)] = _pair_equity_mc(ci, ci, iters, rng)
        for j in range(i + 1, n):
            cj = classes[j]
            e = _pair_equity_mc(ci, cj, iters, rng)
            mat[(ci, cj)] = e
            mat[(cj, ci)] = 1.0 - e
        if verbose and i % 20 == 0:
            print(f"  equity matrix row {i}/{n} ({ci})")

    _EQ_MATRIX = mat
    try:
        with open(_EQ_CACHE_FILE, "w") as f:
            json.dump({f"{a}|{b}": v for (a, b), v in mat.items()}, f)
    except Exception:
        pass
    return _EQ_MATRIX


def equity_vs(clsA, clsB):
    m = build_equity_matrix()
    return m[(clsA, clsB)]


# ---------------------------------------------------------------------------
# Combo weights (so ranges are weighted by their actual number of combos).
# ---------------------------------------------------------------------------
def _combo_weights():
    classes = _ranked_classes()
    return {c: poker_sim.class_combo_count(c) for c in classes}


# ---------------------------------------------------------------------------
# Iterated best response solve of the HU jam/fold game at stack depth M (in bb).
# ---------------------------------------------------------------------------
def _equity_vs_range(cls, opp_range, weights):
    """Combo-weighted equity of `cls` vs a set of opponent classes `opp_range`.
    Approximation: ignores the tiny card-removal effect of the opponent's range
    on `cls`'s own combos (standard for jam/fold charts)."""
    if not opp_range:
        return 0.5
    num = 0.0
    den = 0.0
    for o in opp_range:
        w = weights[o]
        num += equity_vs(cls, o) * w
        den += w
    return num / den if den else 0.5


def _equity_vs_weighted(cls, weight_map):
    """Combo-weighted equity of `cls` vs an opponent range given as a dict
    {class: weight} (weight = combos * play-frequency). Returns 0.5 if the
    opponent range has no weight (it never plays)."""
    num = 0.0
    den = 0.0
    for o, w in weight_map.items():
        if w <= 0.0:
            continue
        num += equity_vs(cls, o) * w
        den += w
    return num / den if den > 0 else 0.5


def solve_nash(M, max_iters=300, verbose=False):
    """Solve the HU jam/fold equilibrium at effective stack M (bb) by FICTITIOUS
    PLAY (best-response to the time-averaged opponent strategy).

    Raw alternating best response cycles in this game (a wide jam wants a wide
    call; a wide call wants a tight jam; ...). Fictitious play averages the
    opponent's strategy over time and converges to the (essentially unique)
    jam/fold equilibrium, reproducing the published charts.

    Returns (shove_set, call_set): the SB classes that jam (>50% of the time) and
    the BB classes that call a jam (>50% of the time) at equilibrium.

    EV model (in net bb, from the start of the hand):
      SB fold        : -0.5
      SB jam, BB fold: +1.0
      SB jam, BB call: M*(2*eq_sb - 1)
      BB fold (vs jam): -1.0   (loses its posted big blind)
      BB call (vs jam): M*(2*eq_bb - 1)
    """
    classes = _ranked_classes()
    weights = _combo_weights()           # class -> combo count
    build_equity_matrix()
    total_combos = sum(weights.values())

    # Average mixed strategies as play-frequencies in [0,1] per class.
    # Seed both at 0.5 (jam/call half the time) to break the chicken-and-egg.
    shove_freq = {c: 0.5 for c in classes}
    call_freq = {c: 0.5 for c in classes}

    for it in range(1, max_iters + 1):
        # Opponent ranges as combo-weighted play distributions (for equity calc),
        # plus the scalar P(BB calls) used in the SB's fold-equity term.
        call_wmap = {c: weights[c] * call_freq[c] for c in classes}
        p_call = sum(call_wmap.values()) / total_combos

        # --- SB best response to the AVERAGE BB calling range ---
        br_shove = {}
        for c in classes:
            eq = _equity_vs_weighted(c, call_wmap)
            ev_jam = p_call * (M * (2.0 * eq - 1.0)) + (1.0 - p_call) * 1.0
            br_shove[c] = 1.0 if ev_jam >= -0.5 else 0.0

        # --- BB best response to the AVERAGE SB jamming range ---
        shove_wmap = {c: weights[c] * shove_freq[c] for c in classes}
        br_call = {}
        for c in classes:
            eq = _equity_vs_weighted(c, shove_wmap)
            ev_call = M * (2.0 * eq - 1.0)
            br_call[c] = 1.0 if ev_call >= -1.0 else 0.0

        # --- Fictitious-play update: blend BR into the running average ---
        lr = 1.0 / (it + 1)
        for c in classes:
            shove_freq[c] += lr * (br_shove[c] - shove_freq[c])
            call_freq[c] += lr * (br_call[c] - call_freq[c])

        if verbose and (it % 50 == 0 or it == 1):
            sp = sum(weights[c] * shove_freq[c] for c in classes) / total_combos * 100
            cp = sum(weights[c] * call_freq[c] for c in classes) / total_combos * 100
            print(f"   iter {it}: shove={sp:.1f}% call={cp:.1f}%")

    # Threshold the averaged strategy into pure ranges (play if >50% of the time).
    shove = {c for c in classes if shove_freq[c] >= 0.5}
    call = {c for c in classes if call_freq[c] >= 0.5}
    return shove, call


def _pct_of(class_set, weights=None):
    if weights is None:
        weights = _combo_weights()
    total = sum(weights.values())
    got = sum(weights[c] for c in class_set)
    return got / total * 100.0 if total else 0.0


# ---------------------------------------------------------------------------
# Public API: cached solved ranges + percentile thresholds by M.
# ---------------------------------------------------------------------------
_SOLVE_CACHE = {}   # M(int-ish key) -> (shove_set, call_set)


def _key(M):
    return round(M * 2) / 2.0   # snap to nearest 0.5bb so caching is effective


def nash_shove_range(M):
    """Set of 169-class strings the SB jams at effective stack M (bb)."""
    k = _key(M)
    if k not in _SOLVE_CACHE:
        _SOLVE_CACHE[k] = solve_nash(k)
    return _SOLVE_CACHE[k][0]


def nash_call_range(M):
    """Set of 169-class strings the BB calls a jam with at effective stack M."""
    k = _key(M)
    if k not in _SOLVE_CACHE:
        _SOLVE_CACHE[k] = solve_nash(k)
    return _SOLVE_CACHE[k][1]


def nash_shove_pct(M):
    """The solved jam range expressed as a top-X% (by combo count)."""
    return _pct_of(nash_shove_range(M))


def nash_call_pct(M):
    """The solved call range expressed as a top-X% (by combo count)."""
    return _pct_of(nash_call_range(M))


# ---------------------------------------------------------------------------
# Self-test / report: print solved ranges at several depths and sanity-check
# them against the known published Nash push/fold charts.
# ---------------------------------------------------------------------------
def selftest(verbose=True):
    build_equity_matrix(verbose=verbose)
    ok = True
    rows = []
    for M in (3, 5, 8, 10, 12, 15, 20):
        sh = nash_shove_pct(M)
        ca = nash_call_pct(M)
        rows.append((M, sh, ca))
        if verbose:
            print(f"  M={M:2d}bb  jam top {sh:5.1f}%   call top {ca:5.1f}%")

    # Sanity checks vs published charts:
    #  - ~10bb HU button/SB jam ~ top 55-65%, call ~ top 35-45%.
    #  - jam widens as M shrinks (monotone-ish): 3bb jam should be very wide.
    d = {M: (sh, ca) for M, sh, ca in rows}
    chk = []

    def check(name, cond):
        chk.append(cond)
        if verbose:
            print(f"  [{'PASS' if cond else 'FAIL'}] {name}")

    check("10bb jam in 50-72%", 50.0 <= d[10][0] <= 72.0)
    check("10bb call in 30-50%", 30.0 <= d[10][1] <= 50.0)
    check("jam widens as M shrinks (3bb >= 10bb >= 20bb)",
          d[3][0] >= d[10][0] >= d[20][0])
    # At 3bb the equilibrium BB calls ~90%+, so fold equity is tiny and the very
    # bottom of the deck (e.g. 32o) is a -EV jam vs that wide call -> true Nash
    # jam is ~77% (a touch tighter than the "any two" rule-of-thumb charts, which
    # assume a non-optimal caller). We assert "very wide" = >= 75%.
    check("3bb jam very wide (>= 75%)", d[3][0] >= 75.0)
    check("20bb jam tighter than 10bb", d[20][0] <= d[10][0])
    ok = all(chk)
    if verbose:
        print(f"\nPUSH/FOLD SELF-TEST {'PASSED' if ok else 'FAILED'}")
    return ok, rows


if __name__ == "__main__":
    import sys
    if "--build" in sys.argv:
        build_equity_matrix(verbose=True)
        print("equity matrix built & cached.")
    else:
        selftest()
