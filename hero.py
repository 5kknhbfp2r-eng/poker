#!/usr/bin/env python3
"""
hero.py - The "hero" bot implementing poker_strategy_spec.md v0.2 FAITHFULLY.

IMPORTANT FIDELITY NOTE
-----------------------
The hero uses the user's ESTIMATION heuristics even where they are inaccurate.
The whole point of the simulator is to expose where those estimates diverge from
real EV. We do NOT substitute true equity for the hero's estimate anywhere.

Preflop:
  - WR = equity vs ONE random hand, taken from a precomputed 169-class lookup
    (poker_sim.preflop_ranking(), which is cached). Built ONCE at import. No live
    Monte Carlo per decision.
  - Enter only if WR >= 60%.
  - Sizing (spec sec 3): fold_target = 2.5*(WR-50); adj_WR = WR - 0.2*fold_target;
    bet_frac = max(0, 2*adj_WR - 1) of START-OF-HAND stack.
  - Facing a raise (spec sec 2): re-evaluate. ~90% hands call/stack off; a 65%
    hand facing a big re-raise folds.

Postflop:
  - Classify hero's made hand from eval7.
  - Base WR per spec sec 5 (BASE_WR config dict, tunable).
  - Penalties per spec sec 6 (overcards, straight danger caps, flush danger,
    BB-check).
  - Decision per spec sec 7 (bet if adj_WR>=55 sized by sec 3; else call a draw on
    pot odds with outs*4 flop / outs*2 turn; else check/fold).
  - Rare small bluff per spec sec 8.
"""

import random
from collections import Counter

import poker_sim
import engine

# Lazy handle to the Nash push/fold solver (push_fold.py). Imported on first use
# so the 169x169 all-in equity matrix is only built (disk-cached after the first
# build) when a short-stacked tournament hero actually needs it. Only crushT2
# consults it; the other versions never call _push_fold().
_PUSH_FOLD_MOD = None


def _push_fold():
    global _PUSH_FOLD_MOD
    if _PUSH_FOLD_MOD is None:
        import push_fold
        _PUSH_FOLD_MOD = push_fold
    return _PUSH_FOLD_MOD


# ===========================================================================
# CONFIG  (tunable; flagged as an INTERPRETATION of the user's spec)
# ===========================================================================
# Base made-hand WR estimates (hero's belief, before penalties). The spec gives
# some anchors explicitly ("two pair 90", "set+ 90") and describes one-pair via
# the "pair ladder, assume good kicker". The exact per-class numbers below are
# our interpretation of "use pair calc, good kicker"; they are deliberately
# collected here so they're easy to tune.
BASE_WR = {
    # one pair variants
    "overpair":            80,   # pocket pair above all board cards
    "top_pair_good_kick":  75,   # paired top board card, good kicker
    "top_pair_weak_kick":  68,
    "over_pair_topboard":  75,   # a hole card pairs the top board card (alias)
    "mid_pair":            55,   # paired a middle board card
    "bottom_pair":         55,   # paired the lowest board card
    "underpair":           55,   # pocket pair below top board card
    "pair":                60,   # generic fallback one pair
    # made hands
    "two_pair":            90,
    "trips_set":           90,   # three of a kind (set or trips)
    "straight":            95,
    "flush":               95,
    "full_house":          98,
    "quads":               99,
    "straight_flush":      99,
    # nothing
    "no_pair":             35,   # high card / air -> not a value bet
}

# Bluff frequency in the designated "checked-to-in-position dry-board weak hand"
# spot (spec sec 8: ~5-8%).
BLUFF_FREQ = 0.07

# Threshold to bet (spec sec 3 / sec 7).
BET_THRESHOLD = 55.0
ENTER_THRESHOLD = 60.0   # preflop entry bar

# A "good kicker" cutoff rank for top pair (T or better counts as good).
GOOD_KICKER_MIN = 10

# ===========================================================================
# Preflop 169-class WR lookup (equity vs ONE random hand). Built ONCE.
# ===========================================================================
_WR_LOOKUP = None


def _build_wr_lookup():
    global _WR_LOOKUP
    if _WR_LOOKUP is not None:
        return _WR_LOOKUP
    ranking = poker_sim.preflop_ranking()   # cached; (cls, equity) strongest first
    _WR_LOOKUP = {cls: eq * 100.0 for cls, eq in ranking}
    return _WR_LOOKUP


def hand_class(hole):
    """Map two concrete cards to a 169-class string like 'AKs','AKo','TT'."""
    (r1, s1), (r2, s2) = hole
    if r1 < r2:
        r1, s1, r2, s2 = r2, s2, r1, s1
    c1 = poker_sim.RANKS[r1 - 2]
    c2 = poker_sim.RANKS[r2 - 2]
    if r1 == r2:
        return c1 + c2
    suited = "s" if s1 == s2 else "o"
    return c1 + c2 + suited


def preflop_wr(hole):
    lut = _build_wr_lookup()
    return lut[hand_class(hole)]


_PCTILE_LOOKUP = None


def _build_pctile_lookup():
    """cls -> cumulative 'top X%' percentile (by combo count). For tourney ranges."""
    global _PCTILE_LOOKUP
    if _PCTILE_LOOKUP is not None:
        return _PCTILE_LOOKUP
    ranking = poker_sim.preflop_ranking()
    total = sum(poker_sim.class_combo_count(c) for c, _ in ranking)
    acc = 0
    d = {}
    for cls, _ in ranking:
        acc += poker_sim.class_combo_count(cls)
        d[cls] = acc / total * 100.0
    _PCTILE_LOOKUP = d
    return d


def hand_pctile(hole):
    return _build_pctile_lookup()[hand_class(hole)]


# ===========================================================================
# Sizing engine (spec sec 3)
# ===========================================================================
def fold_target_pct(wr):
    return 2.5 * (wr - 50.0)


def adj_wr_from_betting(wr):
    """adj_WR used for sizing: wr - 0.2*fold_target (own-bet range tightening)."""
    return wr - 0.20 * fold_target_pct(wr)


def bet_fraction(adj_wr):
    """Fraction of START-OF-HAND stack to bet."""
    return max(0.0, 2.0 * (adj_wr / 100.0) - 1.0)


def raise_penalty(view):
    """v3: WR penalty for facing a bet/raise. The size increment folds out an extra
    chunk of hands, so the continuing range is stronger. Using the user's fold model
    (an x%-of-stack bet folds 2.5x% -> -5%/25% = -0.5 per x%), penalty = 0.5 * (the
    raise increment as % of start stack). Applies even heads-up (it's about the range
    the size implies, not the literal player count)."""
    inc_pct = view.last_raise_size / view.start_stack * 100.0
    return max(0.0, 0.5 * inc_pct)


# ===========================================================================
# Postflop made-hand classification + penalties
# ===========================================================================
def _board_ranks(board):
    return sorted((c[0] for c in board), reverse=True)


def classify_made_hand(hole, board):
    """Return (label, info) describing hero's made hand using eval7.

    label is a key into BASE_WR. info carries extra fields used by the penalty
    logic (e.g. the pair rank, whether it's top pair, kicker).
    """
    cards = hole + board
    cat = poker_sim.eval7(cards)[0]
    board_r = _board_ranks(board)
    hole_r = sorted((c[0] for c in hole), reverse=True)
    info = {"cat": cat, "board_ranks": board_r, "hole_ranks": hole_r}

    if cat >= 8:
        return "straight_flush", info
    if cat == 7:
        return "quads", info
    if cat == 6:
        return "full_house", info
    if cat == 5:
        return "flush", info
    if cat == 4:
        return "straight", info
    if cat == 3:
        return "trips_set", info
    if cat == 2:
        return "two_pair", info

    if cat == 1:
        # one pair: figure out which rank is paired and the kicker / position
        full = Counter(c[0] for c in cards)
        paired_ranks = [r for r, c in full.items() if c >= 2]
        pair_rank = max(paired_ranks)
        info["pair_rank"] = pair_rank
        top_board = max(board_r) if board_r else 0

        is_pocket_pair = (hole_r[0] == hole_r[1])
        if is_pocket_pair and hole_r[0] == pair_rank:
            # overpair vs underpair
            if pair_rank > top_board:
                info["kind"] = "overpair"
                return "overpair", info
            else:
                info["kind"] = "underpair"
                return "underpair", info

        # a hole card paired a board card (or pocket pair matched board -> set
        # would have been cat>=3, so here it's a board pair counterfeiting; treat
        # by position).
        # Determine which board card got paired and the kicker.
        if pair_rank == top_board:
            # top pair: kicker = hero's other (non-paired) hole card
            kicker = None
            for r in hole_r:
                if r != pair_rank:
                    kicker = r
                    break
            if kicker is None:
                kicker = pair_rank
            info["kicker"] = kicker
            if kicker >= GOOD_KICKER_MIN:
                info["kind"] = "top_pair_good_kick"
                return "top_pair_good_kick", info
            else:
                info["kind"] = "top_pair_weak_kick"
                return "top_pair_weak_kick", info
        elif board_r and pair_rank == min(board_r):
            info["kind"] = "bottom_pair"
            return "bottom_pair", info
        else:
            info["kind"] = "mid_pair"
            return "mid_pair", info

    # high card / no pair
    info["kind"] = "no_pair"
    return "no_pair", info


# --- penalty helpers ---
def _count_overcards(pair_rank, board):
    return sum(1 for c in board if c[0] > pair_rank)


def _suit_counts(board):
    return Counter(c[1] for c in board)


def _is_monotone_flop(board):
    return len(board) == 3 and len(set(c[1] for c in board)) == 1


def _max_suit_on_board(board):
    sc = _suit_counts(board)
    return max(sc.values()) if sc else 0


def _board_one_off_straight(board):
    """Rough 'board is one card off a straight' / very coordinated detector.

    We flag boards where 4 distinct board ranks fall within a 5-rank window
    (i.e. one card completes a straight), OR there's already an open structure.
    This matches the spec's 'board one off a straight' danger condition loosely.
    """
    return _window_count(board) >= 3


def _window_count(board):
    """Max distinct board ranks within any 5-rank window (wheel-aware).
    3 = coordinated/straight-y; 4 = a 4-to-a-straight is on the board."""
    if not board:
        return 0
    rr = sorted(set(c[0] for c in board))
    if 14 in rr:
        rr = sorted(set(rr + [1]))             # wheel ace
    return max(sum(1 for x in rr if lo <= x <= lo + 4) for lo in rr)


def _longest_run(board):
    """Longest run of consecutive board ranks (wheel-aware)."""
    rr = sorted(set(c[0] for c in board))
    if 14 in rr:
        rr = sorted(set(rr + [1]))
    best = run = 1
    for i in range(1, len(rr)):
        if rr[i] == rr[i - 1] + 1:
            run += 1
            best = max(best, run)
        else:
            run = 1
    return best


def _committal_danger(board):
    """4-to-a-flush or 4-to-a-straight on board -> never stack off without the nuts."""
    return _max_suit_on_board(board) >= 4 or _window_count(board) >= 4


def apply_penalties(label, info, board, street, hero_checked_weak_in_bb, version="v1"):
    """Return (adj_wr, notes) starting from base WR for `label`.

    Implements spec sec 6 penalties on top of the base value.
    v2 applies the data-confirmed caps (set base 85, monotone -15, 4-flush 2p/set 60,
    fully-connected board = no-bet). Stack-off behaviour is unchanged (user keeps option C).
    """
    base = float(BASE_WR.get(label, 50.0))
    if version != "v1" and label == "trips_set":
        base = min(base, 85.0)        # data: a low set is not 90
    wr = base
    notes = []

    is_pair = label in ("overpair", "underpair", "top_pair_good_kick",
                        "top_pair_weak_kick", "mid_pair", "bottom_pair",
                        "pair")

    # --- Overcards: -5% per board card higher than your pair (pairs only) ---
    if is_pair and "pair_rank" in info:
        oc = _count_overcards(info["pair_rank"], board)
        if oc > 0:
            wr -= 5.0 * oc
            notes.append(f"overcards x{oc} (-{5*oc})")

    # --- Straight danger (data-calibrated by street; draws matter most with cards to come) ---
    nut_straight = label in ("straight", "flush", "full_house", "quads", "straight_flush")
    wc = _window_count(board)
    if wc >= 4 and not nut_straight:
        # a 4-to-a-straight is on the board: severe (data -19 to -23 vs random). Don't
        # over-value; the no-commit rule (sec 5) also stops stacking off here.
        if wr > 55.0:
            wr = 55.0
            notes.append("4-to-a-straight board: capped 55")
    elif wc >= 3:
        # coordinated board: -10 flop / -5 turn / ~0 river (penalty decays as draws die)
        if len(board) == 3:
            wr -= 10.0
            notes.append("coord flop (-10)")
        elif len(board) == 4:
            wr -= 5.0
            notes.append("coord turn (-5)")

    # --- v2: a fully CONNECTED board (3+ in a row on the flop / 4-card straight on
    #         board) is a no-bet for anything less than a straight. ---
    if version != "v1":
        run = _longest_run(board)
        need = 3 if len(board) == 3 else 4
        if run >= need and label not in ("straight", "flush", "full_house",
                                         "quads", "straight_flush"):
            wr = min(wr, 50.0)
            notes.append("full-connect board: no-bet (<=50)")

    # --- Flush danger ---
    max_suit = _max_suit_on_board(board)
    if _is_monotone_flop(board):
        pen = 10.0 if version == "v1" else 15.0
        wr -= pen
        notes.append(f"monotone flop (-{pen:.0f})")
    elif max_suit == 3 and len(board) >= 4:
        # 3 of one suit on a completed 4-5 card board
        wr -= 5.0
        notes.append("3-flush on completed board (-5)")
    if max_suit >= 4:
        # 4 to a flush on board (you hold none of the suit)
        if label not in ("full_house", "quads", "straight_flush"):
            if version != "v1" and label in ("two_pair", "trips_set"):
                wr = min(wr, 60.0)        # data: set/two-pair ~60% vs the field
                notes.append("4-flush board: 2p/set capped 60")
            elif wr >= 50.0:
                wr = 49.0                 # one pair (and all of v1): dead
                notes.append("4-flush board: capped <50")

    # --- BB checked a sub-60 hand then hit: -5 ---
    if hero_checked_weak_in_bb:
        wr -= 5.0
        notes.append("BB-check hedge (-5)")

    return wr, notes


# ===========================================================================
# Draw / outs counting (spec sec 7)
# ===========================================================================
def count_draw_outs(hole, board):
    """Count flush(9) / OESD(8) / gutshot(4) outs hero is drawing to.

    Returns the best single draw's outs (does not double-count; takes the max of
    flush vs straight, which is the conservative spec reading).
    """
    cards = hole + board
    outs = 0
    # flush draw: 4 of a suit among hole+board (need exactly 4, not 5)
    suit_counts = Counter(c[1] for c in cards)
    flush_outs = 0
    for s, cnt in suit_counts.items():
        if cnt == 4:
            flush_outs = 9
            break
    # straight draws
    ranks = set(c[0] for c in cards)
    if 14 in ranks:
        ranks = ranks | {1}
    straight_outs = 0
    # check each possible 5-window; count how many windows we are one card away
    # from (gutshot) or have an open-ended structure (OESD => 8 outs)
    have4_windows = 0
    for low in range(1, 11):
        window = set(range(low, low + 5))
        present = len(window & ranks)
        if present == 4:
            have4_windows += 1
    if have4_windows >= 2:
        straight_outs = 8     # open-ended (two ways to complete)
    elif have4_windows == 1:
        straight_outs = 4     # gutshot
    outs = max(flush_outs, straight_outs)
    # combo draw: flush + straight -> just take the bigger per spec's simple model
    return outs


# ===========================================================================
# Helper: did hero (as BB) check a sub-60 hand preflop?
# ===========================================================================
def _hero_was_pf_raiser(view):
    """Did hero raise (or jam) preflop? -> entitled to c-bet as the aggressor."""
    return any(h["seat"] == view.seat and h["street"] == 0 and h["action"] in ("raise", "all-in")
               for h in view.history)


def _hero_checked_weak_preflop_as_bb(view):
    if view.position != "BB":
        return False
    wr = preflop_wr(view.hole)
    if wr >= 60.0:
        return False
    # did hero just check the BB option preflop (no raise faced)?  We approximate:
    # hero is BB, entered for free. Check history for hero raising preflop.
    for h in view.history:
        if h["seat"] == view.seat and h["street"] == 0 and h["action"] in ("bet", "raise", "all-in"):
            return False
    return True


# ===========================================================================
# Dry-board detector for bluffing (spec sec 8)
# ===========================================================================
def _is_dry_board(board):
    if len(board) < 3:
        return False
    suits = Counter(c[1] for c in board)
    if max(suits.values()) >= 3:
        return False   # monotone/flushy = not dry
    if _board_one_off_straight(board):
        return False
    ranks = sorted(set(c[0] for c in board), reverse=True)
    # gaps big -> dry (e.g. K-7-2 rainbow)
    return True


# ===========================================================================
# Main decision function
# ===========================================================================
class Hero:
    """Stateful so the bluff RNG is reproducible per table seed."""

    def __init__(self, seed=0, version="v1"):
        self.rng = random.Random(seed)
        self.version = version
        _build_wr_lookup()
        # --- opponent model (persists across hands at the table) ---
        # seat -> {pf_opp, pf_vpip, agg, call, fold}
        self.opp = {}
        self.proc_idx = 0

    # ===================================================================
    # OPPONENT MODEL  (only "crush"/"crushT" READ it; updating is harmless
    # to the fixed versions because they never call the read helpers)
    # ===================================================================
    def _opp_rec(self, seat):
        rec = self.opp.get(seat)
        if rec is None:
            # "fold" is tracked IN ADDITION to the spec counters: it's the tell
            # that separates a NIT (tight-passive, folds ~85% of actions) from a
            # TAG (tight-aggressive). The spec's agg/(agg+call) ratio alone reads
            # both as "aggressive" because a nit only continues by betting its
            # premiums; folds (excluded from that ratio) are what reveal its
            # passivity. (Spec explicitly allows fixing the model when it
            # misclassifies -- this is that fix.)
            rec = {"pf_opp": 0, "pf_vpip": 0, "agg": 0, "call": 0, "fold": 0}
            self.opp[seat] = rec
        return rec

    def _update_opp_model(self, view):
        # The per-hand history RESETS each hand (new GameState). Detect that and
        # rewind the processed-index so we re-walk from the start of the new hand.
        if len(view.history) < self.proc_idx:
            self.proc_idx = 0
        for e in view.history[self.proc_idx:]:
            seat = e["seat"]
            if seat == view.seat:
                continue
            action = e["action"]
            street = e["street"]
            if street == 0 and action in ("fold", "call", "raise", "bet", "all-in"):
                self._opp_rec(seat)["pf_opp"] += 1
            if street == 0 and action in ("call", "raise", "bet", "all-in"):
                self._opp_rec(seat)["pf_vpip"] += 1
            if action in ("bet", "raise", "all-in"):
                self._opp_rec(seat)["agg"] += 1
            elif action == "call":
                self._opp_rec(seat)["call"] += 1
            elif action == "fold":
                self._opp_rec(seat)["fold"] += 1
        self.proc_idx = len(view.history)

    def _looseness(self, seat):
        rec = self.opp.get(seat)
        if not rec:
            return None
        return rec["pf_vpip"] / max(1, rec["pf_opp"])

    def _aggression(self, seat):
        rec = self.opp.get(seat)
        if not rec:
            return None
        return rec["agg"] / max(1, rec["agg"] + rec["call"])

    def _fold_rate(self, seat):
        rec = self.opp.get(seat)
        if not rec:
            return None
        return rec["fold"] / max(1, rec["agg"] + rec["call"] + rec["fold"])

    def _classify(self, seat):
        """Return one of: 'loose-passive','loose-aggressive','tight-passive',
        'tight-aggressive','mid', or 'unknown' (insufficient sample).

        Thresholds tuned (per spec's permission) against the archetypes:
          looseness:  station/fish ~0.7-0.8, lag ~0.32, computer ~0.22,
                      tag ~0.18, nit ~0.11.
          aggression (agg/(agg+call)): station 0.35, fish 0.17 (call-heavy =>
                      passive); lag/tag/computer/nit all ~0.7-0.8 (bet-heavy).
          fold_rate:  the NIT tell -- it folds ~85% of its actions; tag/computer
                      ~0.75-0.80, lag ~0.62. A very high fold_rate (>0.82) marks
                      the tight-PASSIVE nit despite its high bet/call ratio.
        """
        rec = self.opp.get(seat)
        if not rec or rec["pf_opp"] < 8:
            return "unknown"
        loo = self._looseness(seat)
        agg = self._aggression(seat)
        fr = self._fold_rate(seat)
        loose = loo > 0.27
        tight = loo < 0.22
        # passive = calls too much (low bet/call ratio) OR folds almost everything
        # (the nit). aggressive = bets/raises a lot AND isn't a fold-everything nit.
        passive = (agg < 0.30) or (fr > 0.82)
        aggressive = (agg > 0.45) and (fr <= 0.82)
        if loose and passive:
            return "loose-passive"
        if loose and aggressive:
            return "loose-aggressive"
        if tight and passive:
            return "tight-passive"
        if tight and aggressive:
            return "tight-aggressive"
        return "mid"

    def _folded_seats_this_hand(self, view):
        """Seats that have folded so far THIS hand (derived from history)."""
        return set(e["seat"] for e in view.history if e["action"] == "fold")

    def _live_opponents(self, view):
        """Opponent seats still live this hand (not folded, not the hero)."""
        folded = self._folded_seats_this_hand(view)
        # candidate opponents = anyone who appears in history (was dealt in / posted)
        seen = set(e["seat"] for e in view.history)
        return [s for s in seen if s != view.seat and s not in folded]

    def _last_aggressor(self, view):
        """Seat of the last bettor/raiser on the CURRENT street (or None)."""
        last = None
        for e in view.history:
            if e["street"] == view.street and e["action"] in ("bet", "raise", "all-in"):
                if e["seat"] != view.seat:
                    last = e["seat"]
        return last

    def _any_live_loose_passive(self, view):
        for s in self._live_opponents(view):
            if self._classify(s) == "loose-passive":
                return True
        return False

    def _any_live_fold_prone(self, view):
        """A live opponent that is tight OR passive (will fold / give up to a
        c-bet). A loose-passive station is NOT fold-prone (it calls), so exclude
        it -- bluffing only makes sense when someone will actually lay it down."""
        for s in self._live_opponents(view):
            cls = self._classify(s)
            if cls in ("tight-passive", "tight-aggressive"):
                return True
        return False

    def _all_live_fold_prone(self, view):
        """True iff there is >=1 live opponent and EVERY live opponent classifies
        as tight (tight-passive/tight-aggressive). crush3 only barrels a field that
        over-folds, and only once it has a real read on everyone still live (an
        'unknown' opponent blocks it -> default to the solid line)."""
        live = self._live_opponents(view)
        if not live:
            return False
        for s in live:
            if self._classify(s) not in ("tight-passive", "tight-aggressive"):
                return False
        return True

    def _table_tight_bias(self):
        """+1 per classified tight opponent, -1 per loose. crush3 widens its
        late-position steals only when the table is net-tight (the nit/tag fold
        their blinds with no pot-odds defense)."""
        n = 0
        for s, rec in self.opp.items():
            if rec["pf_opp"] < 8:
                continue
            c = self._classify(s)
            if c in ("tight-passive", "tight-aggressive"):
                n += 1
            elif c in ("loose-passive", "loose-aggressive"):
                n -= 1
        return n

    def _hero_bet_flop(self, view):
        """Did hero bet/raise the flop? -> entitled to a turn barrel (crush3)."""
        return any(h["seat"] == view.seat and h["street"] == 1
                   and h["action"] in ("bet", "raise") for h in view.history)

    def decide(self, view):
        if self.version in ("crush", "crushT", "crush2", "crushT2", "crush3"):
            self._update_opp_model(view)
        if view.street == 0:
            if self.version == "tagmem":
                return self._preflop_tagmem(view)
            if self.version == "tagmemt":
                return self._preflop_tagmemt(view)
            if self.version in ("crushT", "crushT2"):
                return self._preflop_tourney(view)
            if self.version == "tourney":
                return self._preflop_tourney(view)
            if self.version in ("cash2", "crush", "crush2", "crush3"):
                return self._preflop_cash2(view)
            return self._preflop(view)
        else:
            if self.version in ("tagmem", "tagmemt"):
                return self._postflop_tagmem(view)
            return self._postflop(view)

    # ---------------- preflop ----------------
    def _preflop(self, view):
        wr = preflop_wr(view.hole)
        to_call = view.to_call
        start_stack = view.start_stack

        # Facing a raise? (someone has bet beyond the BB or hero already in)
        facing_bet = to_call > 1e-9

        if wr < ENTER_THRESHOLD:
            # Below the entry bar. If we can check (BB with no raise), check.
            if to_call <= 1e-9:
                return engine.CHECK, 0.0
            return engine.FOLD, 0.0

        # WR >= 60: we want to play.
        # Sizing: open to bet_frac of start-of-hand stack.
        a_wr = adj_wr_from_betting(wr)
        frac = bet_fraction(a_wr)
        target_total = round(frac * start_stack, 2)

        if not facing_bet:
            # Open / lead. current_bet is BB preflop; we raise TO target_total
            # (at least a min-raise). If target is below BB, just call/limp the BB.
            if target_total <= view.current_bet + 1e-9:
                # Not enough to raise meaningfully; just call the blind.
                if to_call <= 1e-9:
                    return engine.CHECK, 0.0
                return engine.CALL, 0.0
            return engine.RAISE, target_total

        # Facing a bet/raise.
        # v3: subtract the size-based range-tightening penalty (a bigger raise folds
        # out more hands -> the caller's range is stronger). Applies even heads-up.
        if self.version == "v3":
            pen = raise_penalty(view)
            return (engine.CALL, 0.0) if (wr - pen) >= BET_THRESHOLD else (engine.FOLD, 0.0)

        # (v1/v2) re-evaluate at the new commitment (spec sec 2):
        # how big is the bet relative to our stack?
        commit_frac = (view.current_bet) / start_stack

        # "~90% hands are OK stacking off / all-in." Strong hands jam/call.
        if wr >= 85.0:
            # stack off: re-raise toward our sizing target (or all-in if big)
            if target_total > view.current_bet + view.last_raise_size - 1e-9:
                return engine.RAISE, max(target_total, view.min_raise_to)
            # if pot is already huge, just call/stack off
            return engine.CALL, 0.0

        # Mid-strength (60-85): continue only if our hand still clears the bar
        # after assuming the raiser's range tightened. We model "range tightened"
        # by requiring our WR to exceed a bar that scales with how big the raise
        # is (bigger raise => tighter villain => need more).
        # spec example: 65% hand vs a raise to 30% of stack -> FOLD.
        required = ENTER_THRESHOLD + (commit_frac * 100.0)   # heuristic per sec 2
        if wr >= required:
            # call (we still beat the assumed range); occasionally re-raise if huge edge
            return engine.CALL, 0.0
        else:
            return engine.FOLD, 0.0

    # ---------------- preflop: TOURNAMENT gears (push/fold + steal + 3bet-shove) ----------------
    def _preflop_tourney(self, view):
        wr = preflop_wr(view.hole)
        pct = hand_pctile(view.hole)                 # lower = stronger (top X%)
        M = view.stack / view.big_blind if view.big_blind else 100.0   # effective stack (bb)
        pos = view.position
        facing = view.to_call > 1e-9
        raised = view.current_bet > view.big_blind + 1e-9
        jam = (engine.ALLIN, view.my_contrib_street + view.stack)

        # fewer players / later position => shove & steal wider
        plmult = {2: 2.0, 3: 1.6, 4: 1.3, 5: 1.1}.get(view.players_left, 1.0)
        posmult = {"BTN": 1.6, "SB": 1.4, "CO": 1.3, "HJ": 1.0, "BB": 1.1, "UTG": 0.7}.get(pos, 1.0)

        # crushT: table-level shove-width multiplier and a per-shover call multiplier.
        # smult widens our OPEN shoves vs a fold-prone field, tightens vs callers.
        # callmult adjusts our CALL-a-shove bar by the shover's read.
        smult, callmult = 1.0, 1.0
        if self.version in ("crushT", "crushT2"):
            classes = [self._classify(s) for s in self.opp
                       if s != view.seat and self.opp[s]["pf_opp"] >= 8]
            n_fold_prone = sum(1 for c in classes
                               if c in ("tight-passive", "tight-aggressive"))
            n_loose_pass = sum(1 for c in classes if c == "loose-passive")
            if classes:
                if n_loose_pass > n_fold_prone:
                    smult = 0.75            # callers behind: only shove real hands
                elif n_fold_prone > n_loose_pass:
                    smult = 1.25            # steals print: shove wider
            if raised:
                shover = self._last_aggressor(view)
                scls = self._classify(shover) if shover is not None else "unknown"
                if self.version == "crushT2":
                    # HARDENED call-a-shove reads: a stack-committing shove is
                    # rarely a pure bluff, so DON'T over-call it. Widen only vs a
                    # genuinely loose shover, and only modestly; tighten vs a nit;
                    # vs a balanced / unknown shover -> NO adjustment (solid).
                    if scls in ("loose-passive", "loose-aggressive"):
                        callmult = 1.15     # loose shover -> call a touch wider
                    elif scls == "tight-passive":
                        callmult = 0.6      # a nit's shove = the goods -> tighten
                    # tight-aggressive / mid / unknown -> 1.0 (don't hero-call)
                else:
                    if scls in ("loose-passive", "loose-aggressive", "tight-aggressive"):
                        callmult = 1.4          # shoves light -> call wider
                    elif scls == "tight-passive":
                        callmult = 0.6          # a nit's shove = the goods -> tighten

        def open_raise(mult):
            target = max(view.min_raise_to, round(mult * view.big_blind, 2))
            return engine.RAISE, min(target, view.my_contrib_street + view.stack)

        # crushT2: anchor the short-stack shove/call widths to the REAL Nash
        # jam/fold equilibrium (push_fold.py) instead of crushT's hand-tuned
        # constants. The opponent-read multipliers (smult/callmult) still tilt
        # those Nash widths vs an exploitable field. crushT/tourney are untouched.
        nash_shove = nash_call = None
        if self.version == "crushT2":
            pf = _push_fold()
            nash_shove = pf.nash_shove_pct(M)     # solved first-in jam width (top %)
            nash_call = pf.nash_call_pct(M)        # solved call-a-jam width (top %)

        # ---- SHORT (<=12bb): push / fold ----
        if M <= 12.0:
            if not raised:
                if nash_shove is not None:
                    base = nash_shove
                else:
                    base = 22.0 if M > 10 else 32.0 if M > 8 else 42.0 if M > 6 else 55.0
                if pct <= min(95.0, base * posmult * plmult * smult):
                    return jam
                return (engine.CHECK, 0.0) if not facing else (engine.FOLD, 0.0)
            if nash_call is not None:
                callbase = nash_call
            else:
                callbase = 12.0 if M > 8 else 16.0 if M > 5 else 22.0   # call a shove tighter
            # vs a shove, the Nash CALL width is already a heads-up width; only the
            # read (callmult) tilts it. crushT keeps its plmult-widened heuristic.
            cmul = callmult if nash_call is not None else plmult * callmult
            return jam if pct <= min(60.0, callbase * cmul) else (engine.FOLD, 0.0)

        # ---- MEDIUM (12-25bb): raise-or-fold, 3-bet shove ----
        if M <= 25.0:
            if not raised:
                if nash_shove is not None:
                    # Nash open-jam width, widened mildly by position (the HU solve
                    # prices the blinds; position adds fold equity vs players behind).
                    pmul = {"BTN": 1.25, "SB": 1.15, "CO": 1.15, "HJ": 1.0,
                            "BB": 1.0, "UTG": 0.85}.get(pos, 1.0)
                    if pct <= min(85.0, nash_shove * pmul):
                        return open_raise(2.2)
                else:
                    openbase = {"BTN": 45, "SB": 40, "CO": 32, "HJ": 22, "BB": 18, "UTG": 15}.get(pos, 20)
                    if pct <= min(80.0, openbase * plmult):
                        return open_raise(2.2)
                return (engine.CHECK, 0.0) if not facing else (engine.FOLD, 0.0)
            if nash_call is not None:
                return jam if pct <= min(55.0, nash_call * callmult) else (engine.FOLD, 0.0)
            return jam if pct <= min(30.0, 12.0 * plmult * callmult) else (engine.FOLD, 0.0)

        # ---- DEEP (>25bb): cash-style entry + late-position steals (all at 2.3bb) ----
        if not raised:
            thr = {"BTN": 42, "CO": 30, "SB": 38}.get(pos, 0)   # steal % in late position
            if pct <= max(thr, 17.0):                           # else cash entry (top ~17%)
                return open_raise(2.3)
            return (engine.CHECK, 0.0) if not facing else (engine.FOLD, 0.0)
        if (wr - raise_penalty(view)) >= BET_THRESHOLD:
            return engine.CALL, 0.0
        return jam if wr >= 82.0 else (engine.FOLD, 0.0)

    # ---------------- preflop: CASH improvements (position + BB defense) ----------------
    def _preflop_cash2(self, view):
        pct = hand_pctile(view.hole)
        pos = view.position
        facing = view.to_call > 1e-9
        raised = view.current_bet > view.big_blind + 1e-9

        def open_to(mult):
            t = max(view.min_raise_to, round(mult * view.big_blind, 2))
            return engine.RAISE, min(t, view.my_contrib_street + view.stack)

        def three_bet():
            t = max(view.min_raise_to, round(3.0 * view.current_bet, 2))
            return engine.RAISE, min(t, view.my_contrib_street + view.stack)

        if not raised:
            if pos == "BB":
                return engine.CHECK, 0.0                       # see the flop for free
            open_pct = {"UTG": 14, "HJ": 18, "CO": 25, "BTN": 44, "SB": 36}.get(pos, 18)
            # crush3: STEAL wider from late position when the table is net-tight --
            # the nit/tag fold their blinds with no pot-odds defense, so a wider open
            # prints ~1.5bb of dead money. Only deviate on a real read; vs loose or
            # unknown tables, play the cash2 baseline (bias 0 -> no change).
            if self.version == "crush3" and pos in ("CO", "BTN", "SB"):
                bias = self._table_tight_bias()
                if bias >= 2:
                    open_pct = min(70.0, open_pct * 1.7)
                elif bias >= 1:
                    open_pct = min(60.0, open_pct * 1.35)
            if pct <= open_pct:                                # tight early, wide late (steal)
                return open_to(2.5)
            return (engine.CHECK, 0.0) if not facing else (engine.FOLD, 0.0)

        # facing a raise
        # crush override: scale the continue thresholds by the raiser's read.
        # vs a TIGHT raiser, tighten up (their raise = the goods -> fold wider);
        # vs a LOOSE raiser, widen (their raise is full of junk). 1.0 = cash2.
        cmult = 1.0
        vb3 = 5         # value-3-bet threshold (pct); widened vs LAGs in crush2
        cls = "unknown"
        if self.version == "crush":
            raiser = self._last_aggressor(view)
            cls = self._classify(raiser) if raiser is not None else "unknown"
            if cls in ("tight-passive", "tight-aggressive"):
                cmult = 0.55           # require a clearly stronger hand
            elif cls in ("loose-passive", "loose-aggressive"):
                cmult = 1.5            # continue wider vs their wide range
        elif self.version in ("crush2", "crush3"):
            # crush2 FIX: vs a LAG do NOT flat-call wider (that backfired -- we
            # paid them off). Instead VALUE-3-BET wider to punish their light
            # opens & seize initiative, and flat only MODESTLY wider. vs a TIGHT
            # raiser tighten. vs MID / UNKNOWN / balanced -> play the SOLID cash2
            # baseline (no override, cmult=1.0): you can't exploit balanced play.
            raiser = self._last_aggressor(view)
            cls = self._classify(raiser) if raiser is not None else "unknown"
            if cls in ("tight-passive", "tight-aggressive"):
                cmult = 0.55
            elif cls == "loose-passive":
                cmult = 1.5            # passive station: flat wide, set-mine, realize
            elif cls == "loose-aggressive":
                cmult = 1.10           # only a touch wider (NOT 1.5 -> no spew)
                vb3 = 9                # 3-bet a wider VALUE range vs their junk opens
            # cls in ("mid","unknown") -> cmult stays 1.0 (solid baseline)

        # NOTE: tried 3-bet-bluffing the TAG light (it over-folds its opens to 3-bets).
        # It BACKFIRED hard (-99 bb/100): after the light 3-bet, crush2 commits the
        # bluffs postflop instead of giving up, and it also sprayed into the GTO bot
        # (which classifies as tight-aggressive). Reverted -- you can't force an edge
        # vs a competent reg without disciplined give-ups. crush2 stays ~breakeven vs
        # tough regs (tag/nit/gto), which is the honest ceiling.
        if pos == "BB":                                        # defend WIDE (price + close action)
            if pct <= vb3:
                return three_bet()
            if pct <= 45 * cmult and view.to_call <= 0.15 * view.start_stack:
                return engine.CALL, 0.0
            return engine.FOLD, 0.0
        if pct <= vb3:                                         # 3-bet premiums (+ value vs LAG)
            return three_bet()
        callthresh = 15 if pos in ("BTN", "CO") else 9         # flat wider in position
        if pct <= callthresh * cmult and view.to_call <= 0.12 * view.start_stack:
            return engine.CALL, 0.0
        return engine.FOLD, 0.0

    # ---------------- TAGMEM: a simple, MEMORIZABLE tight-aggressive strategy ----------------
    # Every rule here maps 1:1 to one line of "The TAG Card" (see the write-up). No
    # opponent reads, no Kelly sizing -- just position opens, value 3-bets, half-pot
    # c-bets, "top pair calls one bet / two pair+ to stack off", give up when raised.
    # Goal: a human-playable TAG that BREAKS EVEN vs a competent reg (the tag bot).
    def _preflop_tagmem(self, view):
        pct = hand_pctile(view.hole)                  # lower = stronger (top X%)
        pos = view.position
        facing = view.to_call > 1e-9
        raised = view.current_bet > view.big_blind + 1e-9

        def open_to(mult):
            t = max(view.min_raise_to, round(mult * view.big_blind, 2))
            return engine.RAISE, min(t, view.my_contrib_street + view.stack)

        def three_bet():                              # 3-bet pot-sized
            t = round(view.current_bet + 1.0 * (view.pot + view.to_call), 2)
            t = max(t, view.min_raise_to)
            return engine.RAISE, min(t, view.my_contrib_street + view.stack)

        # OPEN (first in) -- raise or fold, never limp. Tight early, WIDE late: the
        # button is the money seat, and tight players over-fold their blinds with no
        # pot-odds defense, so wide steals print free dead money.
        OPEN = {"UTG": 14, "HJ": 17, "CO": 30, "BTN": 48, "SB": 38, "BB": 22}
        if not raised:
            if pos == "BB":
                return engine.CHECK, 0.0              # no raise -> see the flop free
            if pct <= OPEN.get(pos, 18):
                return open_to(2.5)
            return (engine.CHECK, 0.0) if not facing else (engine.FOLD, 0.0)

        # FACING A RAISE -- 3-bet QQ+/AK (pot-sized) for value; else call the top
        # ~12% (pairs, broadways, suited aces) at a price; else fold. No light 3-bets.
        if pct <= 5:
            return three_bet()
        if pct <= 12 and view.to_call <= 0.12 * view.start_stack:
            return engine.CALL, 0.0
        return engine.FOLD, 0.0

    # Simple made-hand TIERS (memorizable; no WR math): two pair+ = stack off,
    # top pair / overpair = one street of value, everything else = give up.
    _TAGMEM_STRONG = ("two_pair", "trips_set", "straight", "flush",
                      "full_house", "quads", "straight_flush")
    _TAGMEM_PAIR = ("overpair", "top_pair_good_kick", "top_pair_weak_kick")

    def _postflop_tagmem(self, view):
        board = view.board
        street = view.street
        pot = view.pot
        to_call = view.to_call
        facing = to_call > 1e-9

        label, _ = classify_made_hand(view.hole, board)
        tier = ("strong" if label in self._TAGMEM_STRONG
                else "pair" if label in self._TAGMEM_PAIR else "weak")
        draw = count_draw_outs(view.hole, board) > 0
        raiser = _hero_was_pf_raiser(view)
        value = tier in ("strong", "pair")          # top pair+ -> bet / continue

        def bet(frac):
            amt = max(view.min_raise_to, round(frac * pot, 2))
            return engine.BET, min(amt, view.my_contrib_street + view.stack)

        def raise_to(frac):
            target = round(view.current_bet + frac * (pot + to_call), 2)
            target = max(target, view.min_raise_to)
            return engine.RAISE, min(target, view.my_contrib_street + view.stack)

        if not facing:
            # Checked to us: bet value (half pot), bet our draws (flop/turn), and
            # stab ~1/8 of the time with air for fold equity. Same half-pot size for
            # everything so we're never read by sizing.
            if value:
                return bet(0.5)
            if draw and street in (1, 2):
                return bet(0.5)
            if self.rng.random() < 0.12:
                return bet(0.5)
            return engine.CHECK, 0.0

        # FACING A BET -- two pair+ stacks off (raise some); top pair / overpair
        # calls ONE bet up to ~half pot; peel a draw on a real price; else fold.
        price = to_call / (pot + to_call)
        if tier == "strong":
            # Raise only a SET or better (a tight player's raise is the near-nuts, so
            # don't stack off two pair to a big bet/raise -- no-commit discipline).
            if label in ("trips_set", "straight", "flush", "full_house",
                         "quads", "straight_flush"):
                if to_call <= 0.7 * pot and self.rng.random() < 0.45:
                    return raise_to(0.8)            # value-raise some sets (trap others)
                return engine.CALL, 0.0
            # two pair: call a normal bet; fold to a big bet/raise (>~pot-sized).
            return engine.CALL if price <= 0.5 else engine.FOLD, 0.0
        if tier == "pair" and price <= 0.34:        # TP/overpair: call up to ~half pot
            return engine.CALL, 0.0
        if draw and price < 0.33 and street in (1, 2):
            return engine.CALL, 0.0
        return engine.FOLD, 0.0

    # ---------------- TAGMEM: tournament GEARS (push/fold by stack depth) ----------------
    # The whole tournament adjustment in one rule: as your stack (M = chips/bb)
    # shrinks, switch gears. DEEP -> play the cash TAG card. MEDIUM -> raise-or-fold,
    # 3-bet SHOVE (no flatting). SHORT -> shove-or-fold. Shove WIDER in late position
    # / short-handed (more dead blinds, more fold equity). Postflop is unchanged
    # (the cash tiers); short-stacked, most pots are decided preflop all-in anyway.
    def _preflop_tagmemt(self, view):
        M = view.stack / view.big_blind if view.big_blind else 100.0
        if M > 25.0:
            return self._preflop_tagmem(view)        # DEEP: the cash TAG card

        pct = hand_pctile(view.hole)                 # lower = stronger (top X%)
        pos = view.position
        facing = view.to_call > 1e-9
        raised = view.current_bet > view.big_blind + 1e-9
        jam = (engine.ALLIN, view.my_contrib_street + view.stack)
        # shove wider with fewer players left / later position (more dead money).
        plmult = {2: 2.0, 3: 1.6, 4: 1.3, 5: 1.1}.get(view.players_left, 1.0)
        posmult = {"BTN": 1.6, "SB": 1.4, "CO": 1.3, "HJ": 1.0,
                   "BB": 1.1, "UTG": 0.7}.get(pos, 1.0)

        # SHORT (<=12bb): SHOVE or FOLD (never limp/min-raise).
        if M <= 12.0:
            if raised:                               # facing a jam/raise: call tight
                callbase = 12.0 if M > 8 else 16.0 if M > 5 else 22.0
                return jam if pct <= min(60.0, callbase * plmult) else (engine.FOLD, 0.0)
            base = 22.0 if M > 10 else 32.0 if M > 8 else 42.0 if M > 6 else 55.0
            if pct <= min(95.0, base * posmult * plmult):
                return jam
            return (engine.CHECK, 0.0) if not facing else (engine.FOLD, 0.0)

        # MEDIUM (12-25bb): RAISE or FOLD; 3-bet SHOVE the strongest over an open.
        if raised:
            return jam if pct <= min(30.0, 12.0 * plmult) else (engine.FOLD, 0.0)
        openbase = {"BTN": 45, "SB": 40, "CO": 32, "HJ": 22, "BB": 18,
                    "UTG": 15}.get(pos, 20)
        if pct <= min(80.0, openbase * plmult):
            if pct <= min(75.0, openbase * 0.6 * posmult):   # open-SHOVE the top slice
                return jam
            t = max(view.min_raise_to, round(2.2 * view.big_blind, 2))   # else min-open
            return engine.RAISE, min(t, view.my_contrib_street + view.stack)
        return (engine.CHECK, 0.0) if not facing else (engine.FOLD, 0.0)

    # ---------------- postflop ----------------
    def _postflop(self, view):
        board = view.board
        street = view.street
        to_call = view.to_call
        pot = view.pot
        start_stack = view.start_stack

        label, info = classify_made_hand(view.hole, board)
        hero_checked_weak = _hero_checked_weak_preflop_as_bb(view)
        adj_wr, notes = apply_penalties(label, info, board, street, hero_checked_weak, self.version)

        facing_bet = to_call > 1e-9

        # v3: facing aggression, subtract the size-based range-tightening penalty
        # before deciding (a bigger bet/raise => stronger continuing range).
        decide_wr = adj_wr
        if (self.version in ("v3", "tourney", "cash2", "crush", "crushT",
                             "crush2", "crushT2", "crush3") and facing_bet):
            decide_wr = adj_wr - raise_penalty(view)

        # crush override: shift the continue bar by the bettor's tendency.
        # aggressive bettor (likely bluffing) -> call lighter (lower bar ~10);
        # passive bettor (honest / a nit) -> respect it, fold more (raise bar ~10).
        if self.version == "crush" and facing_bet:
            bettor = self._last_aggressor(view)
            cls = self._classify(bettor) if bettor is not None else "unknown"
            if cls in ("loose-aggressive", "tight-aggressive"):
                decide_wr += 10.0
            elif cls in ("loose-passive", "tight-passive"):
                decide_wr -= 10.0

        # crush2 override (HARDENED): do NOT hero-call down vs aggression.
        #  - vs a LOOSE-AGGRESSIVE bettor: continue only SLIGHTLY lighter (+3, not
        #    +10) -- the old +10 over-called and LOST to LAGs. We prefer to fold
        #    marginal hands and let our value 3-bets/traps do the work.
        #  - vs a PASSIVE bettor (station/nit) that bet into us: respect it a
        #    little (their bet is honest) -- DON'T spew-call (-? small).
        #  - vs MID / UNKNOWN / balanced: NO shift -> play the solid baseline.
        if self.version in ("crush2", "crushT2", "crush3") and facing_bet:
            bettor = self._last_aggressor(view)
            cls = self._classify(bettor) if bettor is not None else "unknown"
            hard = (self.version == "crush3")   # crush3 NEVER pays off a tight player
            if cls == "loose-aggressive":
                decide_wr += 3.0          # only a touch lighter (no hero-calling)
            elif cls == "tight-aggressive":
                decide_wr -= 6.0 if hard else 2.0   # a tag bets/raises value-heavy: fold wider
            elif cls == "loose-passive":
                decide_wr -= 8.0          # a station leading out = it has it: fold more
            elif cls == "tight-passive":
                decide_wr -= 13.0 if hard else 10.0  # a nit betting = the nuts: fold wide
            # mid / unknown -> 0 (solid baseline)

        # NO-COMMIT RULE (spec sec 5): on a 4-flush / 4-straight board, never stack off
        # without the actual nuts -- peel a small bet, fold to anything bigger or a raise.
        nut_made = label in ("straight", "flush", "full_house", "quads", "straight_flush")
        if facing_bet and not nut_made and _committal_danger(board):
            if to_call <= 0.35 * pot and to_call <= 0.20 * view.stack:
                return engine.CALL, 0.0
            return engine.FOLD, 0.0

        # cash2: continuation-bet as the preflop raiser (fold equity on the flop) --
        # value hands + draws always, plus ~half of air as bluffs.
        if (self.version == "cash2" and not facing_bet and street == 1
                and _hero_was_pf_raiser(view)):
            if (decide_wr >= BET_THRESHOLD or count_draw_outs(view.hole, board) > 0
                    or self.rng.random() < 0.5):
                size = min(view.my_contrib_street + view.stack,
                           max(view.min_raise_to, round(0.5 * pot, 2)))
                return engine.BET, size
            return engine.CHECK, 0.0

        # crush/crush2: adaptive flop c-bet as the preflop raiser. Value + draws
        # always. Air-bluff ONLY when no live opponent is loose-passive (a
        # station/fish who just calls) AND at least one live opponent is
        # fold-prone (tight or passive). Vs loose-passive callers -> never bluff.
        if (self.version in ("crush", "crush2", "crush3") and not facing_bet and street == 1
                and _hero_was_pf_raiser(view)):
            is_value = decide_wr >= BET_THRESHOLD
            value_or_draw = is_value or count_draw_outs(view.hole, board) > 0
            # crush3 bluffs MOST of its air when EVERY live opponent is a classified
            # over-folder (nit/tag); crush/crush2 bluff ~half. Vs any live loose-
            # passive caller, nobody bluffs (a station won't fold).
            bluff_freq = (0.85 if (self.version == "crush3"
                                   and self._all_live_fold_prone(view)) else 0.5)
            can_bluff = (not self._any_live_loose_passive(view)
                         and self._any_live_fold_prone(view)
                         and self.rng.random() < bluff_freq)
            if value_or_draw or can_bluff:
                # size UP for value vs a loose-passive caller (extract from a
                # station/fish). crush3 bluffs BIGGER (>0.5 pot) vs an all-tight
                # field -- the nit/tag fold every hand below two pair to a >0.5-pot
                # bet, so a 0.72-pot bluff folds out their top pair too. Else 0.5.
                if is_value and self._any_live_loose_passive(view):
                    pot_frac = 0.85
                elif (self.version == "crush3" and not value_or_draw
                      and self._all_live_fold_prone(view)):
                    pot_frac = 0.72
                else:
                    pot_frac = 0.5
                size = min(view.my_contrib_street + view.stack,
                           max(view.min_raise_to, round(pot_frac * pot, 2)))
                return engine.BET, size
            return engine.CHECK, 0.0

        # crush3: ONE disciplined turn barrel. After c-betting the flop as the PF
        # raiser, if a tight field just FLATTED (it's checked to us again), fire a
        # second bullet -- their floats / 2nd pairs fold to a 2nd barrel. We give up
        # the moment they bet/raise (that routes to the fold-wide branch above) and
        # we NEVER fire a 3rd barrel: this is the anti-(-99) discipline -- pure fold
        # equity into over-folders, never a committed bluff.
        if (self.version == "crush3" and not facing_bet and street == 2
                and _hero_was_pf_raiser(view) and self._hero_bet_flop(view)):
            is_value = decide_wr >= BET_THRESHOLD
            value_or_draw = is_value or count_draw_outs(view.hole, board) > 0
            barrel = (self._all_live_fold_prone(view)
                      and not self._any_live_loose_passive(view))
            if value_or_draw or barrel:
                if is_value and self._any_live_loose_passive(view):
                    pot_frac = 0.85
                elif not value_or_draw:        # pure barrel into a tight field: big
                    pot_frac = 0.8
                else:
                    pot_frac = 0.6
                size = min(view.my_contrib_street + view.stack,
                           max(view.min_raise_to, round(pot_frac * pot, 2)))
                return engine.BET, size
            return engine.CHECK, 0.0

        # --- value bet branch (spec sec 7.2) ---
        if decide_wr >= BET_THRESHOLD:
            # Size by sec 3, "90% hands sized as ~80%".
            sizing_wr = adj_wr
            if adj_wr >= 90.0:
                sizing_wr = 80.0
            a_wr = adj_wr_from_betting(sizing_wr)
            frac = bet_fraction(a_wr)
            bet_to = round(frac * start_stack, 2)

            if facing_bet:
                if self.version in ("v3", "tourney", "cash2", "crush", "crushT",
                                    "crush2", "crushT2", "crush3"):
                    # we are here only because decide_wr (after the raise penalty
                    # + crush's aggression shift) is still >= 55 -> continue
                    # (stack off the strong, call the rest).
                    return engine.CALL, 0.0
                # Decide whether to raise, call, or fold given our strong hand.
                # If our adj_WR is high, raise; otherwise call.
                if adj_wr >= 80.0:
                    raise_to = max(bet_to, view.min_raise_to)
                    if raise_to > view.current_bet + view.last_raise_size - 1e-9 and view.stack > to_call:
                        return engine.RAISE, raise_to
                    return engine.CALL, 0.0
                else:
                    # medium value: call a reasonable bet, fold to huge over-bets
                    if to_call <= pot:   # bet <= pot size
                        return engine.CALL, 0.0
                    # facing an overbet with marginal value -> call only if strong-ish
                    if adj_wr >= 65.0:
                        return engine.CALL, 0.0
                    return engine.FOLD, 0.0
            else:
                # no bet to face -> we bet
                # crush/crush2/crushT2: a loose-passive caller (station/fish) is
                # live -> size UP to ~0.85x pot to extract value (they call too
                # wide to fold to it). This is the loose-passive exploit (value big).
                if (self.version in ("crush", "crush2", "crushT2", "crush3")
                        and self._any_live_loose_passive(view)):
                    bet_to = round(0.85 * pot, 2)
                if bet_to <= 1e-9:
                    return engine.CHECK, 0.0
                # ensure at least a min bet
                bet_to = max(bet_to, view.min_raise_to)
                bet_to = min(bet_to, view.my_contrib_street + view.stack)
                return engine.BET, bet_to

        # --- draw branch: v1 peels on pot odds; v2 does NOT chase draws ---
        if facing_bet:
            if self.version == "v1":
                outs = count_draw_outs(view.hole, board)
                if outs > 0 and street in (1, 2):
                    price = to_call / (pot + to_call) * 100.0   # % we must be good
                    hit = outs * (4 if street == 1 else 2)
                    if hit > price:
                        return engine.CALL, 0.0
            return engine.FOLD, 0.0

        # --- no bet to face, hand too weak to value bet ---
        # Rare small bluff (spec sec 8): checked-to in position, dry board, weak hand.
        # crush/crush2/crushT2: never fire this bluff if a live opponent is
        # loose-passive (a station/fish just calls -> bluffing only burns chips).
        crush_no_bluff = (self.version in ("crush", "crush2", "crushT2", "crush3")
                          and self._any_live_loose_passive(view))
        if self._bluff_spot(view, label) and not crush_no_bluff:
            if self.rng.random() < BLUFF_FREQ:
                half_pot = max(view.min_raise_to, round(0.5 * pot, 2))
                half_pot = min(half_pot, view.my_contrib_street + view.stack)
                if half_pot > 1e-9:
                    return engine.BET, half_pot
        return engine.CHECK, 0.0

    def _bluff_spot(self, view, label):
        # weak hand, in position (last to act-ish), dry board, checked to us.
        if label not in ("no_pair", "bottom_pair", "underpair"):
            return False
        if not _is_dry_board(view.board):
            return False
        # "in position": hero is BTN/CO relative; approximate by position label
        if view.position not in ("BTN", "CO"):
            return False
        # checked to: nobody has bet this street (current_bet == 0)
        if view.current_bet > 1e-9:
            return False
        return True


def make_hero(seed=0, version="v1"):
    h = Hero(seed=seed, version=version)
    return engine.Player(f"hero_{version}", h.decide, sees_all=False)
