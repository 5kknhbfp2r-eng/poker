# The TAG Card — a simple, memorizable tight-aggressive strategy

A complete 6-max strategy you can hold in your head — **cash up top, tournaments at the
bottom.** No reads, no math at the table — just position, hand tiers, and "bet when you have
it, give up when they fight." The only thing tournaments change is a **stack-depth gear shift**.

**Tested (sim):** **slightly beats** a solid reg — **+1.2 ±0.5 bb/100 over 22M hands** vs the
`tag` bot — while **crushing** loose/passive players (+197 vs a calling station, +178 vs a
fish, +64 at a mixed table; +15 vs a strong solver-style reg). Breakeven-or-better vs a good
player is the ceiling, and this clears it with rules you can memorize. The edge over a reg
comes entirely from **stealing wide on the button** (tight players over-fold their blinds);
the rest is just not bleeding. (Magnitudes vs fixed bots are optimistic — trust the signs.)

---

## Preflop — always RAISE or FOLD (never limp). Open to 2.5bb.

Open by position (tight early, wide late):

| Position | Open ~% | Memorize as |
|---|---|---|
| **UTG / HJ** (early) | ~14–17% | big pairs + big broadways: **77+, AJ+, KQ, ATs+, KJs+, QJs** |
| **CO** | ~30% | add medium/small pairs, suited aces, broadways, connectors: **44+, A7s+, K9s+, Q9s+, J9s+, T9s, 98s, ATo+, KJo+** |
| **BTN** | ~48% | **open WIDE — the button is the money seat:** any pair, any suited ace, most suited hands (K7s+, Q8s+, J8s+, T8s+, suited connectors to 54s), broadway/ace offsuits (A8o+, KTo+, QTo+, JTo) — roughly half your hands |
| **SB** | ~38% | steal wide (a bit tighter than the button) — **raise, never limp** |
| **BB** | — | no raise in front → **check** (see the flop free) |

> **The one move that beats the reg:** steal the button (and SB) *wide*. Tight players fold
> their blinds far too often, so most of these opens just win the blinds uncontested.

**Facing a raise:**
- **3-bet QQ+, AK** (pot-sized) — value only, **no bluffs**.
- Otherwise **call the top ~12%** (pairs, suited broadways, AQ, suited aces) — at a fair
  price only (≤ ~12% of your stack). **Fold the rest.** Don't cold-call junk out of position.

---

## Postflop — "top pair to bet one, two pair to stack off."

Hand tiers (all you need to track):
- **STRONG = two pair or better** (sets, straights, flushes, …)
- **PAIR = top pair or an overpair**
- **WEAK = everything else** (middle/bottom pair, draws, air)

**When it's checked to you:**
- **PAIR or STRONG → bet ½ pot** (value).
- **A draw → bet ½ pot** (semi-bluff, flop/turn).
- **Air → stab ½ pot about 1 in 8.**
- Use the **same ½-pot size for everything** so you're never read by your sizing.

**Facing a bet:**
- **STRONG:** call. **Raise only a SET or better** (trap/value). **Do NOT stack off two
  pair** to a pot-sized bet or a raise — a tight player's raise is the near-nuts.
- **PAIR (top pair / overpair):** call **one** bet up to ~½ pot. **Fold** to a bigger bet
  or to a second/third barrel.
- **Draw:** call only at a good price (≤ ~⅓ pot).
- **WEAK / air:** fold.

**Golden rules:** When you bet big, you have it. Bluff rarely. **Never hero-call a tight
player** — they're not bluffing. The money comes from value-betting the players who call
too much, not from outplaying the good regs (you can't — break even and move on).

---

# Tournament gears — shift by your stack (M = your chips ÷ the big blind)

Everything above still applies. The **only** change for tournaments: as your stack shrinks,
switch gears. A TAG with no gear-shift gets **blinded to death**; with it, you accumulate.

| Stack (M) | Gear | What to do |
|---|---|---|
| **> 25bb (deep)** | the cash TAG card | positional opens, 3-bet QQ+/AK, **steal the button wide** |
| **12–25bb (medium)** | **raise or fold** (no flatting) | open 2.2bb (or open-**shove** your best); **3-bet SHOVE** QQ+/AK over an open; fold the rest |
| **≤ 12bb (short)** | **shove or fold** | jam first-in by position; call a jam only with a tight range |

**Short-stack (≤12bb) first-in SHOVE width** — the shorter you are, the wider you jam
(middle-position base; **×1.5 wider on the BTN/SB**, tighter from UTG, jam almost anything heads-up):

| Your stack | Shove ~top |
|---|---|
| ~12bb | ~22% (pairs, A9s+/ATo+, KQ, suited broadways) |
| ~8bb | ~32% (any pair, any suited ace, A9o+, KJ+) |
| ~6bb | ~42% (any ace, broadways, K9s+, suited connectors) |
| ≤5bb | ~55% (any two playable cards) |

**Calling a jam:** much tighter — **pairs 66+, AQ+** (add AJs/KQs vs a late shove). A shove is
rarely a bluff; when unsure, fold.

**Two ICM principles:**
- **Attack the blinds when short** — they're a big slice of your stack; stealing them *is* survival.
- **On the bubble:** as a big/mid stack, pressure the *other* mid-stacks (they fold to ladder up);
  as a short stack near a pay jump, don't spew marginally — let others bust first. Never bust a big
  stack on a thin spot.

**Tested (sim):** flips the cash strategy's *losing* tournament result (−0.62 ROI — blinded out,
wins 0.5%) into a **winner: +0.25 ROI** on a mixed field, **positive vs every field type**
(nit +0.92, fish +0.74, station +0.46), matching the dedicated push/fold bot. The entire edge is
the gear-shift.
