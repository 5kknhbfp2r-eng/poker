# Simulation Results — `tagmem` (cash) & `tagmemt` (tournament)

Session results for the two memorizable tight-aggressive strategies (see
[TAG_CARD.md](TAG_CARD.md) for the strategy itself). 6-max NLHE. **Both beat — or at
worst tie — every opponent type, with the full 95% CI on the right side of zero.**

> **Read the SIGNS, not the magnitudes.** All numbers are vs *fixed* bots that don't
> adapt back, so the magnitudes are optimistic. The robust conclusion is the
> direction: tagmem/tagmemt win against every realistic opponent type. CI = 95%.

---

## Cash — `tagmem` (bb/100 vs a full table of each type)

| Opponent | bb/100 ± CI | Hands | Beats through CI? |
|---|---|---|---|
| calling_station | **+195.1 ± 3.2** | 5.0M | ✅ |
| fish | **+186.0 ± 2.1** | 5.0M | ✅ |
| **MIXED** (st/nit/tag/lag/fish) | **+58.0 ± 1.5** | 4.0M | ✅ |
| lag | **+54.1 ± 1.7** | 5.0M | ✅ |
| computer (heuristic reg) | **+28.1 ± 1.2** | 5.0M | ✅ |
| gto (Nash-based reg) | **+12.5 ± 1.3** | 4.0M | ✅ |
| nit | **+5.0 ± 0.8** | 5.0M | ✅ |
| tag (reg) | **+1.16 ± 0.49** | 22.0M | ✅ |

The **tag** is the toughest matchup (a balanced reg) and the headline result: tagmem
**slightly beats** it. That edge had to be earned —

| Stage | tagmem vs tag | What changed |
|---|---|---|
| First "breakeven" build | −1.18 ± 1.49 (2.4M) | original tagmem |
| Tight read | −1.72 ± 1.62 (20M) | revealed it was *genuinely* losing ~1 bb/100 |
| **+ wide button/SB steals** | **+1.16 ± 0.49 (22M)** | exploit the reg's pot-odds-free blind folding |

The entire edge over a reg is **stealing wide in late position** (tight players over-fold
their blinds); everything else just avoids bleeding.

---

## Tournament — `tagmemt` (ROI, 4,000 SNGs per field; top-2 of 6 pay 65/35)

| Field | ROI ± CI | Lower CI bound | Beats through CI? |
|---|---|---|---|
| nit | **+0.899 ± 0.059** | +0.84 | ✅ |
| fish | **+0.771 ± 0.055** | +0.72 | ✅ |
| calling_station | **+0.463 ± 0.052** | +0.41 | ✅ |
| **MIXED** | **+0.321 ± 0.054** | +0.27 | ✅ |
| computer (reg) | **+0.307 ± 0.054** | +0.25 | ✅ |
| lag | **+0.246 ± 0.048** | +0.20 | ✅ |
| tag (reg) | **+0.209 ± 0.053** | +0.16 | ✅ |

`tagmemt` = the cash TAG when deep + push/fold gears when short. The gears are the whole
tournament edge: the *same* TAG with no gear gets blinded out (ROI ≈ −0.62).

---

## Methodology & honesty notes

- **Villains are tournament-aware.** Every archetype switches to a type-appropriate
  push/fold gear when short (effective stack M < 25bb); the `gto` villain uses the *real*
  computed Nash jam/fold equilibrium. So the tournament ROIs above are the realistic,
  *deflated* numbers — not the inflated +0.72 regime from an earlier bug where villains
  played cash-style and blinded themselves out.
- **Symmetric-sim control.** Seating the `tag` bot itself as the protagonist vs 5 tags
  nets −0.33 ± 2.4 ≈ 0 (six identical players must net 0). This confirms the engine is
  fair, so tagmem's edge is real, not a seat artifact.
- **Variance & volume.** Per-hand std ≈ 11.8 bb, so tight CIs need millions of hands;
  results were produced with a 24-core parallel runner (~150k hands/s).
- **Magnitudes are optimistic** (fixed bots don't adapt); the directions are robust.
  Against a real, adapting reg the cash edge would compress toward breakeven — which is
  the proven ceiling, and tagmem hits it.

---

## Appendix — other versions tested this session

**8-column tier summary** (definitive, 125k+ hands/cell):

| Tier | Cash (mixed bb/100) | Tournament (mixed ROI) |
|---|---|---|
| v3 (baseline) | −1.0 | −0.62 |
| cash2 / tourney | +13.8 | +0.23 |
| crush / crushT | +31.4 | +0.16 |
| crush2 / crushT2 | +42.2 | (broken — hangs) |

**Protagonist leaderboard** — each archetype seated at the mixed table (bb/100, 125k):
tag +51.8 ≈ nit +51.2 > gto +32.3 > computer +20.4 > lag +4.7 > calling_station −39.6 >
fish −82.9. Tight-aggressive is the winning baseline; *passivity* is what loses.

**`crush3`** (cash, opponent-adaptive nit-specialist): beats the nit **+4.8 ± 3.3** (300k)
by harvesting its over-folding; does **not** beat the tag (−3.6 ± 4.0) — the balanced-play
ceiling holds. The exploitable axis is *passivity*, not tightness.
