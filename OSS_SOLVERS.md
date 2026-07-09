# Open-source HUNL solvers/bots — verified research (poker.3)

Multi-agent web research + adversarial verification, 2026-07-08. Hardware: 24-core / 31 GB RAM / RTX 5070; goal = approach Slumbot. Full findings/verdicts in the workflow journal.

# Is there an open-source heads-up NLHE solver/bot we can actually use?

## Short answer
**No turnkey open-source bot reaches Slumbot level on a 31 GB / RTX 5070 box out of the box â€” but two downloadable full-game bots are worth trying, and the single highest-value, lowest-risk move is to swap TexasSolver's engine for a leaner one so you can real-time-solve the TURN.** "Code exists" is true for a lot; "reaches pro level on our hardware without a cluster" is true for none of the trainable frameworks.

---

## (1) Turnkey open-source HUNL bot?

There is **no** download-and-run, verified Slumbot-level open bot. Two candidates ship pretrained full-game (preflopâ†’river) weights and are the only serious "use instead of hand-building" options:

**DecisionHoldem** â€” https://github.com/AI-Decision/DecisionHoldem (AGPL-3.0)
- The strongest open result on paper: blueprint + real-time safe depth-limited solving (the Libratus/Pluribus recipe), claims **+730 mbb/h vs Slumbot over ~20k hands** (arXiv:2201.11580), ranked #1 as "zqbAgent" (Nov 2021). CPU/CFR â€” **GPU irrelevant.**
- Ships a downloadable pretrained blueprint (`blueprint_strategy.dat` + 5 `.bin` files) so you skip the 512 GB / 3â€“4-day training. Headless `play_with_slumbot.py`.
- **Verdict: holds=false for "usable on 31 GB."** The load-bearing fact â€” RAM to *load* the blueprint at play time â€” is undocumented everywhere, and the evidence leans against fitting: the build requires `-mcmodel=large` (static data >2 GB), it was computed on a 512 GB box, download is **Baidu-only** (unanswered mirror request, issue #13), `.so` files are precompiled **Linux** binaries, and several open issues suggest the harness isn't turnkey (#3, #6, #9, #10, #11). **You must measure the play-time RAM footprint before trusting it.** This is the first thing to try, but treat feasibility as unverified.

**DyypHoldem** â€” https://github.com/lucky72s/dyypholdem (no explicit license â€” legal risk)
- The only full-game DeepStack that ships **downloadable pre-trained CFV networks** (PyTorch, Git LFS). Continual re-solving each decision â†’ genuinely full-game, not postflop-only. **Runs easily on your box** (single GPU optional, CPU fallback). Headless Slumbot player included.
- Strength inherited from the DeepHoldem lineage: **~+42 bb/100 vs Slumbot-2017** over only **2,616 hands** â€” a win, but tiny sample, old Slumbot, no independent benchmark. Call it "near-pro, unverified."

**Dead ends (don't chase):** ReBeL (Meta released Liar's Dice only, *not* the HUNL poker code), Libratus/Pluribus (never open-sourced; the "pluribus-poker-AI" repos are incomplete educational reimplementations), official AlphaHoldem (no usable code/weights released), GTO Wizard AI / Ruse (closed commercial â€” this is the true ceiling, +19.4 bb/100 vs Slumbot).

---

## (2) Frameworks we could train â€” is our hardware enough?

**No.** Every trainable framework verified `holds=false` on the "reach Slumbot level on 31 GB / RTX 5070 without a cluster" question. Concretely:

- **slumbot2019** (https://github.com/ericgjackson/slumbot2019, MIT) â€” *literally the Slumbot code*, but ships **zero weights** and is CPU tabular CFR (GPU unused). Author's own `notes/to_do`: *"Flop sumprobs for one system: 514.4 GB," "I guess I had 768 GB of RAM for CFR," "Need 540GB + 135GB = 700 GB."* You are **~20â€“25Ã— short on RAM.** You can build the toolchain and train a *weak, coarsely-abstracted* blueprint, nothing near-Nash.
- **DeepHoldem / deeper-stacker** (Lua/Torch) â€” only the preflop aux net is bundled; you must self-generate turn/flop/river CFV nets. DeepStack's original turn net was **10M subgames on 6,144 cores (~175 core-years)**; even DeepHoldem's reduced 1M-samples/street is a **multi-week, CPU-bound** project on 24 cores, with turn/flop quality gating final strength. Net *training* is trivial on your GPU; **data generation is the cluster-scale wall.**
- **OpenSpiel / PokerRL / Deep-CFR / RLCard** â€” genuinely open, but reference/education-grade. Validated at Kuhn/Leduc scale, ship no HUNL weights, provide no abstraction pipeline. PokerRL/Deep-CFR pin **PyTorch 0.4.1 / Python 3.6** â€” predates CUDA for Blackwell, so the RTX 5070 won't even be used without a port. RLCard's NL env is *abstracted* (not full-resolution) and weak by design.
- **AlphaNLHoldem** (unofficial AlphaHoldem, https://github.com/bupticybee/AlphaNLHoldem) â€” the only pipeline that's home-GPU-shaped (1 GPU + tunable CPU, downloadable weights). But the **author says it never converged after ~1B self-play games, has no Slumbot benchmark, runs a non-standard buggy 50 bb env**, and adds a non-commercial restriction. "Below Slumbot," unquantified.

**Bottom line:** training your own Slumbot-class bot on this hardware is not realistic. The GPU-training step is cheap; the CPU/RAM-bound abstraction+data-generation is what needs a cluster.

---

## (3) Is a leaner postflop engine (real-time TURN solving) the better lever? â€” **Yes.**

This is the recommendation with the best effort-to-payoff ratio and zero strength-ceiling gamble.

**b-inary/postflop-solver** â€” https://github.com/b-inary/postflop-solver (AGPL-3.0, Rust library)
- **Solution quality matches PioSOLVER/GTO+** (near-identical bet%/EV at 0.1% exploitability). Same category as TexasSolver but **~5Ã— faster and 2â€“4Ã— less RAM**: on the 3betpotFAST flop benchmark, ~20 s / 1.27 GB (32-bit) vs TexasSolver's 103.5 s / 2.84 GB â€” and TexasSolver's output was flagged divergent/"presumably incorrect" in that test.
- **31 GB is far more than enough** (CPU-only). A 3-bet flop tree is ~1.25 GB (32-bit) / ~0.66 GB (16-bit); **turn subgames (2 streets) are much smaller â€” real-time turn solving is trivially in range**, and most flop subgames fit comfortably. This directly extends your current river-only real-time solve **back to the turn**, which is exactly where Slumbot's author notes the biggest gains ("Turn resolving seems to be a substantial improvement over river resolving").
- **Caveats:** headless = the Rust *library* API (no console; you'd write a thin CLI/PyO3 wrapper), dev **suspended Oct 2023** (stable but unmaintained), AGPL-3.0 matters only if you ever distribute/host.
- If you specifically want a **TexasSolver-style text console**, the only open option is **opensolver** (https://github.com/JoakimMich/opensolver, UPI protocol) â€” but it's slower, less accurate (incomplete isomorphism), and less mature. Prefer postflop-solver unless the console protocol is a hard requirement.

The honest limitation: postflop engines **don't raise your strategic ceiling** â€” they're subgame solvers, same as TexasSolver. Your preflop/turn range-feeding still has to come from a blueprint or reasonable ranges. But upgrading riverâ†’turn real-time solving at Pio-grade accuracy is a concrete, verifiable improvement you can ship this week on your existing hardware.

---

## Recommendation for our situation

1. **Immediately: replace the TexasSolver engine with b-inary/postflop-solver and extend real-time solving from river to TURN.** Highest payoff, fits 31 GB easily, no training, no strength gamble. This is the reliable lever.
2. **In parallel, benchmark the two pretrained full-game bots via the official harness** â€” Eric Jackson's SlumbotAPI (https://github.com/ericgjackson/SlumbotAPI) â€” against the live Slumbot to get real mbb/g:
   - **DyypHoldem first** (runs on your box today, PyTorch, ships weights) despite the small-sample/no-license caveats.
   - **DecisionHoldem second, but only after measuring its play-time RAM footprint** (Linux/WSL, Baidu download, `mcmodel=large` â€” feasibility on 31 GB is genuinely unverified and the evidence leans against it).
3. **Do not attempt to train a Slumbot-class blueprint** (slumbot2019, DeepHoldem-from-scratch) on this box â€” it needs ~700 GB RAM or cluster-scale data generation. Use slumbot2019 only in the same coarse-blueprint-plus-real-time-solve mode you already use TexasSolver in, if at all.
4. **Ceiling check:** the best open bots sit *below* the closed GTO Wizard AI (+19.4 bb/100 vs Slumbot). "Approach Slumbot" is achievable with pretrained DyypHoldem/DecisionHoldem + turn solving; *beating* it decisively on this hardware, open-source, is not demonstrated by any verified artifact.

**Key URLs:** postflop-solver https://github.com/b-inary/postflop-solver Â· DecisionHoldem https://github.com/AI-Decision/DecisionHoldem Â· DyypHoldem https://github.com/lucky72s/dyypholdem Â· SlumbotAPI https://github.com/ericgjackson/SlumbotAPI Â· slumbot2019 https://github.com/ericgjackson/slumbot2019
