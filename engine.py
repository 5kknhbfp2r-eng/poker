#!/usr/bin/env python3
"""
engine.py - 6-max No-Limit Hold'em CASH-GAME engine (stdlib only, Python 3.10).

Design goals / simplifications (see task spec):
  - 6-max table, blinds 0.5 / 1.0. "100bb" = 100.0 chips.
  - CRUCIAL: every player is reset to an equal 100bb stack at the START of EACH
    hand. With equal starting stacks, every all-in is for the same total amount,
    so a single MAIN pot is always sufficient -> NO side pots. We assert that no
    side pot is ever needed (if two all-in players have different total
    contributions, that's a bug and we raise AssertionError).
  - Full 4-street betting (preflop/flop/turn/river). Button rotates each hand;
    SB/BB post blinds.
  - Legal actions: fold, check, call, bet, raise, all-in. Min-raise = size of the
    previous raise (min bet = 1bb). Action re-opens only on a FULL raise. No
    action after a player is all-in. Betting closes when all non-folded players
    have matched the current bet or are all-in.
  - Showdown via poker_sim.eval7 on each live player's 2 hole cards + 5 board
    cards; ties split evenly.

A Player exposes decide(view) -> (action, amount). See PlayerView below for the
fields available to a decision function.
"""

import random
from dataclasses import dataclass, field

import poker_sim

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
SB = 0.5
BB = 1.0
START_STACK = 100.0          # 100bb, reset each hand
NUM_SEATS = 6

# Action constants
FOLD = "fold"
CHECK = "check"
CALL = "call"
BET = "bet"
RAISE = "raise"
ALLIN = "all-in"

STREET_NAMES = ["preflop", "flop", "turn", "river"]


# ---------------------------------------------------------------------------
# View passed to each decision callback
# ---------------------------------------------------------------------------
@dataclass
class PlayerView:
    """Everything a decision function is allowed to see (for normal players).

    The cheater archetype additionally receives `all_holes` (see GameState).
    """
    seat: int                       # this player's seat index
    hole: list                      # this player's 2 hole cards [(r,s),(r,s)]
    board: list                     # community cards revealed so far (0..5)
    street: int                     # 0=preflop,1=flop,2=turn,3=river
    pot: float                      # chips already in the pot (committed, all streets)
    to_call: float                  # amount this player must add to call
    current_bet: float              # highest total contribution this street
    my_contrib_street: float        # what this player has already put in THIS street
    my_contrib_hand: float          # total this player has put in THIS hand
    stack: float                    # this player's CURRENT remaining stack
    start_stack: float              # stack at start of hand (always 100bb here)
    num_active: int                 # players not folded (incl. all-in)
    num_can_act: int                # players not folded AND not all-in
    position: str                   # "BTN","SB","BB","UTG","HJ","CO" relative label
    button: int                     # seat index of the button
    min_raise_to: float             # smallest legal total to raise TO (if raising)
    last_raise_size: float          # size of the last full raise this street
    history: list                   # list of action records this hand (see GameState.history)
    big_blind: float = BB
    players_left: int = 6           # players remaining in the tournament (cash: always 6)
    # populated only for the cheater archetype:
    all_holes: list = None          # list of (seat, hole) for ALL non-folded players
    folded: list = None             # bool list by seat
    contrib_hand: list = None       # per-seat total contribution this hand


# ---------------------------------------------------------------------------
# Player wrapper
# ---------------------------------------------------------------------------
class Player:
    def __init__(self, name, decide_fn, sees_all=False):
        self.name = name
        self.decide_fn = decide_fn
        self.sees_all = sees_all   # cheater_godmode -> gets all_holes in the view

    def decide(self, view):
        return self.decide_fn(view)


# ---------------------------------------------------------------------------
# Position labels for a 6-max table given the button seat.
# Order of action preflop after blinds: UTG, HJ, CO, BTN, SB, BB.
# ---------------------------------------------------------------------------
def position_labels(button, num_seats=NUM_SEATS):
    """Return dict seat -> position label for a full 6-max ring."""
    # seats clockwise; SB = button+1, BB = button+2, then UTG, HJ, CO
    labels = {}
    order = ["SB", "BB", "UTG", "HJ", "CO", "BTN"]
    # Starting from SB seat (button+1), assign in order around the table,
    # with BTN being the button seat itself.
    labels[button] = "BTN"
    labels[(button + 1) % num_seats] = "SB"
    labels[(button + 2) % num_seats] = "BB"
    labels[(button + 3) % num_seats] = "UTG"
    labels[(button + 4) % num_seats] = "HJ"
    labels[(button + 5) % num_seats] = "CO"
    return labels


# ---------------------------------------------------------------------------
# Game state for a single hand
# ---------------------------------------------------------------------------
class HandResult:
    def __init__(self, num_seats):
        self.net = [0.0] * num_seats         # net chips per seat this hand
        self.street_reached = 0              # highest street with action / showdown
        self.went_to_showdown = False
        self.tags = []                       # situation tags (for leak analysis), hero-focused
        self.winners = []


class GameState:
    """Plays exactly one hand among `players` with the given button seat.

    Stacks are reset to START_STACK for every seat at the start of the hand.
    """

    def __init__(self, players, button, rng, deck=None, hole_cards=None,
                 collect_tags_for=None):
        self.players = players
        self.n = len(players)
        self.button = button
        self.rng = rng
        self.labels = position_labels(button, self.n)
        self.collect_tags_for = collect_tags_for   # seat to collect leak tags for (hero)

        # Deal
        if deck is None:
            deck = list(poker_sim.FULL_DECK)
            rng.shuffle(deck)
        self.deck = deck
        self._deck_idx = 0

        # Per-seat state
        self.stacks = [START_STACK] * self.n
        self.contrib_street = [0.0] * self.n   # contributed THIS street
        self.contrib_hand = [0.0] * self.n     # contributed THIS hand (total)
        self.folded = [False] * self.n
        self.allin = [False] * self.n

        # Hole cards
        if hole_cards is not None:
            self.hole = [list(h) for h in hole_cards]
            # consume those cards from the deck so the board doesn't collide
            used = set()
            for h in self.hole:
                used.update(h)
            self.deck = [c for c in self.deck if c not in used]
            self._deck_idx = 0
        else:
            self.hole = [self._draw(2) for _ in range(self.n)]

        self.board = []
        self.pot = 0.0
        self.street = 0
        self.history = []   # list of dicts: {seat, street, action, amount, label}
        self.result = HandResult(self.n)

    def _draw(self, k):
        cards = self.deck[self._deck_idx:self._deck_idx + k]
        self._deck_idx += k
        return cards

    # ----- pot / chips helpers -----
    def _total_chips(self):
        """Total chips currently accounted for: stacks + pot."""
        return sum(self.stacks) + self.pot

    def _commit(self, seat, amount):
        """Move `amount` chips from a seat's stack into the pot (this street)."""
        amount = round(amount, 6)
        assert amount >= -1e-9, f"negative commit {amount}"
        assert amount <= self.stacks[seat] + 1e-9, (
            f"seat {seat} commit {amount} > stack {self.stacks[seat]}")
        amount = min(amount, self.stacks[seat])
        self.stacks[seat] -= amount
        self.contrib_street[seat] += amount
        self.contrib_hand[seat] += amount
        self.pot += amount
        if self.stacks[seat] <= 1e-9:
            self.stacks[seat] = 0.0
            self.allin[seat] = True

    # ----- counts -----
    def num_active(self):
        return sum(1 for s in range(self.n) if not self.folded[s])

    def num_can_act(self):
        return sum(1 for s in range(self.n) if not self.folded[s] and not self.allin[s])

    # ----- run the hand -----
    def play(self):
        # Post blinds
        sb_seat = (self.button + 1) % self.n
        bb_seat = (self.button + 2) % self.n
        self._commit(sb_seat, min(SB, self.stacks[sb_seat]))
        self._commit(bb_seat, min(BB, self.stacks[bb_seat]))
        self.history.append({"seat": sb_seat, "street": 0, "action": "post-sb", "amount": SB})
        self.history.append({"seat": bb_seat, "street": 0, "action": "post-bb", "amount": BB})

        # Preflop betting (first to act = UTG = button+3)
        first = (self.button + 3) % self.n
        self._betting_round(first_to_act=first, preflop=True,
                            current_bet=BB, last_raise=BB)

        # Postflop streets
        for street in range(1, 4):
            if self._hand_over():
                break
            self.street = street
            self._deal_board(street)
            # reset street contributions
            self.contrib_street = [0.0] * self.n
            # postflop first to act = first non-folded seat left of button (SB onward)
            first = self._first_active_after(self.button)
            if self.num_can_act() >= 1:
                self._betting_round(first_to_act=first, preflop=False,
                                    current_bet=0.0, last_raise=BB)

        # track street reached
        self.result.street_reached = self.street if not self._only_one_left() else self.street

        # Showdown / award pot
        self._resolve()

        # Compute net per seat
        for s in range(self.n):
            self.result.net[s] = self.stacks[s] - START_STACK

        # Sanity: chip conservation across the whole hand
        total_after = sum(self.stacks)
        assert abs(total_after - START_STACK * self.n) < 1e-6, (
            f"chip conservation broken: {total_after} vs {START_STACK*self.n}")

        return self.result

    def _deal_board(self, street):
        if street == 1:
            self.board += self._draw(3)
        elif street in (2, 3):
            self.board += self._draw(1)

    def _first_active_after(self, seat):
        for i in range(1, self.n + 1):
            s = (seat + i) % self.n
            if not self.folded[s] and not self.allin[s]:
                return s
        # everyone folded/all-in
        for i in range(1, self.n + 1):
            s = (seat + i) % self.n
            if not self.folded[s]:
                return s
        return (seat + 1) % self.n

    def _hand_over(self):
        return self._only_one_left()

    def _only_one_left(self):
        return self.num_active() <= 1

    # ----- one betting round -----
    def _betting_round(self, first_to_act, preflop, current_bet, last_raise):
        """Run a single street of betting.

        current_bet: highest total *this-street* contribution required to stay in.
                     Preflop this starts at BB (the blind); postflop at 0.
        last_raise:  size of the last full raise (for min-raise enforcement);
                     min legal bet/raise increment.
        """
        n = self.n
        # Determine who still needs to act. A player needs to act if not folded,
        # not all-in, and either hasn't matched current_bet or hasn't acted since
        # the last raise.
        acted_since_raise = set()   # seats that have acted since the last full raise

        # Preflop: the BB has "option" — even if no raise, BB acts last.
        # We handle this by treating the BB as not yet having acted.
        seat = first_to_act
        # Guard against infinite loops
        safety = 0
        max_iters = n * 60

        while True:
            safety += 1
            assert safety < max_iters, "betting loop runaway"

            # Stop if only one active player remains
            if self._only_one_left():
                break
            # Stop if nobody can act
            if self.num_can_act() == 0:
                break

            # Has the round closed? Round closes when every player who can act has
            # acted since the last raise AND has matched the current bet.
            if self._round_closed(current_bet, acted_since_raise):
                break

            # Skip players who folded or are all-in
            if self.folded[seat] or self.allin[seat]:
                seat = (seat + 1) % n
                continue

            # If this seat has already matched and acted since last raise, skip
            need = round(current_bet - self.contrib_street[seat], 6)
            if seat in acted_since_raise and need <= 1e-9:
                seat = (seat + 1) % n
                continue

            # Build the view and ask for a decision
            action, amount = self._ask(seat, current_bet, last_raise, preflop)

            to_call = max(0.0, round(current_bet - self.contrib_street[seat], 6))

            if action == FOLD:
                # Folding when you could check is allowed but pointless; honor it.
                self.folded[seat] = True
                self.history.append({"seat": seat, "street": self.street,
                                     "action": FOLD, "amount": 0.0})
                acted_since_raise.add(seat)

            elif action in (CHECK, CALL):
                if to_call <= 1e-9:
                    # check
                    self.history.append({"seat": seat, "street": self.street,
                                         "action": CHECK, "amount": 0.0})
                else:
                    pay = min(to_call, self.stacks[seat])
                    self._commit(seat, pay)
                    self.history.append({"seat": seat, "street": self.street,
                                         "action": CALL, "amount": pay})
                acted_since_raise.add(seat)

            elif action in (BET, RAISE, ALLIN):
                # Interpret `amount` as the total amount to bet/raise TO this street.
                target = self._sanitize_raise_to(seat, action, amount,
                                                 current_bet, last_raise)
                add = round(target - self.contrib_street[seat], 6)
                add = min(add, self.stacks[seat])
                is_allin = (add >= self.stacks[seat] - 1e-9)
                new_total = self.contrib_street[seat] + add
                raise_increment = round(new_total - current_bet, 6)

                self._commit(seat, add)
                act_name = ALLIN if self.allin[seat] else (
                    BET if current_bet <= 1e-9 else RAISE)
                self.history.append({"seat": seat, "street": self.street,
                                     "action": act_name, "amount": add,
                                     "to": new_total})

                if new_total > current_bet + 1e-9:
                    # This is a (re)open of the action IF it's a full raise.
                    full_raise = raise_increment >= last_raise - 1e-9
                    current_bet = new_total
                    if full_raise:
                        last_raise = raise_increment
                        # everyone else must act again
                        acted_since_raise = {seat}
                    else:
                        # short all-in: does NOT reopen action for players who
                        # already acted; they only owe the difference if they
                        # haven't matched. Mark this seat as acted.
                        acted_since_raise.add(seat)
                else:
                    acted_since_raise.add(seat)

            else:
                raise ValueError(f"unknown action {action!r}")

            seat = (seat + 1) % n

        # Assert no side pot is needed: among all-in players, contributions can
        # differ legitimately only if a player went all-in for less. With equal
        # 100bb starting stacks AND nobody having folded mid-all-in for a
        # different amount, the all-in totals must be equal OR be the max. We
        # check the strong invariant the task asks for: any two players who are
        # BOTH all-in must have the same total hand contribution (equal stacks).
        allin_contribs = [self.contrib_hand[s] for s in range(n) if self.allin[s]]
        if len(allin_contribs) >= 2:
            hi = max(allin_contribs)
            lo = min(allin_contribs)
            assert abs(hi - lo) < 1e-6, (
                f"SIDE POT NEEDED: all-in contributions differ {allin_contribs} "
                f"-- equal-stack invariant violated (bug).")

    def _round_closed(self, current_bet, acted_since_raise):
        for s in range(self.n):
            if self.folded[s] or self.allin[s]:
                continue
            if s not in acted_since_raise:
                return False
            if round(current_bet - self.contrib_street[s], 6) > 1e-9:
                return False
        return True

    def _sanitize_raise_to(self, seat, action, amount, current_bet, last_raise):
        """Clamp a requested 'raise/bet to' amount to a legal value.

        Returns the total street contribution the seat should reach. If the
        request is below the min legal raise but the player has chips, bump to
        min-raise; if the player can't afford min-raise, it's an all-in (any
        size allowed). If action is ALLIN, go all-in regardless.
        """
        stack_total = self.contrib_street[seat] + self.stacks[seat]  # max we can reach
        if action == ALLIN:
            return stack_total

        min_to = self._min_raise_to(current_bet, last_raise)
        # amount is a "raise to" target; clamp
        target = amount
        if target > stack_total:
            target = stack_total
        if target < min_to:
            # can the player afford the min raise?
            if stack_total >= min_to - 1e-9:
                target = min_to
            else:
                target = stack_total   # all-in short
        return round(target, 6)

    def _min_raise_to(self, current_bet, last_raise):
        if current_bet <= 1e-9:
            # opening bet: min bet = 1bb
            return BB
        return round(current_bet + last_raise, 6)

    def _ask(self, seat, current_bet, last_raise, preflop):
        player = self.players[seat]
        to_call = max(0.0, round(current_bet - self.contrib_street[seat], 6))
        view = PlayerView(
            seat=seat,
            hole=list(self.hole[seat]),
            board=list(self.board),
            street=self.street,
            pot=round(self.pot, 6),
            to_call=to_call,
            current_bet=current_bet,
            my_contrib_street=self.contrib_street[seat],
            my_contrib_hand=self.contrib_hand[seat],
            stack=self.stacks[seat],
            start_stack=START_STACK,
            num_active=self.num_active(),
            num_can_act=self.num_can_act(),
            position=self.labels[seat],
            button=self.button,
            min_raise_to=self._min_raise_to(current_bet, last_raise),
            last_raise_size=last_raise,
            history=list(self.history),
            big_blind=BB,
        )
        if player.sees_all:
            view.all_holes = [(s, list(self.hole[s])) for s in range(self.n)
                              if not self.folded[s]]
            view.folded = list(self.folded)
            view.contrib_hand = list(self.contrib_hand)

        action, amount = player.decide(view)
        # Normalize
        if action not in (FOLD, CHECK, CALL, BET, RAISE, ALLIN):
            raise ValueError(f"player {seat} returned bad action {action!r}")
        if amount is None:
            amount = 0.0
        return action, float(amount)

    # ----- resolution -----
    def _resolve(self):
        live = [s for s in range(self.n) if not self.folded[s]]
        if len(live) == 1:
            # uncontested
            self.stacks[live[0]] += self.pot
            self.result.winners = [live[0]]
            self.pot = 0.0
            return

        # Complete the board to 5 cards if the hand ran out of action early
        while len(self.board) < 5:
            self.board += self._draw(1)

        # Showdown
        scores = {}
        for s in live:
            scores[s] = poker_sim.eval7(self.hole[s] + self.board)
        best = max(scores.values())
        winners = [s for s in live if scores[s] == best]
        share = self.pot / len(winners)
        for s in winners:
            self.stacks[s] += share
        self.result.winners = winners
        self.result.went_to_showdown = True
        self.pot = 0.0


# ---------------------------------------------------------------------------
# Convenience: play many hands and accumulate net per seat
# ---------------------------------------------------------------------------
def play_hand(players, button, rng, hole_cards=None):
    gs = GameState(players, button, rng, hole_cards=hole_cards)
    return gs.play(), gs
