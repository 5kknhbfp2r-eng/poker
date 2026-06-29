#!/usr/bin/env python3
"""
tourney_engine.py - Single-table No-Limit Hold'em TOURNAMENT (SNG) engine.

Stdlib only, Python 3.10. Built to stress-test a fixed CASH strategy (hero.py +
archetypes.py) under tournament conditions: carry-over stacks, busts, escalating
blinds, and ICM. The bots are UNCHANGED -- the whole point is to measure whether
a cash strategy with no push/fold or ICM awareness survives.

KEY DIFFERENCES FROM engine.py (the cash engine):
  - Stacks CARRY OVER hand to hand. A player whose stack hits 0 is ELIMINATED.
  - Blinds ESCALATE on a level schedule (every LEVEL_EVERY hands).
  - Button rotates over the SURVIVING players each hand.
  - Unequal stacks => SIDE POTS. We build main + side pots with a standard
    layered algorithm and award each pot only among players eligible for it.
  - A player with stack < the blind posts all-in for less.

VIEW COMPATIBILITY: we reuse engine.PlayerView so the bots see EXACTLY the same
fields they do in the cash engine. The only semantic differences:
  - view.start_stack = the player's stack at the START of the current hand (so the
    hero's "% of start-of-hand stack" Kelly sizing scales as stacks shrink).
  - view.big_blind  = the CURRENT level's big blind.
  - view.stack      = current remaining stack (carried over, not reset to 100bb).

The betting-round logic mirrors engine.py's PATTERN (full-raise reopen rules,
short all-in does not reopen, BB option preflop, min-raise = last full raise),
but uses integer chips and supports side pots.
"""

import engine
import poker_sim

# Action constants (re-exported from engine for convenience / parity)
FOLD = engine.FOLD
CHECK = engine.CHECK
CALL = engine.CALL
BET = engine.BET
RAISE = engine.RAISE
ALLIN = engine.ALLIN

# ---------------------------------------------------------------------------
# Tournament configuration
# ---------------------------------------------------------------------------
NUM_PLAYERS = 6
START_STACK = 1500          # chips each player starts with
LEVEL_EVERY = 20            # hands per blind level
MAX_HANDS = 2000            # safety cap to avoid infinite loops

# Blind schedule: (small_blind, big_blind) per level. After the explicit list
# we keep multiplying the big blind by ~1.5x per level (SB = BB/2), which forces
# stacks to shorten over time so the tournament always terminates.
_BASE_SCHEDULE = [
    (10, 20),
    (15, 30),
    (25, 50),
    (50, 100),
    (75, 150),
    (100, 200),
    (150, 300),
    (200, 400),
    (300, 600),
    (500, 1000),
]


def blinds_for_level(level):
    """Return (sb, bb) for a 0-indexed level, extending the base schedule by ~1.5x."""
    if level < len(_BASE_SCHEDULE):
        return _BASE_SCHEDULE[level]
    # Extend: keep ~1.5x per level beyond the table, SB = BB // 2 (rounded).
    sb, bb = _BASE_SCHEDULE[-1]
    extra = level - (len(_BASE_SCHEDULE) - 1)
    for _ in range(extra):
        bb = int(round(bb * 1.5))
        sb = bb // 2
    return (sb, bb)


# ---------------------------------------------------------------------------
# Side-pot construction
# ---------------------------------------------------------------------------
def build_side_pots(contrib_hand, folded):
    """Build main + side pots from per-seat total hand contributions.

    Standard layered algorithm:
      - Sort the DISTINCT positive contribution amounts ascending.
      - Peel one layer at a time: a layer of height (this_level - prev_level) is
        contributed by every seat whose total contribution >= this_level. The
        layer's chips = height * (#contributors). Eligible winners of that layer
        are the contributors who have NOT folded.
      - A folded player's chips still go INTO the pots (dead money) but the
        folded player is never eligible to win.

    Args:
      contrib_hand: list[int], total chips each seat put in this hand.
      folded:       list[bool], whether each seat folded.

    Returns: list of pots, each a dict {"amount": int, "eligible": [seats]}.
             Pots are ordered main-first. eligible = seats who can WIN that pot
             (contributed to it AND did not fold).
    """
    n = len(contrib_hand)
    levels = sorted({c for c in contrib_hand if c > 0})
    pots = []
    prev = 0
    for lvl in levels:
        height = lvl - prev
        contributors = [s for s in range(n) if contrib_hand[s] >= lvl]
        amount = height * len(contributors)
        eligible = [s for s in contributors if not folded[s]]
        if amount > 0:
            pots.append({"amount": amount, "eligible": eligible})
        prev = lvl
    return pots


# ---------------------------------------------------------------------------
# One tournament hand
# ---------------------------------------------------------------------------
class TourneyHand:
    """Plays exactly one hand among the seated (surviving) players.

    seats:        list of seat indices that are still in the tournament (in table
                  order). Length is the number of remaining players this hand.
    players:      dict seat -> engine.Player.
    stacks:       dict seat -> current chip stack (carried over). MUTATED in place.
    button_seat:  seat index of the button (must be in `seats`).
    sb, bb:       current blind level.
    rng:          random.Random for the deck.
    """

    def __init__(self, seats, players, stacks, button_seat, sb, bb, rng):
        self.seats = list(seats)
        self.players = players
        self.stacks = stacks
        self.button_seat = button_seat
        self.sb = sb
        self.bb = bb
        self.rng = rng

        self.n = len(self.seats)
        # ordered list starting from the button for rotation math
        bi = self.seats.index(button_seat)
        # rotation order of seats clockwise from button
        self.order = [self.seats[(bi + i) % self.n] for i in range(self.n)]

        # position labels (only meaningful for the bots' positional opens)
        self.labels = self._position_labels()

        # start-of-hand stacks (for the view's start_stack)
        self.start_stacks = {s: stacks[s] for s in self.seats}

        # per-seat hand state (keyed by seat index)
        self.contrib_street = {s: 0 for s in self.seats}
        self.contrib_hand = {s: 0 for s in self.seats}
        self.folded = {s: False for s in self.seats}
        self.allin = {s: False for s in self.seats}

        # deal
        deck = list(poker_sim.FULL_DECK)
        rng.shuffle(deck)
        self.deck = deck
        self._deck_idx = 0
        self.hole = {s: self._draw(2) for s in self.order}

        self.board = []
        self.street = 0
        self.history = []   # list of dicts (engine-compatible action records)

        self.total_chips_start = sum(stacks[s] for s in self.seats)

    # ---- position labels (heads-up and short-handed aware) ----
    def _position_labels(self):
        """Assign engine-style labels. For <6 players the bots only use these as
        loose opening-range keys; we map by distance from the button using the
        same naming engine.position_labels uses, truncated to the live count."""
        names_by_offset = {0: "BTN", 1: "SB", 2: "BB", 3: "UTG", 4: "HJ", 5: "CO"}
        labels = {}
        for i, s in enumerate(self.order):
            labels[s] = names_by_offset.get(i, "UTG")
        # Heads-up: button is SB. Keep BTN label for button (bots treat BTN as
        # widest-range, which is correct for the HU button).
        return labels

    def _draw(self, k):
        cards = self.deck[self._deck_idx:self._deck_idx + k]
        self._deck_idx += k
        return cards

    # ---- chip movement ----
    def _commit(self, seat, amount):
        """Move `amount` chips from a seat's stack into the pot (this street)."""
        assert amount >= 0, f"negative commit {amount}"
        amount = min(amount, self.stacks[seat])
        self.stacks[seat] -= amount
        self.contrib_street[seat] += amount
        self.contrib_hand[seat] += amount
        if self.stacks[seat] <= 0:
            self.stacks[seat] = 0
            self.allin[seat] = True

    def _pot_total(self):
        return sum(self.contrib_hand.values())

    # ---- counts ----
    def num_active(self):
        return sum(1 for s in self.seats if not self.folded[s])

    def num_can_act(self):
        return sum(1 for s in self.seats if not self.folded[s] and not self.allin[s])

    def _only_one_left(self):
        return self.num_active() <= 1

    # ---- run the hand ----
    def play(self):
        sb_seat, bb_seat = self._blind_seats()

        # Post blinds (a short player posts all-in for less).
        self._commit(sb_seat, min(self.sb, self.stacks[sb_seat]))
        self.history.append({"seat": sb_seat, "street": 0, "action": "post-sb",
                             "amount": min(self.sb, self.contrib_hand[sb_seat])})
        self._commit(bb_seat, min(self.bb, self.stacks[bb_seat]))
        self.history.append({"seat": bb_seat, "street": 0, "action": "post-bb",
                             "amount": self.contrib_hand[bb_seat]})

        # Preflop: first to act is the seat after the BB.
        first = self._seat_after(bb_seat)
        self._betting_round(first_to_act=first, preflop=True,
                            current_bet=self.bb, last_raise=self.bb,
                            bb_seat=bb_seat)

        # Postflop streets
        for street in range(1, 4):
            if self._only_one_left():
                break
            self.street = street
            self._deal_board(street)
            for s in self.seats:
                self.contrib_street[s] = 0
            if self.num_can_act() >= 1:
                first = self._first_active_after(self.button_seat)
                self._betting_round(first_to_act=first, preflop=False,
                                    current_bet=0, last_raise=self.bb,
                                    bb_seat=None)

        # Resolve pots
        self._resolve()

        # Chip conservation within the hand
        total_after = sum(self.stacks[s] for s in self.seats)
        assert total_after == self.total_chips_start, (
            f"hand chip conservation broken: {total_after} vs "
            f"{self.total_chips_start}")

    def _blind_seats(self):
        """Return (sb_seat, bb_seat). Heads-up: button posts the SB."""
        if self.n == 2:
            sb_seat = self.button_seat
            bb_seat = self.order[1]
        else:
            sb_seat = self.order[1]
            bb_seat = self.order[2]
        return sb_seat, bb_seat

    def _seat_after(self, seat):
        i = self.order.index(seat)
        return self.order[(i + 1) % self.n]

    def _deal_board(self, street):
        if street == 1:
            self.board += self._draw(3)
        elif street in (2, 3):
            self.board += self._draw(1)

    def _first_active_after(self, seat):
        i = self.order.index(seat)
        for k in range(1, self.n + 1):
            s = self.order[(i + k) % self.n]
            if not self.folded[s] and not self.allin[s]:
                return s
        for k in range(1, self.n + 1):
            s = self.order[(i + k) % self.n]
            if not self.folded[s]:
                return s
        return self.order[(i + 1) % self.n]

    # ---- one betting round ----
    def _betting_round(self, first_to_act, preflop, current_bet, last_raise,
                       bb_seat):
        """Run a single street. Mirrors engine.py's reopen logic with side-pot
        awareness (short all-in does not reopen action for already-acted seats)."""
        acted_since_raise = set()
        # Preflop BB option: even with no raise, BB gets to act last. We model
        # this by NOT pre-marking the BB as acted; the loop naturally gives the
        # BB an action when it comes around because current_bet == BB and the BB
        # has contributed BB (need==0) but is not in acted_since_raise.
        seat = first_to_act
        safety = 0
        max_iters = self.n * 80

        # Track whether BB has had its option (so we don't loop forever once BB
        # checks with no raise outstanding).
        bb_has_option = preflop and bb_seat is not None

        while True:
            safety += 1
            assert safety < max_iters, "betting loop runaway"

            if self._only_one_left():
                break
            if self.num_can_act() == 0:
                break
            if self._round_closed(current_bet, acted_since_raise, bb_has_option,
                                  bb_seat):
                break

            if self.folded[seat] or self.allin[seat]:
                seat = self._seat_after(seat)
                continue

            need = current_bet - self.contrib_street[seat]
            already_acted = seat in acted_since_raise
            is_bb_option = (bb_has_option and seat == bb_seat and need <= 0
                            and not already_acted)
            if already_acted and need <= 0 and not is_bb_option:
                seat = self._seat_after(seat)
                continue

            action, amount = self._ask(seat, current_bet, last_raise, preflop)
            to_call = max(0, current_bet - self.contrib_street[seat])

            if action == FOLD:
                self.folded[seat] = True
                self.history.append({"seat": seat, "street": self.street,
                                     "action": FOLD, "amount": 0})
                acted_since_raise.add(seat)
                if seat == bb_seat:
                    bb_has_option = False

            elif action in (CHECK, CALL):
                if to_call <= 0:
                    self.history.append({"seat": seat, "street": self.street,
                                         "action": CHECK, "amount": 0})
                else:
                    pay = min(to_call, self.stacks[seat])
                    self._commit(seat, pay)
                    self.history.append({"seat": seat, "street": self.street,
                                         "action": CALL, "amount": pay})
                acted_since_raise.add(seat)
                if seat == bb_seat:
                    bb_has_option = False

            elif action in (BET, RAISE, ALLIN):
                target = self._sanitize_raise_to(seat, action, amount,
                                                 current_bet, last_raise)
                add = min(target - self.contrib_street[seat], self.stacks[seat])
                new_total = self.contrib_street[seat] + add
                raise_increment = new_total - current_bet

                self._commit(seat, add)
                act_name = ALLIN if self.allin[seat] else (
                    BET if current_bet <= 0 else RAISE)
                self.history.append({"seat": seat, "street": self.street,
                                     "action": act_name, "amount": add,
                                     "to": new_total})

                if new_total > current_bet:
                    full_raise = raise_increment >= last_raise
                    current_bet = new_total
                    if full_raise:
                        last_raise = raise_increment
                        acted_since_raise = {seat}
                    else:
                        # short all-in: does not reopen action
                        acted_since_raise.add(seat)
                    # Any raise removes the BB's free option: the BB now faces a
                    # bet and must call/fold/raise like anyone else.
                    bb_has_option = False
                else:
                    acted_since_raise.add(seat)
                if seat == bb_seat:
                    bb_has_option = False

            else:
                raise ValueError(f"unknown action {action!r}")

            seat = self._seat_after(seat)

    def _round_closed(self, current_bet, acted_since_raise, bb_has_option,
                      bb_seat):
        # The BB only retains its free option if it is still live AND able to act
        # (a BB who posted all-in for less than the blind, or who folded, cannot
        # take an option -- otherwise the round would never close).
        if (bb_has_option and bb_seat is not None
                and not self.folded[bb_seat] and not self.allin[bb_seat]):
            # BB still owed its option even though it has matched the blind.
            return False
        for s in self.seats:
            if self.folded[s] or self.allin[s]:
                continue
            if s not in acted_since_raise:
                return False
            if current_bet - self.contrib_street[s] > 0:
                return False
        return True

    def _sanitize_raise_to(self, seat, action, amount, current_bet, last_raise):
        """Clamp a 'raise/bet to' total to a legal integer value."""
        stack_total = self.contrib_street[seat] + self.stacks[seat]
        if action == ALLIN:
            return stack_total
        min_to = self._min_raise_to(current_bet, last_raise)
        target = int(round(amount))
        if target > stack_total:
            target = stack_total
        if target < min_to:
            if stack_total >= min_to:
                target = min_to
            else:
                target = stack_total   # all-in short
        return target

    def _min_raise_to(self, current_bet, last_raise):
        if current_bet <= 0:
            return self.bb
        return current_bet + last_raise

    def _ask(self, seat, current_bet, last_raise, preflop):
        player = self.players[seat]
        to_call = max(0, current_bet - self.contrib_street[seat])
        view = engine.PlayerView(
            seat=seat,
            hole=list(self.hole[seat]),
            board=list(self.board),
            street=self.street,
            pot=self._pot_total(),
            to_call=to_call,
            current_bet=current_bet,
            my_contrib_street=self.contrib_street[seat],
            my_contrib_hand=self.contrib_hand[seat],
            stack=self.stacks[seat],
            start_stack=self.start_stacks[seat],
            num_active=self.num_active(),
            num_can_act=self.num_can_act(),
            position=self.labels[seat],
            button=self.button_seat,
            min_raise_to=self._min_raise_to(current_bet, last_raise),
            last_raise_size=last_raise,
            history=list(self.history),
            big_blind=self.bb,
            players_left=len(self.seats),
        )
        if player.sees_all:
            view.all_holes = [(s, list(self.hole[s])) for s in self.seats
                              if not self.folded[s]]
            view.folded = [self.folded.get(s, True) for s in range(NUM_PLAYERS)]
            view.contrib_hand = [self.contrib_hand.get(s, 0)
                                 for s in range(NUM_PLAYERS)]

        action, amount = player.decide(view)
        if action not in (FOLD, CHECK, CALL, BET, RAISE, ALLIN):
            raise ValueError(f"player {seat} returned bad action {action!r}")
        if amount is None:
            amount = 0
        return action, float(amount)

    # ---- resolution with side pots ----
    def _resolve(self):
        live = [s for s in self.seats if not self.folded[s]]
        pot_total = self._pot_total()

        if len(live) == 1:
            # Uncontested: winner gets the whole pot (still correct even with
            # side pots, because nobody else can win any layer).
            self.stacks[live[0]] += pot_total
            return

        # Complete the board to 5 cards if action ended early.
        while len(self.board) < 5:
            self.board += self._draw(1)

        # Evaluate every live player's best hand once.
        scores = {s: poker_sim.eval7(self.hole[s] + self.board) for s in live}

        # Build pots from total hand contributions.
        contrib_list = [self.contrib_hand[s] if s in self.contrib_hand else 0
                        for s in range(NUM_PLAYERS)]
        folded_list = [self.folded.get(s, True) for s in range(NUM_PLAYERS)]
        pots = build_side_pots(contrib_list, folded_list)

        # Award each pot to the best eligible hand(s); split ties. Remainder
        # chips from an odd split go to the earliest eligible seat in table order
        # starting left of the button (standard rule), to keep integers exact.
        for pot in pots:
            elig = [s for s in pot["eligible"] if s in scores]
            if not elig:
                # No eligible non-folded contributor (everyone in this layer
                # folded). This can't normally happen because the top layer is
                # always contributed by the last aggressor who is live; but guard
                # by giving it to the best live hand overall.
                elig = live
            best = max(scores[s] for s in elig)
            winners = [s for s in elig if scores[s] == best]
            amount = pot["amount"]
            base = amount // len(winners)
            rem = amount - base * len(winners)
            for s in winners:
                self.stacks[s] += base
            # distribute the odd remainder deterministically by table order from
            # left of the button
            if rem > 0:
                ordered_winners = self._winners_in_award_order(winners)
                for k in range(rem):
                    self.stacks[ordered_winners[k % len(ordered_winners)]] += 1

    def _winners_in_award_order(self, winners):
        """Order winners starting from the first seat left of the button."""
        bi = self.order.index(self.button_seat)
        order_from_sb = [self.order[(bi + 1 + i) % self.n] for i in range(self.n)]
        return [s for s in order_from_sb if s in winners]


# ---------------------------------------------------------------------------
# Full tournament
# ---------------------------------------------------------------------------
class Tournament:
    """Run a single-table SNG to completion. Returns finish positions.

    players: list of NUM_PLAYERS engine.Player objects, indexed by seat.
    rng:     random.Random (deck + everything).

    After run(), self.finish[seat] = finishing place (1=winner .. NUM_PLAYERS=first
    out). self.hero_seat-agnostic; the caller maps seats to identities.
    """

    def __init__(self, players, rng):
        assert len(players) == NUM_PLAYERS
        self.players = {s: players[s] for s in range(NUM_PLAYERS)}
        self.rng = rng
        self.stacks = {s: START_STACK for s in range(NUM_PLAYERS)}
        self.alive = list(range(NUM_PLAYERS))
        self.finish = {}            # seat -> finishing place
        self.button_seat = 0
        self.hands_played = 0
        self.total_chips = START_STACK * NUM_PLAYERS

        # Per-seat tracking for ICM / blind-pressure metrics.
        self.bust_bb_at_elim = {}   # seat -> big blinds the seat had when busting
        # chip-leader tracking: did this seat ever hold the strict chip lead?
        self.was_chip_leader = {s: False for s in range(NUM_PLAYERS)}

    def _level(self):
        return self.hands_played // LEVEL_EVERY

    def run(self):
        while len(self.alive) > 1 and self.hands_played < MAX_HANDS:
            self._update_chip_leader()
            sb, bb = blinds_for_level(self._level())

            seats = self._ordered_alive()
            stacks_before = sum(self.stacks[s] for s in seats)

            hand = TourneyHand(seats, self.players, self.stacks,
                               self.button_seat, sb, bb, self.rng)
            hand.play()
            self.hands_played += 1

            # Chip conservation across the hand at the tournament level.
            stacks_after = sum(self.stacks[s] for s in seats)
            assert stacks_after == stacks_before, (
                f"tournament chip conservation broken on hand "
                f"{self.hands_played}: {stacks_after} vs {stacks_before}")
            assert sum(self.stacks.values()) == self.total_chips, (
                "global chip total drifted")

            # Eliminations: anyone at 0 chips is out. Multiple busts in one hand
            # are ranked by their stack at the START of the hand (more chips =
            # better finish), the standard SNG tie-break.
            busted = [s for s in seats if self.stacks[s] == 0
                      and s not in self.finish]
            if busted:
                busted.sort(key=lambda s: hand.start_stacks[s])  # smallest first
                remaining = len(self.alive) - len(busted)
                # The first to bust (smallest start stack) gets the worst place.
                place = remaining + len(busted)
                for s in busted:
                    self.finish[s] = place
                    self.bust_bb_at_elim[s] = 0.0 / bb  # 0 stack; died this hand
                    # bb count at elimination: how many BBs they had at the START
                    # of the bust hand (proxy for "short vs deep when they died").
                    self.bust_bb_at_elim[s] = hand.start_stacks[s] / bb
                    place -= 1
                self.alive = [s for s in self.alive if s not in busted]

            # Rotate button to the next alive seat.
            self._advance_button()

        # Safety cap hit (or normal finish). Rank any survivors by stack.
        if len(self.alive) == 1:
            self.finish[self.alive[0]] = 1
        else:
            # MAX_HANDS hit with >1 alive: rank remaining by stack (most = best).
            survivors = sorted(self.alive, key=lambda s: self.stacks[s],
                               reverse=True)
            place = 1
            for s in survivors:
                if s not in self.finish:
                    self.finish[s] = place
                    place += 1

        # finish must be a permutation of 1..NUM_PLAYERS
        assert sorted(self.finish.values()) == list(range(1, NUM_PLAYERS + 1)), (
            f"bad finish permutation: {self.finish}")
        return self.finish

    def _ordered_alive(self):
        """Alive seats in table order (ascending seat index)."""
        return sorted(self.alive)

    def _advance_button(self):
        """Move the button to the next alive seat clockwise."""
        if len(self.alive) <= 1:
            return
        s = self.button_seat
        for _ in range(NUM_PLAYERS):
            s = (s + 1) % NUM_PLAYERS
            if s in self.alive:
                self.button_seat = s
                return

    def _update_chip_leader(self):
        if not self.alive:
            return
        best = max(self.stacks[s] for s in self.alive)
        leaders = [s for s in self.alive if self.stacks[s] == best]
        # strict chip lead only (sole leader)
        if len(leaders) == 1:
            self.was_chip_leader[leaders[0]] = True


def run_tournament(players, rng):
    """Convenience: run one tournament, return (finish_dict, tournament_obj)."""
    t = Tournament(players, rng)
    t.run()
    return t.finish, t
