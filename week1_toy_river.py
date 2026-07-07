#!/usr/bin/env python3
"""
week1_toy_river.py -- GTO Study, Week 1 drill (stdlib only, no downloads).

A from-scratch equilibrium solver for the canonical RIVER toy game
(polarized bettor vs. a pure bluff-catcher), to CONFIRM the two closed-form
identities you'll lean on all plan long:

    s = bet / pot
    defender MDF (call frequency)        = 1 / (1 + s)
    bluff fraction of the betting range  = s / (1 + 2s)
    (equivalently, air bluffs at frequency b = s / (1 + s))

THE GAME. On the river the bettor holds NUTS or AIR (50/50); villain holds a pure
bluff-catcher (beats air, loses to nuts). The bettor value-bets the nuts always and
bluffs air with frequency b. Villain calls a bet with frequency c. We do NOT plug in
the formulas -- we FIND the equilibrium (b, c) by FICTITIOUS PLAY (each side keeps
best-responding to the running average of the other's strategy; the averages converge
to the Nash equilibrium in a zero-sum game). Then we check the converged numbers
against the closed forms. This IS a tiny solver -- watch the identities fall out.
"""


def solve_toy_river(s, iters=300000):
    """Fictitious play on the river toy game. Returns (bluff_freq_of_air,
    call_freq, bluff_fraction_of_betting_range)."""
    P, B = 1.0, s                      # pot = 1, bet = s pots
    call_thresh = B / (P + B)          # villain calls iff bettor bluffs MORE than this
    mdf = P / (P + B)                  # bettor bluffs iff villain calls LESS than this
    b_sum = c_sum = 0.0
    b_avg = c_avg = 0.5                # start uninformed
    for t in range(1, iters + 1):
        # Villain best-responds to the bettor's average bluff frequency.
        if b_avg > call_thresh + 1e-12:
            br_call = 1.0
        elif b_avg < call_thresh - 1e-12:
            br_call = 0.0
        else:
            br_call = 0.5
        # The bettor's AIR best-responds to the villain's average call frequency.
        if c_avg < mdf - 1e-12:
            br_bluff = 1.0
        elif c_avg > mdf + 1e-12:
            br_bluff = 0.0
        else:
            br_bluff = 0.5
        c_sum += br_call
        b_sum += br_bluff
        c_avg = c_sum / t
        b_avg = b_sum / t
    bluff_frac = (0.5 * b_avg) / (0.5 + 0.5 * b_avg)   # bluffs / (value + bluffs)
    return b_avg, c_avg, bluff_frac


def main():
    print("Canonical river toy game solved by fictitious play (a tiny solver),")
    print("checked against the closed forms. FP columns should match the =formula columns.\n")
    print(f"{'bet/pot s':>9} | {'call%  (FP)':>11} {'=1/(1+s)':>9} | "
          f"{'bluff-frac (FP)':>15} {'=s/(1+2s)':>10}")
    print("-" * 64)
    for s in [0.33, 0.50, 0.66, 0.75, 1.00, 1.50, 2.00]:
        b, c, bf = solve_toy_river(s)
        print(f"{s:>9.2f} | {c:>11.3f} {1/(1+s):>9.3f} | "
              f"{bf:>15.3f} {s/(1+2*s):>10.3f}")
    print("\nTakeaways you'll reuse every week:")
    print("  * bigger bet  -> defender calls LESS (MDF down) and you bluff MORE.")
    print("  * a pot-sized bet (s=1): defend 50%, bluff = 1/3 of your betting range.")
    print("  * these are the SAME s/(1+2s) and 1/(1+s) a real solver reproduces on")
    print("    a blank river -- confirm it in TexasSolver as your Week-1 milestone.")


if __name__ == "__main__":
    main()
