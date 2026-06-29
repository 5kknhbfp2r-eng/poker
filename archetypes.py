#!/usr/bin/env python3
"""
archetypes.py - Opponent archetypes for the cash-game stress test.

Each archetype is a decide(view) -> (action, amount) callback using FAST
hand-strength estimates:
  - Preflop: a "top X%" range derived from the 169-class equity-vs-random ranking
    (poker_sim.preflop_ranking()). "In range" => play.
  - Postflop: a made-hand class (via a light eval7-based classifier) bucketed into
    a strength score in [0,1].

All randomness is seeded for reproducibility. The gto_flavored bot uses a hash of
the situation (NOT random()) for its mixed strategy so it's deterministic.

Documented stat TARGETS are in comments per archetype (VPIP/PFR are approximate
calibration goals; the realized stats depend on the deal and opponents).

Seven archetypes:
  1. calling_station  VPIP~45 PFR~8
  2. nit              VPIP~12 PFR~10
  3. tag              VPIP~22 PFR~18
  4. lag              VPIP~32 PFR~26
  5. fish             VPIP~50 PFR~7
  6. gto_flavored     position-based opens, MDF defense, polarized, hash-mixed
  7. cheater_godmode  sees ALL hole cards, max-EV with perfect info (upper bound)
"""

import random
from collections import Counter

import poker_sim
import engine

# ---------------------------------------------------------------------------
# Preflop range membership via the 169-class ranking.
# build a set of classes that are in the "top X%".
# ---------------------------------------------------------------------------
_RANK_ORDER = None       # list of cls strongest-first
_CLASS_RANK_PCT = None   # cls -> cumulative top-% at which it becomes included


def _build_rank_tables():
    global _RANK_ORDER, _CLASS_RANK_PCT
    if _RANK_ORDER is not None:
        return
    ranking = poker_sim.preflop_ranking()    # cached
    _RANK_ORDER = [cls for cls, _ in ranking]
    total = sum(poker_sim.class_combo_count(c) for c in _RANK_ORDER)
    _CLASS_RANK_PCT = {}
    acc = 0
    for cls in _RANK_ORDER:
        acc += poker_sim.class_combo_count(cls)
        _CLASS_RANK_PCT[cls] = acc / total * 100.0   # cumulative percentile (top of class)


def hand_class(hole):
    (r1, s1), (r2, s2) = hole
    if r1 < r2:
        r1, s1, r2, s2 = r2, s2, r1, s1
    c1 = poker_sim.RANKS[r1 - 2]
    c2 = poker_sim.RANKS[r2 - 2]
    if r1 == r2:
        return c1 + c2
    return c1 + c2 + ("s" if s1 == s2 else "o")


def in_top_pct(hole, pct):
    """Is this hand within the top `pct`% of starting hands by combo count?"""
    _build_rank_tables()
    cls = hand_class(hole)
    # included if the class's cumulative percentile reaches <= pct
    # (we include the whole class if its start is within pct; using top-of-class
    #  cumulative <= pct + class-width is a fine approximation. Use a midpoint.)
    return _CLASS_RANK_PCT[cls] - poker_sim.class_combo_count(cls) / 1326 * 100.0 / 2 <= pct


def class_percentile(hole):
    _build_rank_tables()
    return _CLASS_RANK_PCT[hand_class(hole)]


# ---------------------------------------------------------------------------
# Postflop made-hand strength score in [0,1] (fast, eval7-based).
# ---------------------------------------------------------------------------
def made_strength(hole, board):
    """Coarse strength score 0..1 from the made-hand category + a little nuance."""
    if not board:
        return 0.0
    cat = poker_sim.eval7(hole + board)[0]
    # category baseline
    base = {
        0: 0.10,   # high card
        1: 0.45,   # one pair
        2: 0.70,   # two pair
        3: 0.82,   # trips/set
        4: 0.90,   # straight
        5: 0.93,   # flush
        6: 0.96,   # full house
        7: 0.99,   # quads
        8: 1.00,   # straight flush
    }[cat]
    if cat == 1:
        # nuance: top pair vs bottom pair
        full = Counter(c[0] for c in hole + board)
        pair_rank = max(r for r, c in full.items() if c >= 2)
        board_top = max(c[0] for c in board)
        if pair_rank >= board_top:
            base = 0.58   # top pair / overpair
        elif pair_rank <= min(c[0] for c in board):
            base = 0.35   # bottom pair
        else:
            base = 0.45
    return base


def has_draw(hole, board):
    """True if there's a flush draw or open-ended straight draw (8+ outs)."""
    cards = hole + board
    sc = Counter(c[1] for c in cards)
    if any(v == 4 for v in sc.values()):
        return True
    ranks = set(c[0] for c in cards)
    if 14 in ranks:
        ranks |= {1}
    windows4 = 0
    for low in range(1, 11):
        if len(set(range(low, low + 5)) & ranks) == 4:
            windows4 += 1
    return windows4 >= 2


# ---------------------------------------------------------------------------
# Small sizing helpers shared by archetypes.
# ---------------------------------------------------------------------------
def _pot_frac_bet(view, frac):
    """A 'bet to' total that is `frac` of the pot (for an open bet this street)."""
    amt = max(view.big_blind, round(frac * view.pot, 2))
    return min(view.my_contrib_street + view.stack, max(amt, view.min_raise_to))


def _raise_to(view, frac):
    """Raise to current_bet + frac*pot (clamped to legal min)."""
    target = view.current_bet + frac * (view.pot + view.to_call)
    target = round(target, 2)
    target = max(target, view.min_raise_to)
    return min(target, view.my_contrib_street + view.stack)


def _open_to(view, bb_mult=3.0):
    """Preflop open to bb_mult big blinds (plus 1bb per limper, approximated)."""
    target = round(bb_mult * view.big_blind, 2)
    target = max(target, view.min_raise_to)
    return min(target, view.my_contrib_street + view.stack)


def _all_in(view):
    return engine.ALLIN, view.my_contrib_street + view.stack


# ---------------------------------------------------------------------------
# Deterministic per-situation hash mix (for gto_flavored). No random().
# ---------------------------------------------------------------------------
def _situation_hash01(view, salt=0):
    key = (tuple(sorted(view.hole)), tuple(sorted(view.board)), view.street,
           round(view.pot, 1), round(view.to_call, 1), view.seat, salt)
    h = hash(key) & 0xFFFFFFFF
    return (h % 100000) / 100000.0


# ---------------------------------------------------------------------------
# Board-texture + blocker helpers used by the strong "gto" archetype.
# ---------------------------------------------------------------------------
def _board_wet(board):
    """True if the board is wet/coordinated (flush draw, paired, or connected).
    Wet boards => larger c-bet sizing; dry boards => small."""
    if len(board) < 3:
        return False
    suits = Counter(c[1] for c in board)
    two_suit = max(suits.values()) >= 2          # 2+ of a suit => flush draw live
    ranks = sorted(set(c[0] for c in board))
    if 14 in ranks:
        ranks = sorted(set(ranks + [1]))
    # connected: any two board ranks within 2 of each other
    connected = any(b - a <= 2 for a, b in zip(ranks, ranks[1:]))
    paired = any(v >= 2 for v in Counter(c[0] for c in board).values())
    return two_suit or connected or paired


def _has_flush_blocker(hole, board):
    """Do we hold a card of the most-present board suit (a flush blocker)?"""
    if len(board) < 3:
        return False
    suits = Counter(c[1] for c in board)
    top_suit, cnt = max(suits.items(), key=lambda kv: kv[1])
    if cnt < 2:
        return False
    return any(c[1] == top_suit for c in hole)


# ===========================================================================
# TOURNAMENT AWARENESS: short-stack push/fold (Phase 2).
#
# The cash archetypes play 100bb-deep cash poker at every depth. In a tournament
# stacks shorten, and a realistic player switches to push/fold when short. This
# shared gear runs FIRST in every archetype's decide(); it only fires when the
# effective stack M = stack/big_blind is short, so in a cash game (M ~ 100) it is
# a no-op and the existing cash logic is reached unchanged.
#
#   M < 12   : SHOVE-or-fold (no min-raise/limp). Shove a type-appropriate range
#              first-in; CALL a shove with a (type-appropriate) tighter range.
#   12 <= M < 25 : RAISE-or-fold (open-shove the strongest, otherwise a small
#              non-limp open; fold the rest). Limping is removed when short.
#
# Ranges are percentiles of the 169-class equity-vs-random ranking (lower pct =
# stronger). `shove_pct`/`call_pct` are the archetype's first-in shove width and
# its width for CALLING someone else's shove. Position/players-left widen the
# first-in shove (steal more on the button / short-handed). Returns an
# (action, amount) tuple, or None to fall through to the cash logic.
# ===========================================================================
def _short_stack_pushfold(view, shove_pct, call_pct, raise_open_pct=None):
    bb = view.big_blind
    if not bb:
        return None
    M = view.stack / bb
    if M >= 25.0:
        return None                      # deep (incl. all cash): use cash logic

    pct = class_percentile(view.hole)
    pos = view.position
    facing = view.to_call > 1e-9
    raised = view.current_bet > bb + 1e-9
    jam = (engine.ALLIN, view.my_contrib_street + view.stack)

    # later position / fewer players => shove wider (steal the blinds).
    posmult = {"BTN": 1.5, "SB": 1.35, "CO": 1.25, "HJ": 1.0,
               "BB": 1.0, "UTG": 0.75}.get(pos, 1.0)
    plmult = {2: 1.9, 3: 1.5, 4: 1.25, 5: 1.1}.get(view.players_left, 1.0)

    if M < 12.0:
        # SHOVE or FOLD. No limping, no min-raising.
        if raised:
            # facing a raise/shove: call off (jam) with the call range, else fold.
            return jam if pct <= min(75.0, call_pct) else (engine.FOLD, 0.0)
        # first-in (only blinds/limps in front): shove the (widened) shove range.
        width = min(90.0, shove_pct * posmult * plmult)
        if pct <= width:
            return jam
        return (engine.CHECK, 0.0) if not facing else (engine.FOLD, 0.0)

    # 12 <= M < 25: RAISE or FOLD (no limp). Shove the strongest; small-open the
    # rest of the opening range; fold otherwise.
    if raised:
        # vs a raise when 12-25bb: jam the call range (a 3-bet shove), else fold.
        return jam if pct <= min(60.0, call_pct) else (engine.FOLD, 0.0)
    open_pct = raise_open_pct if raise_open_pct is not None else shove_pct
    width = min(85.0, open_pct * posmult * plmult)
    if pct <= width:
        # open-shove the top slice; otherwise a small (2.2bb) raise -- never limp.
        if pct <= min(75.0, shove_pct * 0.6 * posmult):
            return jam
        target = max(view.min_raise_to, round(2.2 * bb, 2))
        return engine.RAISE, min(target, view.my_contrib_street + view.stack)
    return (engine.CHECK, 0.0) if not facing else (engine.FOLD, 0.0)


# ===========================================================================
# NASH push/fold gear (used by the strong "gto" archetype, and available to
# crushT2). Instead of hand-tuned shove/call constants, this consults the REAL
# heads-up Nash jam/fold equilibrium computed in push_fold.py (iterated best
# response on the 169x169 all-in equity matrix).
#
# 6-MAX SIMPLIFICATION (stated in the task): a true multiway/ICM short-stack
# solve is out of scope. We use the HU Nash solution per spot as a standard
# chip-EV approximation -- i.e. treat a first-in shove as heads-up against the
# blinds, then widen by position / players-left (fewer players left or later
# position => more dead money to win => shove wider). When CALLING a shove we use
# the HU Nash CALL range directly (a shove is effectively a heads-up confrontation
# already), tightened a touch when more players are left to act behind us.
# ===========================================================================
_push_fold_mod = None


def _nash():
    """Lazy import of push_fold (so the equity matrix is only built when a short
    stack actually needs it; it is disk-cached after the first build)."""
    global _push_fold_mod
    if _push_fold_mod is None:
        import push_fold
        _push_fold_mod = push_fold
    return _push_fold_mod


def _nash_pushfold(view):
    """Nash-equilibrium short-stack play for the 'gto' archetype.

    Returns an (action, amount) tuple, or None to fall through to cash logic
    (when the stack is deep, M >= 25bb)."""
    bb = view.big_blind
    if not bb:
        return None
    M = view.stack / bb
    if M >= 25.0:
        return None

    pf = _nash()
    pct = class_percentile(view.hole)
    pos = view.position
    facing = view.to_call > 1e-9
    raised = view.current_bet > bb + 1e-9
    jam = (engine.ALLIN, view.my_contrib_street + view.stack)

    # Solved HU Nash thresholds at this depth (as top-X% by combo count).
    shove_base = pf.nash_shove_pct(M)
    call_base = pf.nash_call_pct(M)

    # 6-max chip-EV approximation: widen the first-in shove in late position / when
    # few players remain (more fold equity, more dead blinds). These multipliers
    # are deliberately MILDER than the exploitable archetypes' (a solid reg does
    # not over-steal). The HU solve already prices the blinds; this only accounts
    # for extra fold equity vs the players left to act.
    posmult = {"BTN": 1.25, "SB": 1.15, "CO": 1.15, "HJ": 1.0,
               "BB": 1.0, "UTG": 0.85}.get(pos, 1.0)
    plmult = {2: 1.0, 3: 1.05, 4: 1.1, 5: 1.15}.get(view.players_left, 1.15)
    # (HU = 2 players left gets no widening: the solve IS heads-up.)

    if M < 12.0:
        if raised:
            # facing a jam/raise: call off with the Nash CALL range. Tighten a
            # touch when players remain behind (multiway risk the HU solve ignores).
            call_w = call_base * (1.0 if view.players_left <= 2 else 0.9)
            return jam if pct <= min(75.0, call_w) else (engine.FOLD, 0.0)
        width = min(92.0, shove_base * posmult * plmult)
        if pct <= width:
            return jam
        return (engine.CHECK, 0.0) if not facing else (engine.FOLD, 0.0)

    # 12 <= M < 25: raise-or-fold. Open-shove the strongest Nash-jam slice; small
    # non-limp open the rest of a Nash-width opening range; jam the Nash call range
    # as a 3-bet shove vs a raise.
    if raised:
        call_w = call_base * (1.0 if view.players_left <= 2 else 0.9)
        return jam if pct <= min(55.0, call_w) else (engine.FOLD, 0.0)
    width = min(85.0, shove_base * posmult * plmult)
    if pct <= width:
        if pct <= min(70.0, shove_base * 0.55 * posmult):
            return jam
        target = max(view.min_raise_to, round(2.2 * bb, 2))
        return engine.RAISE, min(target, view.my_contrib_street + view.stack)
    return (engine.CHECK, 0.0) if not facing else (engine.FOLD, 0.0)


# ===========================================================================
# 1. CALLING STATION  (VPIP~45, PFR~8)
#    Calls almost anything to showdown, rarely raises, very low fold-to-cbet.
# ===========================================================================
def calling_station(view):
    pct = class_percentile(view.hole)
    if view.street == 0:
        # Tournament short-stack gear: shoves rarely (~top 12%) but CALLS shoves
        # too light (~top 35%) -- sticky even when short. (No-op in cash, M~100.)
        ssa = _short_stack_pushfold(view, shove_pct=12.0, call_pct=35.0)
        if ssa is not None:
            return ssa
        # Plays ~top 45% preflop; raises only premiums (~top 8%).
        if pct <= 8 and view.to_call <= 3 * view.big_blind:
            return engine.RAISE, _open_to(view, 3.0)
        if pct <= 45:
            if view.to_call <= 0.15 * view.start_stack:   # calls most opens
                return (engine.CALL, 0.0) if view.to_call > 1e-9 else (engine.CHECK, 0.0)
            # only continues with very strong vs huge bets
            if pct <= 5:
                return engine.CALL, 0.0
            return engine.FOLD, 0.0
        if view.to_call <= 1e-9:
            return engine.CHECK, 0.0
        # very loose preflop: call small
        if view.to_call <= 2 * view.big_blind and pct <= 70:
            return engine.CALL, 0.0
        return engine.FOLD, 0.0

    # postflop: sticky. Calls down with any pair/draw; rarely raises.
    s = made_strength(view.hole, view.board)
    if view.to_call <= 1e-9:
        # checks most; bets only strong (no aggression mostly)
        if s >= 0.82:
            return engine.BET, _pot_frac_bet(view, 0.5)
        return engine.CHECK, 0.0
    # facing a bet: sticky but NOT suicidal. The continue-range shrinks as the bet
    # grows relative to the pot. A real station calls too much but does not ship
    # 100bb with bottom pair every hand.
    bet_frac = view.to_call / max(view.pot - view.to_call, 1e-9)  # bet as frac of pot-before-call
    draw = has_draw(view.hole, view.board)
    if s >= 0.70:                       # two pair or better: stacks off, calls any size
        return engine.CALL, 0.0
    if s >= 0.58:                       # top pair / overpair: calls up to ~pot-sized
        return (engine.CALL, 0.0) if bet_frac <= 1.05 else (engine.FOLD, 0.0)
    if s >= 0.40 or draw:               # weak pair / draw: calls up to ~half pot (sticky)
        return (engine.CALL, 0.0) if bet_frac <= 0.60 else (engine.FOLD, 0.0)
    if bet_frac <= 0.25:                # air: only calls tiny stabs
        return engine.CALL, 0.0
    return engine.FOLD, 0.0


# ===========================================================================
# 2. NIT  (VPIP~12, PFR~10)
#    Only premiums, folds to aggression, value-bets strong only.
# ===========================================================================
def nit(view):
    pct = class_percentile(view.hole)
    if view.street == 0:
        # Tournament short-stack gear: shove ~top 10%, call a shove ~top 7% (tight).
        ssa = _short_stack_pushfold(view, shove_pct=10.0, call_pct=7.0)
        if ssa is not None:
            return ssa
        if pct <= 10:
            if view.to_call <= 1e-9 or view.to_call <= view.big_blind:
                return engine.RAISE, _open_to(view, 3.0)
            # facing a raise: only the very top continues / 4-bets
            if pct <= 3:
                return engine.RAISE, _raise_to(view, 1.0)
            if pct <= 8 and view.to_call <= 0.12 * view.start_stack:
                return engine.CALL, 0.0
            return engine.FOLD, 0.0
        if pct <= 12 and view.to_call <= view.big_blind + 1e-9:
            return engine.CALL, 0.0   # occasionally limps a small pair
        if view.to_call <= 1e-9:
            return engine.CHECK, 0.0
        return engine.FOLD, 0.0

    s = made_strength(view.hole, view.board)
    if view.to_call <= 1e-9:
        if s >= 0.58:   # value-bets top pair+
            return engine.BET, _pot_frac_bet(view, 0.6)
        return engine.CHECK, 0.0
    # facing aggression: continues only with strong made hands
    if s >= 0.70:
        return engine.CALL, 0.0
    if s >= 0.58 and view.to_call <= 0.4 * view.pot:
        return engine.CALL, 0.0
    return engine.FOLD, 0.0


# ===========================================================================
# 3. TAG  (VPIP~22, PFR~18)
#    Positional opens, c-bets ~half, folds when clearly beat, occasional bluff.
# ===========================================================================
def tag(view):
    pct = class_percentile(view.hole)
    pos = view.position
    if view.street == 0:
        # Tournament short-stack gear: Nash-ish, shove ~top 18% (wider late),
        # call a shove ~top 12%.
        ssa = _short_stack_pushfold(view, shove_pct=18.0, call_pct=12.0)
        if ssa is not None:
            return ssa
        # position-based opening range
        open_pct = {"UTG": 14, "HJ": 17, "CO": 22, "BTN": 30, "SB": 24, "BB": 22}.get(pos, 18)
        if view.to_call <= view.big_blind + 1e-9:
            if pct <= open_pct:
                return engine.RAISE, _open_to(view, 2.5)
            if view.to_call <= 1e-9:
                return engine.CHECK, 0.0
            return engine.FOLD, 0.0
        # facing a raise: 3-bet premiums, call good hands, fold the rest
        if pct <= 5:
            return engine.RAISE, _raise_to(view, 1.0)
        if pct <= 12 and view.to_call <= 0.12 * view.start_stack:
            return engine.CALL, 0.0
        return engine.FOLD, 0.0

    s = made_strength(view.hole, view.board)
    drawing = has_draw(view.hole, view.board)
    if view.to_call <= 1e-9:
        # c-bet ~half pot with value or as a semi-bluff some of the time
        if s >= 0.55:
            return engine.BET, _pot_frac_bet(view, 0.5)
        if drawing:
            return engine.BET, _pot_frac_bet(view, 0.5)
        # occasional pure bluff
        if (hash((tuple(sorted(view.hole)), tuple(sorted(view.board)))) % 100) < 12:
            return engine.BET, _pot_frac_bet(view, 0.5)
        return engine.CHECK, 0.0
    # facing a bet: continue with decent made hands / draws, fold weak
    if s >= 0.70:
        if s >= 0.82 and view.to_call <= 0.6 * view.pot:
            return engine.RAISE, _raise_to(view, 0.8)
        return engine.CALL, 0.0
    if s >= 0.55 and view.to_call <= 0.5 * view.pot:
        return engine.CALL, 0.0
    if drawing:
        # pot-odds-ish call
        price = view.to_call / (view.pot + view.to_call)
        if price < 0.33:
            return engine.CALL, 0.0
    return engine.FOLD, 0.0


# ===========================================================================
# 4. LAG  (VPIP~32, PFR~26)
#    Aggressive, 3-bets light, bluffs a fair amount.
# ===========================================================================
def lag(view):
    pct = class_percentile(view.hole)
    pos = view.position
    if view.street == 0:
        # Tournament short-stack gear: shove ~top 30% (aggressive), call light (~14%).
        ssa = _short_stack_pushfold(view, shove_pct=30.0, call_pct=14.0)
        if ssa is not None:
            return ssa
        open_pct = {"UTG": 22, "HJ": 26, "CO": 32, "BTN": 42, "SB": 36, "BB": 32}.get(pos, 30)
        if view.to_call <= view.big_blind + 1e-9:
            if pct <= open_pct:
                return engine.RAISE, _open_to(view, 2.5)
            if view.to_call <= 1e-9:
                return engine.CHECK, 0.0
            return engine.FOLD, 0.0
        # facing a raise: 3-bet light (value + bluffs), call medium
        if pct <= 8:
            return engine.RAISE, _raise_to(view, 1.1)
        # light 3-bet bluff some % of hands in range
        if pct <= 30 and (hash((tuple(sorted(view.hole)), view.seat)) % 100) < 20:
            return engine.RAISE, _raise_to(view, 1.1)
        if pct <= 22 and view.to_call <= 0.13 * view.start_stack:
            return engine.CALL, 0.0
        return engine.FOLD, 0.0

    s = made_strength(view.hole, view.board)
    drawing = has_draw(view.hole, view.board)
    if view.to_call <= 1e-9:
        if s >= 0.55 or drawing:
            return engine.BET, _pot_frac_bet(view, 0.66)
        # bluff a fair amount
        if (hash((tuple(sorted(view.hole)), tuple(sorted(view.board)), view.street)) % 100) < 30:
            return engine.BET, _pot_frac_bet(view, 0.66)
        return engine.CHECK, 0.0
    if s >= 0.70:
        if view.to_call <= 0.8 * view.pot:
            return engine.RAISE, _raise_to(view, 1.0)
        return engine.CALL, 0.0
    if s >= 0.50 and view.to_call <= 0.7 * view.pot:
        return engine.CALL, 0.0
    if drawing:
        price = view.to_call / (view.pot + view.to_call)
        if price < 0.4:
            # semi-bluff raise sometimes
            if (hash((tuple(sorted(view.hole)), view.pot)) % 100) < 25 and view.to_call <= 0.5 * view.pot:
                return engine.RAISE, _raise_to(view, 1.0)
            return engine.CALL, 0.0
    # bluff-raise occasionally vs small bets
    if view.to_call <= 0.33 * view.pot and (hash((view.seat, view.pot, view.street)) % 100) < 12:
        return engine.RAISE, _raise_to(view, 1.0)
    return engine.FOLD, 0.0


# ===========================================================================
# 5. FISH  (VPIP~50, PFR~7)
#    Any two, passive, sticky, min-bets/limps.
# ===========================================================================
def fish(view):
    pct = class_percentile(view.hole)
    if view.street == 0:
        # Tournament short-stack gear: shoves only ~top 8%, but calls shoves too
        # much (~top 40%) -- sticky/stationy even when short.
        ssa = _short_stack_pushfold(view, shove_pct=8.0, call_pct=40.0)
        if ssa is not None:
            return ssa
        # limps a ton, raises only big premiums (rarely)
        if pct <= 6 and view.to_call <= view.big_blind + 1e-9:
            return engine.RAISE, _open_to(view, 3.0)
        if pct <= 50:
            if view.to_call <= 1e-9:
                return engine.CHECK, 0.0
            if view.to_call <= 3 * view.big_blind:
                return engine.CALL, 0.0   # calls limps and small raises
            if pct <= 12 and view.to_call <= 0.1 * view.start_stack:
                return engine.CALL, 0.0
            return engine.FOLD, 0.0
        if view.to_call <= 1e-9:
            return engine.CHECK, 0.0
        if view.to_call <= view.big_blind + 1e-9 and pct <= 75:
            return engine.CALL, 0.0   # any-two limpy
        return engine.FOLD, 0.0

    s = made_strength(view.hole, view.board)
    if view.to_call <= 1e-9:
        # min-bets strong-ish hands, checks otherwise (passive)
        if s >= 0.70:
            return engine.BET, max(view.big_blind, view.min_raise_to)   # min-bet
        return engine.CHECK, 0.0
    # facing a bet: very sticky but caps the stack-off. Fish call too much but
    # won't ship 100bb with bottom pair every time (stickier than the station).
    bet_frac = view.to_call / max(view.pot - view.to_call, 1e-9)
    draw = has_draw(view.hole, view.board)
    if s >= 0.70:                       # two pair+: calls any size
        return engine.CALL, 0.0
    if s >= 0.58:                       # top pair: calls up to ~1.25x pot (stickier)
        return (engine.CALL, 0.0) if bet_frac <= 1.25 else (engine.FOLD, 0.0)
    if s >= 0.40 or draw:               # weak pair / draw: calls up to ~0.75 pot
        return (engine.CALL, 0.0) if bet_frac <= 0.75 else (engine.FOLD, 0.0)
    if bet_frac <= 0.30:                # air: calls small stabs
        return engine.CALL, 0.0
    return engine.FOLD, 0.0


# ===========================================================================
# 6. GTO_FLAVORED
#    "Heuristic GTO approximation, NOT a true solver."
#    - position-based open ranges
#    - ~33%-pot c-bets at a balanced frequency
#    - defends via MDF: continue 1/(1+s) of range vs a bet of size s (s in pot frac)
#    - polarized value + bluffs; mixes deterministically via a situation hash
# ===========================================================================
def gto_flavored(view):
    """Heuristic GTO approximation, NOT a true solver.

    Uses MDF (minimum-defense frequency) to decide continue %, a balanced c-bet
    frequency, and a deterministic hash for all mixed decisions (reproducible).
    """
    pct = class_percentile(view.hole)
    pos = view.position
    mix = _situation_hash01(view)

    if view.street == 0:
        # Tournament short-stack gear: Nash-ish reg, shove ~top 18%, call ~top 12%.
        ssa = _short_stack_pushfold(view, shove_pct=18.0, call_pct=12.0)
        if ssa is not None:
            return ssa
        open_pct = {"UTG": 16, "HJ": 19, "CO": 25, "BTN": 34, "SB": 28, "BB": 24}.get(pos, 22)
        if view.to_call <= view.big_blind + 1e-9:
            if pct <= open_pct:
                return engine.RAISE, _open_to(view, 2.5)
            return (engine.CHECK, 0.0) if view.to_call <= 1e-9 else (engine.FOLD, 0.0)
        # facing a raise: 3-bet polarized (top value + some bluffs), call linear
        if pct <= 5:
            return engine.RAISE, _raise_to(view, 1.0)
        if pct <= 35 and mix < 0.10:    # bluff 3-bet from the back of range
            return engine.RAISE, _raise_to(view, 1.0)
        if pct <= 14 and view.to_call <= 0.12 * view.start_stack:
            return engine.CALL, 0.0
        return engine.FOLD, 0.0

    s = made_strength(view.hole, view.board)
    drawing = has_draw(view.hole, view.board)

    if view.to_call <= 1e-9:
        # balanced c-bet: ~33% pot, value + bluff. Bet value always-ish, bluffs at
        # a frequency that keeps us roughly balanced.
        if s >= 0.58:
            return engine.BET, _pot_frac_bet(view, 0.33)
        if drawing and mix < 0.55:
            return engine.BET, _pot_frac_bet(view, 0.33)   # semi-bluff
        if mix < 0.30:   # pure bluff at ~30% with air
            return engine.BET, _pot_frac_bet(view, 0.33)
        return engine.CHECK, 0.0

    # facing a bet: MDF. bet size s = to_call / pot_before_call.
    pot_before = max(view.pot - view.to_call, view.to_call)  # guard
    s_size = view.to_call / max(pot_before, 1e-9)
    mdf = 1.0 / (1.0 + s_size)          # continue this fraction of range
    # Map our hand to a percentile of "current made strength"; continue if we are
    # in the top `mdf` fraction (strong hands) OR drawing with odds.
    # Use made_strength as a proxy for "where in our range" we are.
    if s >= 0.82:
        # strong: raise sometimes, call mostly
        if mix < 0.4 and view.to_call <= 0.7 * view.pot:
            return engine.RAISE, _raise_to(view, 1.0)
        return engine.CALL, 0.0
    # MDF continue: treat strength s as our rank; continue if s above the MDF cut.
    cut = 1.0 - mdf            # we must continue everything stronger than this cut
    if s >= cut * 0.85:        # scale: gives reasonable continue rates
        return engine.CALL, 0.0
    if drawing:
        price = view.to_call / (view.pot + view.to_call)
        # semi-bluff raise as part of polarized defense
        if mix < 0.15 and view.to_call <= 0.5 * view.pot:
            return engine.RAISE, _raise_to(view, 1.0)
        if price < 0.38:
            return engine.CALL, 0.0
    return engine.FOLD, 0.0


# ===========================================================================
# 7. CHEATER_GODMODE
#    Sees ALL non-folded players' hole cards (view.all_holes provided by engine).
#    Plays max-EV with perfect info: knows whether it's ahead RIGHT NOW (and, when
#    last to act with the board complete, its exact showdown result). Value-bets/
#    calls when ahead, folds when behind, bluffs when everyone else is weak.
#    This is the UPPER BOUND on exploitation.
# ===========================================================================
def _showdown_share(my, opp_scores):
    best_opp = max(opp_scores) if opp_scores else None
    if best_opp is None or my > best_opp:
        return 1.0
    if my < best_opp:
        return 0.0
    ties = 1 + sum(1 for o in opp_scores if o == best_opp)
    return 1.0 / ties


def _exact_equity_vs_known(my_hole, opp_holes, board, rng, iters=120):
    """Equity of my_hole vs the KNOWN opp_holes over the remaining board.

    - River (board complete): exact, one eval each.
    - Turn (1 card to come): EXACT full enumeration of the ~44 remaining cards
      (cheap and removes variance).
    - Flop (2 cards to come): Monte Carlo with `iters` samples.
    """
    used = set(my_hole)
    for oh in opp_holes:
        used.update(oh)
    used.update(board)
    need = 5 - len(board)

    if need == 0:
        my = poker_sim.eval7(my_hole + board)
        opp_scores = [poker_sim.eval7(oh + board) for oh in opp_holes]
        return _showdown_share(my, opp_scores)

    deck = [c for c in poker_sim.FULL_DECK if c not in used]

    if need == 1:
        # exact enumeration over the single remaining card
        tot = 0.0
        for c in deck:
            fb = board + [c]
            my = poker_sim.eval7(my_hole + fb)
            opp_scores = [poker_sim.eval7(oh + fb) for oh in opp_holes]
            tot += _showdown_share(my, opp_scores)
        return tot / len(deck)

    # flop: Monte Carlo
    wins = 0.0
    for _ in range(iters):
        run = rng.sample(deck, need)
        fb = board + run
        my = poker_sim.eval7(my_hole + fb)
        opp_scores = [poker_sim.eval7(oh + fb) for oh in opp_holes]
        wins += _showdown_share(my, opp_scores)
    return wins / iters


_CHEAT_RNG = random.Random(20240601)


def cheater_godmode(view):
    """Max-EV with perfect information (sees everyone's cards)."""
    rng = _CHEAT_RNG
    my_hole = view.hole
    # opponents still live (all_holes excludes folded players already)
    opp_holes = [h for (s, h) in (view.all_holes or []) if s != view.seat]

    if not opp_holes:
        # everyone else folded; just take it / check
        return (engine.CHECK, 0.0) if view.to_call <= 1e-9 else (engine.CALL, 0.0)

    # flop uses Monte Carlo (40 iters: enough for a decision threshold); turn and
    # river are exact (enumeration / direct eval), so iters is ignored there.
    eq = _exact_equity_vs_known(my_hole, opp_holes, view.board, rng, iters=40)

    facing_bet = view.to_call > 1e-9
    pot = view.pot

    if facing_bet:
        # call iff equity beats pot odds; raise when crushing; fold when behind
        price = view.to_call / (pot + view.to_call)
        if eq > 0.80:
            # value raise
            return engine.RAISE, _raise_to(view, 1.0)
        if eq > price + 0.02:
            return engine.CALL, 0.0
        return engine.FOLD, 0.0

    # no bet to face
    if eq > 0.70:
        # value bet, sized up with equity
        frac = 0.5 + (eq - 0.7) * 1.5    # 0.5..0.95 pot
        return engine.BET, _pot_frac_bet(view, min(frac, 1.0))
    if eq < 0.30:
        # everyone might be weak too? bluff only if we're behind but they're weak.
        # We are behind (eq<0.3). Bluff if our equity gap is recoverable via fold:
        # bluff a fraction of the time when ahead-of-fold is plausible (small bet).
        # Since cheater knows everyone's cards, it bluffs when it is BEHIND but a
        # bet can fold them out (they'd see a scary board). Approximate: bluff at
        # low frequency with a half-pot bet on later streets.
        if view.street >= 2 and (hash((tuple(sorted(my_hole)), view.pot)) % 100) < 25:
            return engine.BET, _pot_frac_bet(view, 0.5)
        return engine.CHECK, 0.0
    # marginal (0.3..0.7): check / pot-control
    return engine.CHECK, 0.0


# ===========================================================================
# 8. GTO  -- a STRONG, hard-to-exploit solid reg (NOT a true solver).
#
#    The goal is a player the adaptive exploiter ("crush") cannot beat: it does
#    not over-fold (defends >= MDF), does not over-call (folds when clearly
#    beat), and balances its bluffs (so neither a pure-value nor a pure-bluff
#    counter-strategy prints). All mixing is via a deterministic situation hash
#    (reproducible; no random()).
#
#    Preflop: position opens (UTG~15 HJ~18 CO~24 BTN~48 SB~42) to ~2.3bb;
#      facing a raise -> polarized 3-bet (top value + SC/suited-ace bluffs) +
#      linear flats in position, 4-bet premiums + a few bluffs, fold the rest;
#      BB defends wide by pot odds vs small opens.
#    Postflop as the raiser: balanced c-bet sized by texture (33% dry / 66% wet),
#      barrel turns with value+draws, give up some air.
#    Postflop as the caller: defend by MDF = 1/(1+s); check-raise strong hands +
#      some draws; call on pot odds; fold the bottom; pot-control medium hands;
#      thin river value + balanced river bluffs chosen by blockers.
# ===========================================================================
def _gto_was_pf_raiser(view):
    """Did this player raise/jam preflop (=> entitled to c-bet as the aggressor)?"""
    return any(h["seat"] == view.seat and h["street"] == 0
               and h["action"] in ("raise", "all-in")
               for h in view.history)


def _gto_faced_aggression_this_street(view):
    """Is there a bet/raise we are facing right now (to_call>0)?"""
    return view.to_call > 1e-9


def _gto_cbet_flop(view):
    """Did this player BET the flop (street 1)? -> entitled to barrel the turn as
    the flop aggressor (used to keep a consistent 2-street bluffing story)."""
    return any(h["seat"] == view.seat and h["street"] == 1
               and h["action"] in ("bet", "raise") for h in view.history)


def gto(view):
    """A strong, balanced, hard-to-exploit reg. Deterministic (hash-mixed)."""
    pct = class_percentile(view.hole)      # lower = stronger (top X%)
    pos = view.position
    board = view.board
    street = view.street
    mix = _situation_hash01(view)

    # ---------------- PREFLOP ----------------
    if street == 0:
        # Tournament short-stack gear: consult the REAL Nash jam/fold equilibrium
        # (push_fold.py) rather than hand-tuned constants. No-op in cash (M~100).
        ssa = _nash_pushfold(view)
        if ssa is not None:
            return ssa
        raised = view.current_bet > view.big_blind + 1e-9
        facing = view.to_call > 1e-9

        # Open ranges (top %); BTN/SB widest (steal). ~2.3bb open. Standard 6-max
        # GTO RFI widths (UTG~16/HJ~19/CO~26/BTN~44/SB~38). Wide late-position
        # steals are correct GTO -- the way to make them un-exploitable is solid
        # postflop play (below), NOT folding more blinds preflop.
        open_pct = {"UTG": 15, "HJ": 18, "CO": 24, "BTN": 48,
                    "SB": 42, "BB": 24}.get(pos, 20)

        if not raised:
            # first in (or only limps/blinds): open or, in the BB, check the option.
            if pct <= open_pct:
                return engine.RAISE, _open_to(view, 2.3)
            if pos == "BB" and not facing:
                return engine.CHECK, 0.0
            return (engine.CHECK, 0.0) if not facing else (engine.FOLD, 0.0)

        # facing a raise.
        # BB defends WIDE by pot odds vs small opens (close the action, get a price).
        if pos == "BB":
            price = view.to_call / (view.pot + view.to_call)
            # polarized 3-bet: top value + a few suited-bluff combos (by hash)
            if pct <= 4:
                return engine.RAISE, _raise_to(view, 1.0)           # value 3-bet
            if pct <= 30 and mix < 0.08:
                return engine.RAISE, _raise_to(view, 1.0)           # bluff 3-bet
            # defend by pot odds, but only as wide as we can realize OOP: a small
            # open (cheap price) -> defend wide, but not so wide that we bleed
            # post-flop out of position against a positional aggressor.
            defend_pct = 18 if price <= 0.33 else 12 if price <= 0.42 else 7
            if pct <= defend_pct and view.to_call <= 0.15 * view.start_stack:
                return engine.CALL, 0.0
            return engine.FOLD, 0.0

        # in/out of position vs an open.
        # 4-bet the very top + a few bluffs (blocker hands at the back of range).
        if pct <= 3:
            return engine.RAISE, _raise_to(view, 1.0)               # 4-bet value
        if pct <= 22 and mix < 0.06:
            return engine.RAISE, _raise_to(view, 1.0)               # 4-bet/3-bet bluff
        # polarized 3-bet value zone
        if pct <= 6:
            return engine.RAISE, _raise_to(view, 1.0)
        # linear flats IN POSITION; OOP we barely flat (calling a 3-bet OOP and
        # playing the rest of the hand out of position is a losing proposition vs
        # an aggressor -> fold or 4-bet, don't flat into a leak).
        in_pos = pos in ("BTN", "CO")
        flat_pct = 16 if in_pos else 7
        if pct <= flat_pct and view.to_call <= 0.13 * view.start_stack:
            return engine.CALL, 0.0
        return engine.FOLD, 0.0

    # ---------------- POSTFLOP ----------------
    s = made_strength(view.hole, view.board)
    drawing = has_draw(view.hole, view.board)
    wet = _board_wet(board)
    facing = view.to_call > 1e-9
    raiser = _gto_was_pf_raiser(view)

    if not facing:
        # --- We can bet or check (we have the betting lead or it's checked to us) ---
        # Texture sizing: 33% pot on dry boards, 66% on wet boards.
        size_frac = 0.66 if wet else 0.33

        if street == 1:
            # FLOP. As the preflop raiser, c-bet a BALANCED range: value + draws
            # always, plus a measured slice of air (so we are not pure-value and
            # can't be floated/check-raised for free). Give up the rest.
            if raiser:
                if s >= 0.55:                       # value (top pair+ / overpair)
                    return engine.BET, _pot_frac_bet(view, size_frac)
                if drawing and mix < 0.60:          # semi-bluff most draws
                    return engine.BET, _pot_frac_bet(view, size_frac)
                if mix < 0.25:                      # ~1/4 of air c-bets (value:bluff ~2:1)
                    return engine.BET, _pot_frac_bet(view, size_frac)
                # check back the rest (a check-heavy flop range is much harder to
                # float IP than a high-frequency c-bet that gives up the turn).
                return engine.CHECK, 0.0
            # not the raiser (we checked or are OOP): lead value, mostly check
            if s >= 0.70:
                return engine.BET, _pot_frac_bet(view, size_frac)
            if drawing and mix < 0.30:
                return engine.BET, _pot_frac_bet(view, size_frac)
            return engine.CHECK, 0.0

        if street == 2:
            # TURN. Barrel value + the draws that still have equity; give up some
            # air. KEY ANTI-FLOAT FIX: if we c-bet the flop as the aggressor and
            # got called, we must DOUBLE-BARREL our bluffs at a balanced frequency
            # (a consistent 2-street story) -- otherwise a floater simply calls the
            # flop and steals every turn we give up on. We key the barrel to the
            # SAME hash slice we used to c-bet the flop, so the bluffs that fired
            # the flop keep firing the turn (a real range, not a fresh coin flip).
            cbet_flop = _gto_cbet_flop(view)
            if s >= 0.58:
                return engine.BET, _pot_frac_bet(view, size_frac)
            if drawing and mix < 0.55:
                return engine.BET, _pot_frac_bet(view, size_frac)
            if cbet_flop and raiser:
                # we took the flop-c-bet line: barrel ~half of the air we'd have
                # c-bet (value:bluff stays ~2:1; the rest give up & can bluff-catch).
                if _situation_hash01(view, salt=1) < 0.50:
                    return engine.BET, _pot_frac_bet(view, size_frac)
                return engine.CHECK, 0.0
            if mix < 0.18:                          # a few first-barrel turn bluffs
                return engine.BET, _pot_frac_bet(view, size_frac)
            return engine.CHECK, 0.0

        # street == 3: RIVER. Thin value + BALANCED bluffs chosen by blockers.
        if s >= 0.70:                               # clear value: bet ~60%
            return engine.BET, _pot_frac_bet(view, 0.6)
        if s >= 0.58:                               # thin value: smaller, sometimes
            if mix < 0.6:
                return engine.BET, _pot_frac_bet(view, 0.45)
            return engine.CHECK, 0.0
        # river bluffs: only with a blocker to the flush (removes villain value),
        # and only a measured fraction -> balanced vs our thin value bets.
        if _has_flush_blocker(view.hole, board) and mix < 0.22:
            return engine.BET, _pot_frac_bet(view, 0.6)
        return engine.CHECK, 0.0

    # --- Facing a bet: defend by MDF, don't over-fold, don't over-call. ---
    pot_before = max(view.pot - view.to_call, view.to_call)
    s_size = view.to_call / max(pot_before, 1e-9)        # bet as fraction of pot
    mdf = 1.0 / (1.0 + s_size)                           # continue this fraction
    price = view.to_call / (view.pot + view.to_call)

    # check-raise / raise strong hands (value) + a measured set of draws (balance).
    if s >= 0.82:
        # strong made hand: raise some, call the rest (don't always raise -> traps).
        if mix < 0.45 and view.to_call <= 0.8 * view.pot:
            return engine.RAISE, _raise_to(view, 1.0)
        return engine.CALL, 0.0
    if drawing and mix < 0.18 and view.to_call <= 0.6 * view.pot:
        return engine.RAISE, _raise_to(view, 1.0)        # semi-bluff raise (balance)

    # MDF continue: map made strength to "where in our range" we are and keep at
    # least the MDF fraction. cut = the strength below which we may fold.
    cut = 1.0 - mdf
    if s >= 0.70:                                         # two pair+: always continue
        return engine.CALL, 0.0

    if street == 3:
        # RIVER: no draw equity left, and a bet is polarized (value or bluff).
        # Defending the full MDF here just pays off value -> over-calling. Bluff-
        # catch with a made hand only at a real price; fold marginal/weak hands
        # that are "clearly beat". (This keeps us at/above MDF only vs SMALL bets,
        # where the price justifies a wider bluff-catch.)
        if s >= 0.70:                                    # two pair+: call (handled above too)
            return engine.CALL, 0.0
        if s >= 0.58 and price <= 0.30:                  # top pair: catch only cheap bets
            return engine.CALL, 0.0
        return engine.FOLD, 0.0

    # Flop/turn: defend ~MDF but anchored to a real strength floor so we don't
    # float every backdoor into a bad river (over-defending the flop is what
    # builds the leaky pots). Continue made hands in the MDF band; peel draws on
    # price; fold the air.
    floor = 0.40 if street == 2 else 0.33                 # turn floats tighter
    if s >= max(cut * 0.85, floor):                       # in the MDF-continue band
        return engine.CALL, 0.0
    # pot-control / draws: peel on a real price.
    if drawing and price < 0.36:
        return engine.CALL, 0.0
    # MDF FREQUENCY FLOOR (anti-stab): a positional opponent that c-bets/stabs a
    # lot profits if we just fold every marginal hand. So we continue a measured
    # extra slice of our weak-but-not-air hands (any pair, or a hand with a
    # backdoor/overcard) -- chosen by a deterministic hash so it's balanced and
    # unpredictable -- enough to keep our overall continue rate near MDF vs the
    # common small/medium stab. We only do this vs reasonably small bets (where a
    # bluff-catch is cheap) and only on the flop (turn floats stay tighter to
    # avoid bleeding into bad rivers).
    if street == 1 and price <= 0.40 and s >= 0.25:
        # extra defense frequency scales with how far below MDF a pure value-only
        # continue would leave us; cap so we never over-defend.
        if _situation_hash01(view, salt=2) < min(0.40, mdf * 0.45):
            return engine.CALL, 0.0
    # bottom of range: fold (don't over-call when clearly beat).
    return engine.FOLD, 0.0


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------
ARCHETYPES = {
    "calling_station": calling_station,
    "nit": nit,
    "tag": tag,
    "lag": lag,
    "fish": fish,
    "computer": gto_flavored,   # strong, non-cheating reg ("plays like a computer", no card-peeking)
    "gto": gto,                 # STRONG, hard-to-exploit balanced reg (Phase 1)
}

CHEATER_NAMES = set()   # no card-peeking opponents


def make_player(name):
    fn = ARCHETYPES[name]
    return engine.Player(name, fn, sees_all=(name in CHEATER_NAMES))
