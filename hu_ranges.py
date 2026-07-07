#!/usr/bin/env python3
"""
hu_ranges.py -- Heads-up preflop GTO range tables (200bb, SB opens 2.25x).

Layer P of GTO_CARD_PLAN.md: chart-based preflop replacing heuristic percentiles.
ENCODED FROM THE VERIFIED RESEARCH SPEC (workflow hu-preflop-gto-ranges):
100bb published solver charts (Upswing 2.25x, 500z/Little charts, GTO Wizard
deep-stack articles), adjusted to 200bb in the direction the sources give
(stack-offs tighten to ~KK+; offsuit blocker 3-bets dropped; suited wheel aces
up). Aggregate targets: SB open 87%; BB defend 77% (3-bet 18%); SB vs 3-bet:
4-bet 5% / call 36% of opens; BB vs 4-bet: jam 3% / call 44% of 3-bets;
vs open-jam call {AA,KK}.

Class format matches hero.hand_class: 'AA', 'AKs', 'T9o' (high card first).

Spec grammar for _expand:
  "AA" / "T9s"      single class
  "22+"             pair and up
  "JJ-88"           pair range
  "A2s+"            same high card, kicker 2 up to (high-1)
  "K5o-K2o"         same high card, kicker range
  "T9s-54s"         run: both ranks step down (keeps the gap)
"""

RANKS = "23456789TJQKA"
_IDX = {c: i for i, c in enumerate(RANKS)}

ALL_CLASSES = ([r * 2 for r in RANKS] +
               [RANKS[i] + RANKS[j] + s
                for i in range(12, -1, -1) for j in range(i - 1, -1, -1)
                for s in ("s", "o")])


def _expand(spec):
    s = spec.strip()
    out = []
    if "-" in s:
        a, b = s.split("-")
        if len(a) == 2 and a[0] == a[1]:                     # pair range JJ-88
            hi, lo = _IDX[a[0]], _IDX[b[0]]
            return [RANKS[i] * 2 for i in range(lo, hi + 1)]
        suit = a[2]
        if a[0] == b[0]:                                      # kicker range K5o-K2o
            hi = a[0]
            k1, k2 = _IDX[a[1]], _IDX[b[1]]
            return [hi + RANKS[k] + suit for k in range(min(k1, k2), max(k1, k2) + 1)]
        # run T9s-54s (same gap, both step down)
        h1, l1, h2 = _IDX[a[0]], _IDX[a[1]], _IDX[b[0]]
        gap = h1 - l1
        assert _IDX[b[0]] - _IDX[b[1]] == gap, f"gap mismatch in {spec}"
        h = h1
        while h >= h2:
            out.append(RANKS[h] + RANKS[h - gap] + suit)
            h -= 1
        return out
    if s.endswith("+"):
        base = s[:-1]
        if len(base) == 2 and base[0] == base[1]:             # 22+
            return [RANKS[i] * 2 for i in range(_IDX[base[0]], 13)]
        hi, suit = base[0], base[2]                           # A2s+ : kicker up to hi-1
        return [hi + RANKS[k] + suit for k in range(_IDX[base[1]], _IDX[hi])]
    if len(s) == 2:                                           # pair
        return [s]
    return [s[0] + s[1] + s[2]]                               # single like A5s


def freqs(*groups):
    """groups: (freq, spec, spec, ...) -- later groups override earlier ones."""
    d = {}
    for g in groups:
        f = g[0]
        for sp in g[1:]:
            for cls in _expand(sp):
                d[cls] = f
    return d


def full(f):
    """Every one of the 169 classes at frequency f (for fallback-heavy nodes)."""
    return {c: f for c in ALL_CLASSES}


def combos(cls):
    return 6 if len(cls) == 2 else (4 if cls[2] == "s" else 12)


def agg_pct(d):
    """Combo-weighted aggregate frequency of a freq dict (% of all 1326)."""
    return sum(f * combos(c) for c, f in d.items()) / 1326.0 * 100.0


def rc(node, cls):
    """Two-action node -> (raise_freq, call_freq) for a class."""
    return node[0].get(cls, 0.0), node[1].get(cls, 0.0)


# ===========================================================================
# NODE 1: SB first-in (open 2.25x / fold). Spec: open 87%. Fallback = OPEN.
# ===========================================================================
SB_OPEN = {**full(1.0), **freqs(
    (0.0, "32o", "42o", "52o", "62o", "72o", "82o", "92o", "43o", "73o", "83o"),
    (0.5, "Q2o", "J3o-J2o", "T4o-T2o", "93o", "63o", "53o"),
)}

# ===========================================================================
# NODE 2: BB vs the 2.25x open. 3-bet to 10bb / call / fold.
# Spec: 3-bet 18% / call 59% / fold 23% (defend 77%). Fallback = CALL.
# ===========================================================================
_BB3 = freqs(
    (1.0, "88+", "ATs+", "AKo", "AQo", "KTs+", "QTs+", "JTs", "T9s", "T8s",
     "98s", "87s", "76s", "65s", "54s"),
    (0.75, "K9s", "Q9s", "J9s", "97s", "86s", "75s", "64s", "53s"),
    (0.6, "A5s-A4s"),
    (0.5, "A9s-A6s", "A3s-A2s", "K8s-K7s", "Q8s-Q7s", "J8s-J7s", "T7s",
     "96s", "85s", "74s", "63s", "43s", "KQo", "AJo", "77-44"),
    (0.35, "K6s-K5s", "Q6s-Q5s", "J6s"),
    (0.2, "K4s-K2s", "Q4s", "J5s", "T6s-T5s", "95s", "84s", "73s", "42s",
     "32s", "33-22"),
)
_BBC = {**full(1.0), **freqs(
    (0.0, "Q2o", "J4o-J2o", "T4o-T2o", "94o-92o", "84o-82o", "74o-72o",
     "63o-62o", "52o", "42o", "32o"),
    (0.5, "J5o", "T5o", "95o", "85o", "64o"),
    (0.25, "53o", "43o"),
)}
BB_VS_OPEN = (_BB3, _BBC)

# ===========================================================================
# NODE 3: SB vs the BB 3-bet (10bb): 4-bet ~2.3x / call / fold.
# Spec (of opens): 4-bet 5% / call 36% / fold 59%. Fallback = FOLD.
# ===========================================================================
_SB4 = freqs(
    (1.0, "QQ+", "AKs"),
    (0.75, "AKo"),
    (0.5, "AQs", "A5s-A4s"),
    (0.3, "A3s-A2s", "K6s-K5s"),
    (0.25, "A9o", "A8o", "Q5s-Q3s", "J5s", "T6s"),
    (0.2, "JJ", "TT", "QTo"),
)
_SBC = freqs(
    # pure calls + the remainder-to-call of every 4-bet mix (cascade caps at 1)
    (1.0, "99-22", "AJs-A6s", "KQs-K7s", "K4s-K2s", "QJs-Q6s", "JTs-J6s",
     "T9s-T7s", "98s-96s", "87s-85s", "76s-74s", "65s-64s", "54s-53s", "43s",
     "AQo", "KQo", "AJo", "KJo", "QJo", "ATo", "KTo", "JTo",
     "AKo", "AQs", "JJ", "TT", "A5s-A2s", "K6s-K5s", "A9o", "A8o", "QTo",
     "Q5s-Q3s", "J5s", "T6s"),
    (0.5, "Q2s", "K9o", "T9o", "98o", "63s"),
)
SB_VS_3BET = (_SB4, _SBC)

# ===========================================================================
# NODE 4: BB vs the 4-bet (~23bb): jam / call / fold.
# Spec (of 3-bets): jam 3% / call 44% / fold 53%. Fallback = FOLD.
# ===========================================================================
_BBJ = freqs(
    (0.5, "AA", "KK"),
    (0.15, "A5s-A4s"),
)
_BBJC = freqs(
    (1.0, "AA", "KK", "QQ", "JJ", "TT", "99", "AKs", "AKo", "AQs", "AJs", "ATs"),
    (0.75, "88", "KQs"),
    (0.6, "77-44"),
    (0.5, "33-22", "A9s-A6s", "A5s-A4s", "A3s-A2s", "QJs", "JTs"),
    (0.4, "KJs-KTs", "T9s", "98s-54s"),
    (0.25, "QTs", "T8s", "AQo"),
)
BB_VS_4BET = (_BBJ, _BBJC)

# ===========================================================================
# NODE 5: facing a jam-sized raise at 200bb: call {AA, KK} only (pot-odds
# computed: need ~49.75% vs the jam; only KK+ clears it vs any sane range).
# ===========================================================================
CALL_BIG = freqs(
    (1.0, "KK+"),
)

# ===========================================================================
# NODE 6: BB vs an SB limp: iso-raise to 3.5bb / check. Target ~48% (a limp
# caps the limper's range; the BB attacks it wide -- LBR leak report showed
# a passive 33% iso bled ~58 bb/100 to a relentless limper).
# ===========================================================================
BB_ISO = freqs(
    (1.0, "22+", "A2s+", "A2o+", "K5s+", "KTo+", "Q8s+", "QTo+", "J8s+",
     "JTo", "T8s+", "98s", "87s", "76s", "65s", "54s", "K9o"),
    (0.5, "K4s-K2s", "Q7s-Q2s", "J7s-J4s", "T7s-T5s", "97s-95s", "86s-85s",
     "75s-74s", "64s-63s", "53s", "43s", "K8o-K5o", "Q9o-Q7o", "J9o-J8o",
     "T9o-T7o", "98o-97o", "87o-86o", "76o-75o", "65o"),
)


if __name__ == "__main__":
    print("Aggregate frequencies (combo-weighted, % of all hands):")
    print(f"  SB open:            {agg_pct(SB_OPEN):5.1f}%   (spec 87)")
    print(f"  BB 3-bet:           {agg_pct(_BB3):5.1f}%   (spec 18)")
    d3, dc = BB_VS_OPEN
    defend = sum(min(1.0, d3.get(c, 0) + dc.get(c, 0)) * combos(c)
                 for c in ALL_CLASSES) / 1326 * 100
    print(f"  BB defend total:    {defend:5.1f}%   (spec 77)")
    print(f"  SB 4-bet (abs):     {agg_pct(_SB4):5.1f}%   (spec ~4.4 abs = 5% of opens)")
    print(f"  SB call vs 3bet:    {agg_pct(_SBC):5.1f}%   (abs; spec ~31 abs = 36% of opens)")
    print(f"  BB jam vs 4bet:     {agg_pct(_BBJ):5.1f}%   (abs)")
    print(f"  BB call vs 4bet:    {agg_pct(_BBJC):5.1f}%   (abs)")
    print(f"  call vs jam:        {agg_pct(CALL_BIG):5.1f}%")
    print(f"  BB iso vs limp:     {agg_pct(BB_ISO):5.1f}%")
