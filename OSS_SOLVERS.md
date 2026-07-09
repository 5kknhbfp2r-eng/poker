# Open-source HUNL solvers/bots — verified research (poker.3)

Multi-agent web research (14 agents) + adversarial verification, 2026-07-08. Hardware: 24-core / 31 GB RAM / RTX 5070; goal = approach Slumbot.

## Synthesis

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


---

## Full findings (every tool the agents surfaced)


### DecisionHoldem (AI-Decision/DecisionHoldem)  (full-game-solver)
- URL: https://github.com/AI-Decision/DecisionHoldem
- open-source: yes
- turnkey: pretrained-runnable
- hardware: TRAINING is out of reach: README specifies an Intel Xeon Gold 6240R + 512GB RAM, ~200M linear-CFR iterations, 3-4 days â€” 31GB RAM is ~16x short. BUT training is unnecessary: a pretrained blueprint is downloadable. No GPU used (pure CFR/C++). Open risk: README does NOT state the RAM needed to LOAD blueprint_strategy.dat + the 5 abstraction .bin files at play time â€” blueprints can be many GB, so whether it fits in 31GB is UNVERIFIED and the single most important thing to check before relying on it.
- headless: yes
- strength: Strongest open-source HUNL result found: reported avg profit >730 mbb/h vs Slumbot over ~20,000 hands (paper: DecisionHoldem, arXiv:2201.11580); safe depth-limited solving on top of a linear-CFR blueprint. This is a genuine Slumbot-beating full-game (preflop->river) bot.
- notes: AGPL-3.0. Full-game HUNL via hand+action abstraction -> blueprint -> real-time safe depth-limited subgame solving (conceptually similar to your TexasSolver river-solving pipeline, but full-tree). Pretrained files (sevencards_strength.bin, {preflop,flop,turn,river}_hand_cluster.bin, blueprint_strategy.dat) hosted on Baidu Netdisk. Ships play_with_slumbot.py (direct Slumbot API harness) and C++ libs (Blueprint.so, AlascasiaHoldem.so) â€” fully scriptable/headless. This is your best 'use instead of hand-building' candidate; feasibility hinges on (1) fitting the blueprint in 31GB and (2) Baidu-download + build friction on Windows/Linux.

### DeepHoldem (happypepper/DeepHoldem)  (full-game-solver)
- URL: https://github.com/happypepper/DeepHoldem
- open-source: partial
- turnkey: must-train
- hardware: TO PLAY: fine on your hardware (GPU >=8 GB VRAM recommended, GTX1080/P100-class; RTX 5070 exceeds this). TO TRAIN FROM SCRATCH is the blocker: only the preflop aux net is included; you must generate turn/flop/river CFV nets. Uses ~1,000,000 solved subgames per street (vs DeepStack's 10M). Data generation is CPU-bound subgame solving â€” feasible on 24 cores but on the order of many days-to-weeks per street; net training itself is ~1-2 days on one GPU. No cluster strictly required at 1M samples, but it is a heavy multi-week project, and turn/flop quality gates final strength.
- headless: Yes â€” deepstack.lua bot + ACPC server integration and a Python Slumbot-play script; manual_player.lua for interactive.
- strength: Reported ~+42 bb/100 vs Slumbot(2017), 2,616 hands, within Slumbot's bet-size abstraction (readme claim; small sample, high variance â€” uncertain). Closest faithful full-HUNL DeepStack reimplementation.
- notes: Lua + Torch (Lua 5.2, NOT LuaJIT), cutorch/luasocket. No explicit license. This is the 'source of truth' HUNL DeepStack, but pre-trained CFV nets are NOT bundled â€” which is exactly why DyypHoldem (which converted community-trained DeepHoldem nets to PyTorch) is the practical entry point. If you want the pretrained models without training, go to DyypHoldem, not here.

### DeepHoldem (happypepper/DeepHoldem) and deeper-stacker (aikupoker/deeper-stacker)  (full-game-solver)
- URL: https://github.com/happypepper/DeepHoldem ; https://github.com/aikupoker/deeper-stacker
- open-source: yes
- turnkey: must-train
- hardware: deeper-stacker README asks for an NVIDIA GPU with >8GB VRAM (GTX 1080 / Tesla P100 recommended) -- your RTX 5070 (12GB) qualifies for inference and for generating the value nets, no cluster needed, but flop/turn/river data generation is time-consuming. Torch/Lua stack targets Ubuntu 16.04 (or Docker); on Windows you'd use WSL/Docker.
- headless: Yes -- manual_player.lua for local play, deepstack_server.lua (port 16177) network server, and slumbot_player.py to play vs Slumbot online.
- strength: ~42 bb/100 vs Slumbot 2017 over only 2616 hands (small sample; and vs the OLD 2017 Slumbot). Preflop ranges match the DeepStack paper.
- notes: Full-game (preflop->river) DeepStack reimplementations. NOT turnkey: they ship ONLY the preflop auxiliary network. The flop/turn/river counterfactual-value networks are deliberately NOT included ('you will need to generate them yourself') -- so out of the box the bot effectively only solves preflop. Reaching real strength requires self-generating training data on GPU and training the CFV nets. Old Lua/Torch dependency stack (unmaintained) is a real friction point. Good reference architecture, but expect a build-and-train project, not a download-and-run bot.

### deeper-stacker (aikupoker) / TexasHoldemBot (godmoves)  (full-game-solver)
- URL: https://github.com/aikupoker/deeper-stacker
- open-source: partial
- turnkey: must-train
- hardware: Recommends NVIDIA GPU >8 GB VRAM (GTX1080/Tesla P100). Same training-cost caveat as DeepHoldem: only preflop aux net shipped; turn/flop/river must be generated (~1M situations/net, 52-54 epochs to convergence).
- headless: Yes â€” deepstack_server.lua headless server + Python Slumbot player + manual player.
- strength: Same DeepHoldem lineage / ~42 bb/100-vs-Slumbot-2017 class claim; forks with tooling tweaks (Docker, server mode).
- notes: Lua/Torch forks of DeepHoldem ('DeepHoldem Evil Brother'). No pretrained CFV nets, no explicit license. Adds Docker/Ubuntu 16.04 setup and a headless server mode. Useful mainly if you want to retrain/modify; otherwise redundant with DyypHoldem for a runnable bot.

### slumbot2017 (Eric G. Jackson) â€” earlier Slumbot codebase  (full-game-solver)
- URL: https://github.com/ericgjackson/slumbot2017
- open-source: yes
- turnkey: must-train
- hardware: Same class of problem as slumbot2019 â€” CPU tabular CFR, large-RAM abstraction-based; not consumer-scale for full strength.
- headless: Yes, command-line C++ (predecessor design).
- strength: The 2017 ACPC-era Slumbot. Superseded by slumbot2019 (which adds nested/endgame resolving and better abstraction tooling).
- notes: Predecessor to slumbot2019 by the same author. Lower priority â€” use slumbot2019 instead; noting it only for completeness of 'what Jackson has released.' Same must-train, no-pretrained-weights caveat.

### slumbot2017 (Eric G. Jackson) — earlier Slumbot codebase  (full-game-solver)
- URL: https://github.com/ericgjackson/slumbot2017
- open-source: yes
- turnkey: must-train
- hardware: Same class of problem as slumbot2019 — CPU tabular CFR, large-RAM abstraction-based; not consumer-scale for full strength.
- headless: Yes, command-line C++ (predecessor design).
- strength: The 2017 ACPC-era Slumbot. Superseded by slumbot2019 (which adds nested/endgame resolving and better abstraction tooling).
- notes: Predecessor to slumbot2019 by the same author. Lower priority — use slumbot2019 instead; noting it only for completeness of 'what Jackson has released.' Same must-train, no-pretrained-weights caveat.

### slumbot2019 (Eric G. Jackson) â€” the actual Slumbot codebase  (full-game-solver)
- URL: https://github.com/ericgjackson/slumbot2019
- open-source: yes
- turnkey: must-train
- hardware: NOT feasible on your 31GB/RTX5070. This is CPU-only tabular CFR â€” the GPU is irrelevant (no CUDA path). Jackson's own notes/to_do and notes/base reveal the real Slumbot base system was trained on AWS r5d.24xlarge-class instances: 96 vCPU + 768 GB RAM. Verbatim from notes/to_do: 'Flop sumprobs for one system: 514.4 GB', 'I guess I had 768 GB of RAM for CFR', 'Need 540GB + 135GB = 700 GB'. A single river best-response state = '2.7b hands. With 5 bytes per hand, that's 13.5 GB'. Full-strength blueprint is ~100-500+ GB of strategy. Your 31 GB RAM is ~20-25x short for a strong full-game blueprint.
- headless: Yes â€” pure headless C++ command-line binaries in bin/ (no GUI). Pipeline is scripted: build_hand_value_tree, build_betting_tree, build_null_buckets, build_rollout_features, build_kmeans_buckets, run_tcfr / run_cfrp, run_rgbr (exploitability). Example from README.md: '../bin/run_tcfr holdem_params nhs2_params mb1b1_params tcfr_params 8 0 1 100000000 1' (8 threads, 100M iterations). Very TexasSolver-console-like to drive.
- strength: This IS Slumbot â€” multi-year Annual Computer Poker Competition (ACPC) HUNL champion, near-Nash. But the repo ships ZERO trained weights; you only get Slumbot strength if you reproduce the full-compute training/resolving pipeline. Author's notes/lessons confirm the strong version relies on real-time turn/river RE-SOLVING on top of the blueprint (like your TexasSolver river use), e.g. 'Turn resolving seems to be a substantial improvement over river resolving' and reports ~3.6s/turn-subgame with 8 threads.
- notes: This is the single most-relevant repo to the facet: it is literally the code that produced Slumbot, MIT-licensed (confirmed via GitHub license API: spdx_id MIT), actively documented. Algorithms: CFR+ (full-tree, best convergence, feasible only with small/no card abstraction) and MCCFR variants (External-Sampling, Targeted CFR) via run_tcfr for the full 52-card 4-street game. Abstraction is REQUIRED and is the crux: notes/abstraction shows k-means card bucketing experiments (1k / 10k / 100k buckets per street, e.g. 'build_kmeans_buckets holdem_params 3 100000 ...', '18.8m unique objects' on river, 'River going to take too long'). Betting abstraction is configurable (stack size, allowed bet sizes/street). The README's runnable examples are deliberately tiny (a 2-street toy solved to 200 CFR+ iterations; a 4-street full-deck game with a 'crude card abstraction'). Bottom line for your hardware: you can BUILD and run the toolchain on your box and train a WEAK abstracted blueprint, but you cannot reach Slumbot/near-Nash strength at 31 GB RAM â€” that needs ~700-768 GB RAM (cloud/cluster). Realistic consumer path with this repo = use it exactly as you already use TexasSolver: train a small/coarse blueprint locally (or skip the blueprint) and lean on real-time river/turn subgame resolving. Getting-started guidance from the author is thin (issue #2: he points to Kevin Waugh's / Rich Gibson's simpler CFR code and to tracing the 'ms1f3' toy game, and does NOT give a full-HUNL recipe).

### slumbot2019 (Eric G. Jackson) — the actual Slumbot codebase  (full-game-solver)
- URL: https://github.com/ericgjackson/slumbot2019
- open-source: yes
- turnkey: must-train
- hardware: NOT feasible on your 31GB/RTX5070. This is CPU-only tabular CFR — the GPU is irrelevant (no CUDA path). Jackson's own notes/to_do and notes/base reveal the real Slumbot base system was trained on AWS r5d.24xlarge-class instances: 96 vCPU + 768 GB RAM. Verbatim from notes/to_do: 'Flop sumprobs for one system: 514.4 GB', 'I guess I had 768 GB of RAM for CFR', 'Need 540GB + 135GB = 700 GB'. A single river best-response state = '2.7b hands. With 5 bytes per hand, that's 13.5 GB'. Full-strength blueprint is ~100-500+ GB of strategy. Your 31 GB RAM is ~20-25x short for a strong full-game blueprint.
- headless: Yes — pure headless C++ command-line binaries in bin/ (no GUI). Pipeline is scripted: build_hand_value_tree, build_betting_tree, build_null_buckets, build_rollout_features, build_kmeans_buckets, run_tcfr / run_cfrp, run_rgbr (exploitability). Example from README.md: '../bin/run_tcfr holdem_params nhs2_params mb1b1_params tcfr_params 8 0 1 100000000 1' (8 threads, 100M iterations). Very TexasSolver-console-like to drive.
- strength: This IS Slumbot — multi-year Annual Computer Poker Competition (ACPC) HUNL champion, near-Nash. But the repo ships ZERO trained weights; you only get Slumbot strength if you reproduce the full-compute training/resolving pipeline. Author's notes/lessons confirm the strong version relies on real-time turn/river RE-SOLVING on top of the blueprint (like your TexasSolver river use), e.g. 'Turn resolving seems to be a substantial improvement over river resolving' and reports ~3.6s/turn-subgame with 8 threads.
- notes: This is the single most-relevant repo to the facet: it is literally the code that produced Slumbot, MIT-licensed (confirmed via GitHub license API: spdx_id MIT), actively documented. Algorithms: CFR+ (full-tree, best convergence, feasible only with small/no card abstraction) and MCCFR variants (External-Sampling, Targeted CFR) via run_tcfr for the full 52-card 4-street game. Abstraction is REQUIRED and is the crux: notes/abstraction shows k-means card bucketing experiments (1k / 10k / 100k buckets per street, e.g. 'build_kmeans_buckets holdem_params 3 100000 ...', '18.8m unique objects' on river, 'River going to take too long'). Betting abstraction is configurable (stack size, allowed bet sizes/street). The README's runnable examples are deliberately tiny (a 2-street toy solved to 200 CFR+ iterations; a 4-street full-deck game with a 'crude card abstraction'). Bottom line for your hardware: you can BUILD and run the toolchain on your box and train a WEAK abstracted blueprint, but you cannot reach Slumbot/near-Nash strength at 31 GB RAM — that needs ~700-768 GB RAM (cloud/cluster). Realistic consumer path with this repo = use it exactly as you already use TexasSolver: train a small/coarse blueprint locally (or skip the blueprint) and lean on real-time river/turn subgame resolving. Getting-started guidance from the author is thin (issue #2: he points to Kevin Waugh's / Rich Gibson's simpler CFR code and to tracing the 'ms1f3' toy game, and does NOT give a full-HUNL recipe).

### Bottom line for postflop-engines facet  (other)
- URL: https://github.com/b-inary/postflop-solver
- open-source: yes
- turnkey: unclear
- hardware: All of these are CPU-only (RTX5070 unused). 31GB RAM is comfortably enough to solve TURN subgames in real time and MOST FLOP subgames (3-bet flop tree ~1.25GB 32-bit / ~0.66GB 16-bit; large Pio-class flop trees typically 4-12GB). None of these approach a 31GB ceiling for standard subgames.
- headless: For a scripted/headless replacement of TexasSolver's solving engine, the b-inary postflop-solver Rust LIBRARY is the strongest option (compile against it, or write a thin PyO3/CLI wrapper). If you specifically want a TexasSolver-style text CONSOLE protocol, opensolver's UPI is the only open option but is less mature/accurate.
- strength: None of these change the strategic ceiling â€” they are all POSTFLOP SUBGAME solvers (same category as TexasSolver), not full-game preflop->river HUNL bots. They improve speed/RAM/accuracy of your existing real-time-solve step (b-inary matches PioSOLVER/GTO+ and clearly beats TexasSolver on both speed and memory), but the preflop/turn range-feeding and full-game strategy still has to come from elsewhere.
- notes: Recommendation: swap TexasSolver's engine for b-inary postflop-solver to get ~5x speed and ~2-4x memory improvement at PioSOLVER-grade accuracy, enabling routine real-time TURN solving (2 streets) and faster river/flop solves on the 24-core/31GB machine. Caveat: engine dev suspended Oct 2023 (stable but unmaintained), AGPL-3.0 (copyleft â€” matters if you ever distribute), and headless use means the Rust library API, not a console. opensolver (UPI console) is the fallback if you need a text-protocol solver you drive from scripts.

### DeepStack-Leduc (lifrordi/DeepStack-Leduc)  (other)
- URL: https://github.com/lifrordi/DeepStack-Leduc
- open-source: yes
- turnkey: must-train
- hardware: Trivial (toy game); Lua/Torch, optional cutorch GPU. ~949 stars.
- headless: Yes â€” bundles the ACPC dealer for Leduc, network/console play.
- strength: N/A for HUNL â€” this is the ONLY code the original DeepStack authors released, and it is Leduc Hold'em (a toy 6-card game), NOT Texas Hold'em.
- notes: Reference/pedagogical only. The authors never open-sourced the actual HUNL DeepStack or its trained networks (confirmed in repo issue #29 â€” the HUNL 'release' people cite is just happypepper's third-party DeepHoldem). Value here is as the canonical algorithm reference (continual re-solving + CFV nets) to understand/port, not to play HUNL.

### Original DeepStack HUNL training cost (context, not a tool)  (other)
- URL: https://ar5iv.labs.arxiv.org/html/1701.01724
- open-source: no
- turnkey: unclear
- hardware: FEASIBILITY REALITY CHECK for training-from-scratch: turn net = 10M solved turn subgames on 6,144 CPU cores, >175 core-years (~7.3 yr wall-clock on your 24 cores); flop net = 1M subgames on a 20-GPU cluster, ~0.5 GPU-year; net training itself only ~350 epochs / ~2 days on ONE GPU. So the GPU-training step is trivial for your RTX 5070 â€” the CLUSTER-scale cost is the DATA GENERATION (subgame solving). DeepHoldem cuts this to ~1M samples/street, which is the only reason from-scratch is even arguably attemptable on a single 24-core box (still multi-week).
- headless: N/A
- strength: Expert/pro level (beat pros in the 2017 Science paper).
- notes: Bottom line for the facet: do NOT train DeepStack-class CFV nets from scratch on 24-core/31GB/RTX5070 to match the paper â€” data generation is cluster-scale (175 core-years for the turn net). The realistic path is DyypHoldem's ALREADY-TRAINED networks (turnkey, runs real-time on your GPU) or, if you must retrain, DeepHoldem/deeper-stacker at 1M samples/street over weeks. Supremus (2021, improved DeepStack that beat humans) and DeepMind's Student of Games (2023, DeepStack descendant) are NOT open-source and ship no downloadable HUNL model.

### PokerBench dataset + LLM poker models (PokerGPT and fine-tuned LLMs)  (other)
- URL: https://huggingface.co/datasets/RZ412/PokerBench ; PokerGPT paper https://arxiv.org/abs/2401.06781
- open-source: yes
- turnkey: unclear
- hardware: LLM inference on your RTX 5070 is fine for small models.
- headless: Yes (standard LLM inference).
- strength: Well BELOW solver/Slumbot level. These are LLMs fine-tuned to output poker actions; they approximate solver decisions imperfectly and are not near-Nash. Not competitive as a HUNL bot vs Slumbot.
- notes: This is the main 'HuggingFace poker' hit (2024-2025), but PokerBench is a fine-tuning/eval DATASET (solver-labeled NLHE decisions), not a bot; associated fine-tuned models (e.g. Llama/Gemma variants, PokerGPT) play legal, sometimes-reasonable poker but are far from Slumbot strength. Useful for data/labels, not as a competitive pretrained HUNL opponent. No downloadable LLM here reaches pro/Slumbot level.

### ReBeL (facebookresearch/rebel)  (other)
- URL: https://github.com/facebookresearch/rebel
- open-source: partial
- turnkey: unclear
- hardware: N/A for poker â€” poker path not provided.
- headless: yes
- strength: The ReBeL paper achieves superhuman HUNL, but that capability is not in the released code.
- notes: IMPORTANT NEGATIVE RESULT so you don't chase it: Meta open-sourced ReBeL's code + checkpoints for Liar's Dice ONLY. The heads-up no-limit hold'em implementation was deliberately WITHHELD ('FAIR has not released the code for their poker implementation'). So despite being the most famous 'search + deep RL' full-game HUNL result, there is no usable open-source HUNL ReBeL to run. Listed here to close the loop.

### SlumbotAPI (Eric Jackson) â€” official eval harness, not a bot  (other)
- URL: https://github.com/ericgjackson/SlumbotAPI
- open-source: yes
- turnkey: pretrained-runnable
- hardware: Trivial â€” it's just an HTTP client (Python) to play hands against the live Slumbot server. Runs anywhere.
- headless: Yes â€” scripted HTTP requests; ideal for automated head-to-head measurement of YOUR bot vs the real Slumbot.
- strength: N/A (it queries the real Slumbot, near-Nash).
- notes: Not a solver/bot, but the canonical way to BENCHMARK any candidate (your TexasSolver stack, DecisionHoldem, or a trained slumbot2019 blueprint) against the genuine Slumbot and get a mbb/g win-rate with variance-reduction. Include this in the pipeline regardless of which solver you pick.

### SlumbotAPI (Eric Jackson) — official eval harness, not a bot  (other)
- URL: https://github.com/ericgjackson/SlumbotAPI
- open-source: yes
- turnkey: pretrained-runnable
- hardware: Trivial — it's just an HTTP client (Python) to play hands against the live Slumbot server. Runs anywhere.
- headless: Yes — scripted HTTP requests; ideal for automated head-to-head measurement of YOUR bot vs the real Slumbot.
- strength: N/A (it queries the real Slumbot, near-Nash).
- notes: Not a solver/bot, but the canonical way to BENCHMARK any candidate (your TexasSolver stack, DecisionHoldem, or a trained slumbot2019 blueprint) against the genuine Slumbot and get a mbb/g win-rate with variance-reduction. Include this in the pipeline regardless of which solver you pick.

### DCFR-SOLVER (exinori)  (postflop-solver)
- URL: https://github.com/exinori/DCFR-SOLVER
- open-source: unclear
- turnkey: unclear
- hardware: Unknown; presumably CPU-only DCFR, likely within 31GB for subgames.
- headless: Unclear â€” surfaced in search as a DCFR-based Hold'em solver; not enough README detail retrieved to confirm interface, maturity, or license.
- strength: Unknown / likely experimental. Flagged low-confidence.
- notes: Minor/experimental postflop DCFR solver seen in the counterfactual-regret-minimization topic. Mentioned for completeness only; would need direct repo inspection before relying on it. Not a serious contender vs postflop-solver.

### Desktop Postflop (b-inary)  (postflop-solver)
- URL: https://github.com/b-inary/desktop-postflop
- open-source: yes
- turnkey: unclear
- hardware: Native app, can use >4GB RAM (unlike the WASM build). Fastest solver in the benchmark; 31GB ample.
- headless: No â€” Tauri desktop GUI (Vue/TS front-end over the postflop-solver Rust engine). Not scriptable/console. Use the underlying postflop-solver library directly if you need headless.
- strength: Same near-Pio/GTO+ solution quality as its engine. Postflop subgame solver only.
- notes: Native port of WASM Postflop via Tauri. Was the outright speed winner in the benchmark (16-bit 19.8s to 0.5% / 679MB). AGPL-3.0. Suspended Oct 2023. Best for interactive GUI use; for your scripted/headless pipeline prefer the postflop-solver library it wraps.

### GTO-Solva (jiyee)  (postflop-solver)
- URL: https://github.com/jiyee/GTO-Solva
- open-source: yes
- turnkey: unclear
- hardware: Same as Desktop Postflop; can use >4GB, fits 31GB.
- headless: No â€” fork of Desktop Postflop (Tauri GUI). Not headless/scriptable.
- strength: Identical engine (postflop-solver) and solution quality; a rebranded/maintained fork.
- notes: Fork of b-inary's desktop-postflop, AGPL-3.0. No engine advantage over the original; listed only for completeness. Nothing to gain over using postflop-solver directly for a headless pipeline.

### WASM Postflop (b-inary)  (postflop-solver)
- URL: https://github.com/b-inary/wasm-postflop
- open-source: yes
- turnkey: unclear
- hardware: Capped at ~4GB by the 32-bit WASM memory model, and ~2x slower than the desktop build. For serious flop trees the desktop/library path is better.
- headless: No â€” runs in a web browser (GUI). Not scriptable.
- strength: Same engine/solution quality; hosted at wasm-postflop.pages.dev for zero-install use.
- notes: Browser WASM version of the same engine. Source of the canonical benchmark table (3betpotFAST, all-in threshold 100%): at 16 threads Desktop 16-bit 12.2s vs TexasSolver 67.1s to 0.5%; TexasSolver 2.84GB vs ~0.7-1.3GB for the others. AGPL-3.0. Suspended Oct 2023.

### opensolver (JoakimMich)  (postflop-solver)
- URL: https://github.com/JoakimMich/opensolver
- open-source: yes
- turnkey: must-train
- hardware: CPU-only, Rust/DCFR. Higher RAM than the b-inary engine because memory optimizations are unfinished (f64->f32 conversion and compression still TODO), but flop subgames still fit easily in 31GB.
- headless: Yes â€” genuinely scriptable via UPI (Universal Poker Interface), a text/console protocol analogous to chess's UCI. This is the closest analog to TexasSolver's console for a scripted pipeline, but the command set is incomplete (README lists 'more UPI commands' as TODO).
- strength: Weaker than the b-inary engine: ~2x slower than commercial solvers on rainbow flops and worse on two-tone/monotone flops because isomorphism (lossless abstraction) is not fully implemented. Solves flop subgames; turn support not explicitly confirmed. Author's first Rust project, early-stage.
- notes: Postflop-only, Discounted CFR, built on a C++ CFR solver as reference. Its distinguishing feature vs the b-inary lineage is the UPI console â€” attractive if you want a text-protocol solver you drive from scripts (like TexasSolver's console) rather than a Rust library you compile against. License not stated in README (verify before use). Less mature/accurate than postflop-solver.

### postflop-solver (b-inary)  (postflop-solver)
- URL: https://github.com/b-inary/postflop-solver
- open-source: yes
- turnkey: unclear
- hardware: 31GB/RTX5070 is far more than enough (CPU-only, no GPU used). Benchmark 3-bet-pot FLOP subgame (3 streets, reduced 'FAST' tree): ~1.25GB at 32-bit, ~660MB at 16-bit compression. Turn subgames (2 streets) are much smaller; even large Pio-class flop trees stay well under 31GB. Real-time turn solving is trivially in range; most flop subgames also fit comfortably.
- headless: Yes, but as a Rust LIBRARY, not a console app. Fully programmatic/headless API (no GUI): configure CardConfig{range, flop, turn, river} + TreeConfig{starting_pot, effective_stack, flop/turn/river_bet_sizes like "60%,e,a", raises "2.5x"}, then game.allocate_memory(false=32bit / true=16bit), solve(&mut game, max_iters, target_exploitability, print), and read game.equity()/expected_values()/strategy(). To script from Python you'd have to write your own PyO3 binding (none exists as of search). No UPI/console text protocol.
- strength: Solution quality matches PioSOLVER/GTO+ (near-identical bet%, equity, EV at 0.1% exploitability target). It is a subgame/postflop solver, not a full-game bot â€” same category as TexasSolver, just faster and leaner.
- notes: The engine behind WASM/Desktop Postflop. Algorithm: Discounted CFR (gamma=3.0, strategy reset at power-of-4 iters). Memory/speed features: turn+river isomorphism collapsing, 16-bit-int-with-32-bit-scale compression (~halves RAM), optional custom-alloc (nightly Rust) and zstd tree compression for save/load, bincode serialization. SOLVES flop/turn/river subgames. Benchmark vs TexasSolver (3betpotFAST, 6 threads, to 0.5% exploitability): Desktop-Postflop 32-bit 20.0s/1.27GB vs TexasSolver 103.5s/2.84GB â€” roughly 5x faster and ~2-4x less RAM, and TexasSolver's output was flagged 'presumably incorrect' (divergent) in that test. License AGPL-3.0. DEVELOPMENT SUSPENDED Oct 2023 (author went commercial); repo still builds/works but no updates. This is the strongest drop-in replacement for TexasSolver's solving engine on this hardware.

### AlphaHoldem (Zhao et al., AAAI 2022) -- end-to-end RL HUNL  (pretrained-bot)
- URL: https://ojs.aaai.org/index.php/AAAI/article/view/20394 (paper)
- open-source: unclear
- turnkey: must-train
- hardware: Paper reports training in days on a single server (a handful of GPUs) -- plausibly within reach of your RTX 5070 if code existed. Inference is trivial (one NN forward pass).
- headless: Would be, if released.
- strength: Per paper, beats Slumbot by ~111.56 mbb/h and DeepStack by ~16.91 mbb/h over 200k hands. End-to-end deep RL (no real-time search), so it's FAST at inference.
- notes: Attractive on paper (strong, search-free, cheap inference) BUT I could NOT find an official open-source release with pretrained weights from the authors. Third-party reimplementations are sparse/unverified and I found no downloadable checkpoint. Flag as: promising architecture, NOT currently a downloadable pretrained bot. Uncertainty is high here -- worth a direct GitHub check if you want to pursue it.

### AlphaNLHoldem (bupticybee/AlphaNLHoldem) â€” unofficial AlphaHoldem  (pretrained-bot)
- URL: https://github.com/bupticybee/AlphaNLHoldem
- open-source: yes
- turnkey: pretrained-runnable
- hardware: Fits your box far better than the CFR bots: end-to-end deep-RL self-play, default config '1 GPU + 89 CPU' (configurable down), single-GPU inference. The RTX 5070 covers inference and small-scale training; 89 threads is above your 24 cores but tunable. This is the only candidate whose whole pipeline is home-GPU-shaped.
- headless: partial
- strength: HONEST CAVEATS from the author: NOT an official impl; even after ~1B self-play games / 1000+ checkpoints 'the model seems still not converge'; NO Slumbot/DeepStack benchmark is claimed (unlike the paper). Pros who tried it said moves look 'logical' with no obvious blunders â€” i.e., decent, unquantified, almost certainly below Slumbot. Also non-standard: 50bb (not 100bb ACPC) and slightly different bet sizes.
- notes: AGPL-3.0. Downloadable pretrained weights (Google Drive + Baidu), ~1 week training, ~1B self-play games, ~1000 checkpoints. Ships a web UI (gui/play_against_ai_in_ui.py -> localhost:8000) plus Jupyter eval notebooks; headless scripting is possible but the polished path is the UI. Built on RLCard's NL env, which the author flags as buggy. Good for a reproduction/base to iterate on, not a turnkey Slumbot-beater. (The OFFICIAL AlphaHoldem paper claims Slumbot/DeepStack beaten with a single PC + 3 days training and 2.9ms/decision on one GPU â€” strong evidence single-GPU is viable â€” but the official code/weights were not released as a usable open repo; only match-history data was posted.)

### AlphaNLHoldem (bupticybee/AlphaNLHoldem) — unofficial AlphaHoldem  (pretrained-bot)
- URL: https://github.com/bupticybee/AlphaNLHoldem
- open-source: yes
- turnkey: pretrained-runnable
- hardware: Fits your box far better than the CFR bots: end-to-end deep-RL self-play, default config '1 GPU + 89 CPU' (configurable down), single-GPU inference. The RTX 5070 covers inference and small-scale training; 89 threads is above your 24 cores but tunable. This is the only candidate whose whole pipeline is home-GPU-shaped.
- headless: partial
- strength: HONEST CAVEATS from the author: NOT an official impl; even after ~1B self-play games / 1000+ checkpoints 'the model seems still not converge'; NO Slumbot/DeepStack benchmark is claimed (unlike the paper). Pros who tried it said moves look 'logical' with no obvious blunders — i.e., decent, unquantified, almost certainly below Slumbot. Also non-standard: 50bb (not 100bb ACPC) and slightly different bet sizes.
- notes: AGPL-3.0. Downloadable pretrained weights (Google Drive + Baidu), ~1 week training, ~1B self-play games, ~1000 checkpoints. Ships a web UI (gui/play_against_ai_in_ui.py -> localhost:8000) plus Jupyter eval notebooks; headless scripting is possible but the polished path is the UI. Built on RLCard's NL env, which the author flags as buggy. Good for a reproduction/base to iterate on, not a turnkey Slumbot-beater. (The OFFICIAL AlphaHoldem paper claims Slumbot/DeepStack beaten with a single PC + 3 days training and 2.9ms/decision on one GPU — strong evidence single-GPU is viable — but the official code/weights were not released as a usable open repo; only match-history data was posted.)

### DecisionHoldem (AI-Decision) â€” reproduces/beats Slumbot, WITH pretrained blueprint  (pretrained-bot)
- URL: https://github.com/AI-Decision/DecisionHoldem
- open-source: yes
- turnkey: pretrained-runnable
- hardware: Most consumer-friendly option here for a Slumbot-level bot. TRAINING the blueprint took a Xeon Gold 6240R + 512 GB RAM for 3-4 days / ~200M MCCFR iterations (still beyond your 31 GB). BUT you don't have to train: they publish the trained 'blueprint_strategy.dat' for download, and running it + real-time depth-limited search is far lighter than training. CFR/CPU-based; GPU not central. Feasibility on your box hinges on the runtime search+blueprint memory footprint (blueprint file must be loaded); verify the .dat size and RAM needs before committing â€” flag as the main uncertainty.
- headless: Yes â€” Python entry points, explicitly including a Slumbot bench harness: 'python DecisionHoldem/pypokergui/play_with_slumbot.py' and 'play_with_ia_v4.py'. Scriptable/automatable.
- strength: Paper (arXiv:2201.11580) and repo claim ~+730 mbb/h vs Slumbot over ~20,000 hands â€” i.e. it BEATS Slumbot, using blueprint + real-time depth-limited resolving. This is the strongest open, near-turnkey Slumbot-level result you can actually download.
- notes: Directly answers 'is there code that reproduces Slumbot-level HUNL': yes. Full-game HUNL (preflop->river), CFR blueprint + real-time search architecture (same shape as your TexasSolver setup, but full-game). Caveats to flag: (1) license is AGPL-3.0 (copyleft/network clause) â€” matters if you'd ever host it as a service; (2) the pretrained blueprint_strategy.dat is distributed via Baidu Netdisk (access friction / trust concerns for a binary strategy blob â€” verify integrity); (3) claimed win-rate vs Slumbot is self-reported in the paper, not independently reproduced â€” treat +730 mbb/h as optimistic until you re-run it via their play_with_slumbot.py yourself; (4) it still relies on real-time solving, so it is not a magic 'no-compute' bot. Recommendation: this is the highest-value thing to try FIRST because a downloadable pretrained full-game HUNL bot is exactly what you asked for and slumbot2019 does not provide one.

### DecisionHoldem (AI-Decision) — reproduces/beats Slumbot, WITH pretrained blueprint  (pretrained-bot)
- URL: https://github.com/AI-Decision/DecisionHoldem
- open-source: yes
- turnkey: pretrained-runnable
- hardware: Most consumer-friendly option here for a Slumbot-level bot. TRAINING the blueprint took a Xeon Gold 6240R + 512 GB RAM for 3-4 days / ~200M MCCFR iterations (still beyond your 31 GB). BUT you don't have to train: they publish the trained 'blueprint_strategy.dat' for download, and running it + real-time depth-limited search is far lighter than training. CFR/CPU-based; GPU not central. Feasibility on your box hinges on the runtime search+blueprint memory footprint (blueprint file must be loaded); verify the .dat size and RAM needs before committing — flag as the main uncertainty.
- headless: Yes — Python entry points, explicitly including a Slumbot bench harness: 'python DecisionHoldem/pypokergui/play_with_slumbot.py' and 'play_with_ia_v4.py'. Scriptable/automatable.
- strength: Paper (arXiv:2201.11580) and repo claim ~+730 mbb/h vs Slumbot over ~20,000 hands — i.e. it BEATS Slumbot, using blueprint + real-time depth-limited resolving. This is the strongest open, near-turnkey Slumbot-level result you can actually download.
- notes: Directly answers 'is there code that reproduces Slumbot-level HUNL': yes. Full-game HUNL (preflop->river), CFR blueprint + real-time search architecture (same shape as your TexasSolver setup, but full-game). Caveats to flag: (1) license is AGPL-3.0 (copyleft/network clause) — matters if you'd ever host it as a service; (2) the pretrained blueprint_strategy.dat is distributed via Baidu Netdisk (access friction / trust concerns for a binary strategy blob — verify integrity); (3) claimed win-rate vs Slumbot is self-reported in the paper, not independently reproduced — treat +730 mbb/h as optimistic until you re-run it via their play_with_slumbot.py yourself; (4) it still relies on real-time solving, so it is not a magic 'no-compute' bot. Recommendation: this is the highest-value thing to try FIRST because a downloadable pretrained full-game HUNL bot is exactly what you asked for and slumbot2019 does not provide one.

### DyypHoldem (lucky72s/dyypholdem)  (pretrained-bot)
- URL: https://github.com/lucky72s/dyypholdem
- open-source: partial
- turnkey: pretrained-runnable
- hardware: RUNS easily on your box: single GPU optional (CUDA 11.3+), CPU-only supported via use_gpu=False; 31 GB RAM and an RTX 5070 are far more than enough for inference/real-time re-solving. NO cluster needed to PLAY. (Optional retraining from scratch is the expensive part â€” see DeepHoldem entry.)
- headless: Yes â€” ships a scripted Slumbot API player: `python player/dyypholdem_slumbot_player.py <hands>`, plus ACPC terminal/automated play. Directly comparable to how you script TexasSolver's console.
- strength: DeepStack/DeepHoldem lineage. Ancestor DeepHoldem reported ~+42 bb/100 vs Slumbot(2017) over only 2,616 hands inside Slumbot's action abstraction â€” a WIN but tiny, high-variance sample; treat as 'near-pro, unverified'. No independent strength benchmark in the dyypholdem repo itself.
- notes: THIS is the headline answer for the DeepStack facet: the only full-game (preflop->river) HUNL DeepStack that ships DOWNLOADABLE pre-trained counterfactual-value networks. Python/PyTorch (>=3.8 / >=1.10), models in data/models/ via Git LFS, 'converted from ones previously provided for DeepHoldem' (turn/flop/river + preflop aux). Model file sizes not documented in README. LICENSE: no explicit license file found â€” flag as legal risk before any redistribution. Continual re-solving = it re-solves the current subgame each decision using the CFV nets as leaf estimators, so it is a full-game bot, not postflop-only like TexasSolver. Recommended first thing to try instead of hand-building.

### Pluribus and Libratus (CMU / Facebook AI)  (pretrained-bot)
- URL: https://github.com/keithlee96/pluribus-poker-AI ; https://github.com/fedden/poker_ai (community reimplementations)
- open-source: no
- turnkey: unclear
- hardware: N/A -- not obtainable. (Originals were trained on supercomputers/large clusters.)
- headless: N/A
- strength: Superhuman (Libratus beat pros HU 2017; Pluribus beat pros 6-max 2019) -- but irrelevant here because neither the code nor the trained strategy was ever released.
- notes: IMPORTANT NEGATIVE RESULT: CMU/Noam Brown NEVER open-sourced Libratus or Pluribus -- no code, no weights, no API. The many GitHub repos named 'pluribus-poker-AI' (keithlee96, fedden/poker_ai, and their forks) are INCOMPLETE community reimplementations that ship no pretrained model and no competitive bot; treat them as educational only. Do not expect a runnable Pluribus/Libratus.

### Ruse / GTO Wizard AI  (pretrained-bot)
- URL: https://blog.gtowizard.com/crushing-a-top-hunl-poker-bot/
- open-source: no
- turnkey: pretrained-runnable
- hardware: N/A -- hosted commercial product.
- headless: No public bot API.
- strength: The current state of the art vs Slumbot: beat Slumbot by 19.4 +/- 4.1 bb/100 (2023) -- highest win rate ever recorded against it.
- notes: Context only: this is the bot that most decisively beats Slumbot, but it is a CLOSED-SOURCE commercial product (GTO Wizard acquired Ruse AI in 2023). Not downloadable, no open weights, no self-hostable model. Mentioned so you know the open-source options (DecisionHoldem etc.) are below this commercial ceiling.

### Slumbot public HTTP API (slumbot.com)  (pretrained-bot)
- URL: https://slumbot.com/ (API base https://slumbot.com/slumbot/api/ ; sample client https://slumbot.com/sample_api.py )
- open-source: partial
- turnkey: pretrained-runnable
- hardware: None locally -- it runs on Eric Jackson's server; you only send/receive JSON.
- headless: Yes -- fully scriptable JSON API. Endpoints: /slumbot/api/new_hand, /slumbot/api/act (field 'incr' with codes k/c/f/b[size]), optional /slumbot/api/login. No auth required (pass token=None). Reference client is sample_api.py.
- strength: Near-Nash HUNL; multi-year ACPC champion. Beaten by GTO Wizard AI (ex-Ruse) at 19.4 bb/100 in 2023 (highest win rate ever recorded vs Slumbot), so it is strong-but-exploitable, not the ceiling.
- notes: This is the BENCHMARK itself, and it is the one truly zero-setup 'pretrained bot you can use today' -- but only as a REMOTE opponent, not a local/downloadable model. You cannot download Slumbot's actual trained strategy; the blueprint is server-side. Only the TRAINING code (CFR+/MCCFR in C++) is open at github.com/ericgjackson/slumbot2019 and slumbot2017, and it ships NO pretrained strategy -- you'd have to train from scratch. So: great as a headless sparring/eval opponent; not a model you can host yourself.

### Deep-CFR / Single-Deep-CFR (EricSteinberger/Deep-CFR)  (training-framework)
- URL: https://github.com/EricSteinberger/Deep-CFR
- open-source: yes
- turnkey: must-train
- hardware: README: 'seamlessly runs on your local machine and on hundreds of cores on AWS'; paper experiments used an m5.12xlarge (48 vCPU) with hyper-threading disabled, Ray cluster, PyCrayon/Docker for logging. Demonstrated results are only Leduc/BigLeduc exploitability â€” NOT full HUNL. To push toward strong HUNL you'd need cluster CPU; single 31GB/RTX5070 box is under-provisioned.
- headless: yes
- strength: Reproduces the SD-CFR (Steinberger 2019) and Deep CFR algorithms; validated via exploitability on Leduc/BigLeduc, not a HUNL competition bot.
- notes: MIT, built on PokerRL (same stale-dependency caveat). Ships a `trained_agents` folder but you run training scripts to produce agents; no strong HUNL checkpoint. This is the reference 'scalable Deep CFR' but the scaling it advertises is horizontal CPU (AWS), not a home GPU box. Headless: yes.

### DeepStack (original) -- only DeepStack-Leduc released  (training-framework)
- URL: https://github.com/lifrordi/DeepStack-Leduc
- open-source: partial
- turnkey: must-train
- notes: The original DeepStack authors released ONLY DeepStack-Leduc (toy Leduc Hold'em, tiny game) -- no full HUNL code and no trained networks. So there is no official downloadable full-game DeepStack HUNL model; the full-game path is the DeepHoldem/deeper-stacker reimplementations (see above), which still require you to train the postflop value nets.

### OpenSpiel (google-deepmind/open_spiel)  (training-framework)
- URL: https://github.com/google-deepmind/open_spiel
- open-source: yes
- turnkey: must-train
- hardware: Single machine is fine for the toy/reference scale it actually targets (Kuhn/Leduc); reaching Slumbot-level full HUNL is NOT realistic with these reference implementations without your own large card/action abstraction plus far more compute than the repo is built for.
- headless: yes
- strength: Research/education reference quality, not competition-tuned. No HUNL results shipped.
- notes: Apache-2.0. Full-game HUNL IS expressible: the `universal_poker` game is an ACPC wrapper that supports no-limit betting via ACPC gamedefs. BUT the repo's own README flags universal_poker as 'not extensively reviewed or tested by the OpenSpiel team.' Poker algorithms are 'thoroughly-tested' as algorithms but at tabular/small scale: CFR, CFR+, CFR-BR, external/outcome-sampling MCCFR (tabular), Deep CFR + NFSP + PSRO (MARL, Python/TF-Torch). These are canonical reference impls â€” Deep CFR here has heavy reservoir buffers and is validated on Leduc-scale, not a drop-in path to a Slumbot-beating bot. Headless: it's a library (C++ core + Python), fully scriptable. No pretrained HUNL model. Actively maintained. Best use for you: a correct, well-tested substrate to build/experiment on, not a turnkey strong bot.

### PokerRL (EricSteinberger/PokerRL)  (training-framework)
- URL: https://github.com/EricSteinberger/PokerRL
- open-source: yes
- turnkey: must-train
- hardware: Ray-based: 'same code runs locally, on many cores, or on a cluster of CPU/GPU workers.' Small games (Leduc) train on one machine; a competition-grade full-HUNL agent is cluster-scale (the companion Deep-CFR repo explicitly targets 'hundreds of cores on AWS'). 31GB/RTX5070 is enough to run/experiment, not to reach Slumbot level.
- headless: yes
- strength: Framework only â€” strength depends entirely on what you train; no strong HUNL agent is provided.
- notes: MIT. Purpose-built poker-RL framework: provides HUNL/Leduc envs, EvalAgent, AgentTournament, InteractiveGame (human play), and Ray wrapper for local->cluster. Algorithms it supports as building blocks: Deep CFR, Single Deep CFR, NFSP, CFR+, and Regret Policy Gradients. No pretrained models. Caveat: essentially unmaintained (~2019-era, pins PyTorch 0.4.1) â€” expect dependency friction on a modern RTX 5070/CUDA stack. Some components are 2-player-only by design (fine for HUNL). Headless/scripted: yes, run-scripts define everything.

### PyStack (doas3140/PyStack)  (training-framework)
- URL: https://github.com/doas3140/PyStack
- open-source: partial
- turnkey: must-train
- hardware: Python + NumPy + TensorFlow 1.13 (dated stack); Windows/Linux. Same must-generate-data cost model as DeepHoldem.
- headless: Reimplementation/library-style; less turnkey play tooling than DeepHoldem/DyypHoldem.
- strength: Unverified; a from-scratch Python reimplementation of the DeepStack algorithm.
- notes: Alternative Python DeepStack reimplementation. No bundled pretrained HUNL nets; TF1.13 is legacy and will fight modern CUDA/RTX 5070. Lower priority than DyypHoldem (PyTorch, ships models).

### RLCard (datamllab/rlcard)  (training-framework)
- URL: https://github.com/datamllab/rlcard
- open-source: yes
- turnkey: must-train
- hardware: Modest â€” trains DQN/NFSP/DMC on a single machine + one GPU comfortably. But this is the wrong tool for Slumbot-level: even fully trained, its no-limit agents are weak/benchmark-grade.
- headless: yes
- strength: Explicitly a research/education platform, not competition strength. Its `no-limit-holdem` env uses an ABSTRACTED (small discrete) action space, so it isn't full-resolution HUNL. Pretrained model zoo has Leduc (CFR) only â€” NO pretrained no-limit-holdem model.
- notes: MIT, 3.5k+ stars, well-maintained, easy API (`env.set_agents`, `env.run`) â€” great for prototyping and as an environment, poor as a path to a strong bot. Algorithms: DQN, NFSP, CFR (Leduc), Deep Monte-Carlo (DMC). Notably, the bupticybee AlphaHoldem repro used RLCard's NL env and complained it has bugs (wrong pot sizes, wrong post-flop action order) â€” so validate the env if you build on it. Headless: yes.


---

## Adversarial verification verdicts


- **OpenSpiel (google-deepmind/open_spiel)** — holds=False: OpenSpiel (google-deepmind/open_spiel) is open-source AND realistically usable on 31GB/RTX5070 to reach ~pro/Slumbot-level HUNL WITHOUT a cluster.
  - Verified against primary sources. The open-source half is TRUE: Apache-2.0, active, fully scriptable C++/Python library, headless (github.com/google-deepmind/open_spiel; openspiel.readthedocs.io). Full HUNL is expressible via the ACPC-wrapped poker game (docs/games.md: "Poker (Hold 'em) ... Implemented via ACPC"). BUT the second conjunct is FALSE, so the conjunction fails. OpenSpiel's poker algorithms (CFR, CFR+, CFR-BR, external/outcome-sampling MCCFR â€” tabular; Deep CFR, NFSP, PSRO â€” neural) are reference implementations tested/validated at Kuhn/Leduc scale (docs/algorithms.md); they are correct as algorithms, not competition-tuned. Crucially: NO pre-trained HUNL model is shipped, and NO card/action abstraction pipeline is provided â€” you would have to build that yourself. Reaching Slumbot level is a compute/engineering problem OpenSpiel does not solve for you: Slumbot itself required ~250,000 core-hours and ~2 TB RAM via a distributed disk-based CFR with a hand-crafted abstraction (Slumbot NL paper / GTO Wizard). 31 GB RAM + one RTX 5070 is far below that scale, and OpenSpiel offers no engineered bridge. So it is open-source but NOT realistically usable to reach ~pro/Slumbot level on this hardware without a cluster (plus a large custom abstraction and much more compute). Note: the claim's own notes/hardware/strength fields already state this honestly ("NOT realistic ... without your own large abstraction plus far more compute"), so the JSON description is accurate even though the yes/no usability question resolves false. One un-reconfirmed detail: I could not re-surface the exact "not extensively reviewed or tested by the OpenSpiel team" quote for universal_poker via the fetch summarizer, but it does not affect the verdict.

- **PokerRL (EricSteinberger/PokerRL)** — holds=False: PokerRL (EricSteinberger/PokerRL) is open-source AND realistically usable on 31GB/RTX5070 to reach ~pro/Slumbot level WITHOUT a cluster.
  - Verified against both repo READMEs (WebFetch). The OPEN-SOURCE half holds: PokerRL is MIT-licensed with a real working repo, as is its companion Deep-CFR. But the second half â€” realistically reaching pro/Slumbot level on a single 31GB/RTX5070 machine without a cluster â€” is NOT supported and is effectively contradicted. Evidence: (1) It is a framework only, no pretrained/strong HUNL agent is provided ("no mention of pretrained models"); you must train your own, and strength depends entirely on that training. (2) The companion Deep-CFR repo explicitly targets scale: "on your local machine and on hundreds of cores on AWS," used an m5.12xlarge (48 vCPU) instance for its experiments, and only demonstrated Leduc/BigLeduc â€” NOT full HUNL; distributed runs are Linux-only via ray. No source shows a single consumer machine reaching Slumbot strength on full HUNL with Deep CFR / Single Deep CFR. (3) The tool card itself concedes "31GB/RTX5070 is enough to run/experiment, not to reach Slumbot level," and lists strength as "framework only." (4) Additional practical blocker: deps are pinned to PyTorch 0.4.1 / Python 3.6 (2018-era, includes a PyTorch-0.4.1-bug workaround), which predates any CUDA support for a Blackwell RTX 5070 â€” so the pinned stack won't even use that GPU without a major port; only small-game CPU experimentation is feasible as-is. Conclusion: open-source yes, but not a turnkey or realistically single-machine path to Slumbot/pro level â€” holds=false.

- **Deep-CFR / Single-Deep-CFR (EricSteinberger/Deep-CFR)** — holds=False: Deep-CFR / Single-Deep-CFR (EricSteinberger/Deep-CFR) is open-source AND realistically usable on a single 31GB / RTX5070 box to reach ~pro/Slumbot-level HUNL WITHOUT a cluster.
  - Open-source conjunct is TRUE (repo README: "This project is licensed under the MIT License"; working public repo). But the "realistically usable on 31GB/RTX5070 to reach pro/Slumbot level without a cluster" conjunct clearly FAILS, so the composite claim does not hold.

Evidence read directly from the repo/docs:

1) Built for horizontal CPU clusters, not a home GPU box. README: experiments "ran ... on an m5.12xlarge instance where we disabled hyper-threading" (48 vCPU AWS instance), supports running "on hundreds of cores on AWS," a "DISTRIBUTED mode (i.e. one machine, many cores)," and "cluster deployment via Ray" with .yaml worker configs. The underlying PokerRL is explicit: "PokerRL provides a wrapper for ray to allow the same code to run locally, on many cores, or even on a cluster of CPU and potentially GPU workers," with setup examples referencing "a local cluster of 64 workers." The Deep-CFR workload is CPU-bound external-sampling tree traversal; the RTX5070 only trains small value/policy nets and is not the bottleneck.

2) No demonstrated full HUNL result and no strong HUNL checkpoint. The only paper-experiment scripts are Leduc/BigLeduc (paper_experiment_leduc_exploitability.py, paper_experiment_bigleduc_exploitability.py, paper_experiment_sdcfr_vs_deepcfr_h2h.py) â€” validated via exploitability on Leduc/BigLeduc, not a HUNL competition bot. The shipped trained_agents folder contains only toy example nets (Example_FHP_AVRG_NET.pkl, Example_FHP_SINGLE.pkl â€” Flop Hold'em Poker, a reduced game), i.e. no pre-trained full-game HUNL/Slumbot-level model. Nothing in the README mentions HUNL full-game training or Slumbot.

3) Stale deps make the RTX5070 (Blackwell) essentially unusable out-of-the-box: requires python=3.6 and pytorch=0.4.1 (a 2018 build), plus Docker/PyCrayon logging and OMP_NUM_THREADS=1 workaround for a PyTorch 0.4.1 bug. PyTorch 0.4.1 predates CUDA support for Blackwell GPUs (RTX 50-series needs CUDA 12.8+), so GPU acceleration on a 5070 would require a substantial port before any training even runs.

Net: it is genuinely open-source (MIT) and headless/scriptable, and it is a faithful reference implementation of SD-CFR/Deep-CFR â€” but the sources do NOT support that a single 31GB/RTX5070 machine can use it to reach ~pro/Slumbot HUNL without a cluster. The tool entry's own caveats ("single 31GB/RTX5070 box is under-provisioned," "NOT a HUNL competition bot") are accurate; the composite usability claim is false.

- **RLCard (datamllab/rlcard)** — holds=False: RLCard (datamllab/rlcard) is open-source AND realistically usable on 31GB/RTX5070 to reach ~pro/Slumbot-level HUNL without a cluster.
  - Verified against the GitHub repo (https://github.com/datamllab/rlcard) and rlcard.org docs. Open-source part is TRUE: MIT license, ~3.5k stars, working repo (release 1.0.7, Mar 2022), headless Python API (env.set_agents/env.run), algorithms DMC/DQN/NFSP/CFR. BUT the Slumbot-level part is FALSE. (1) The no-limit-holdem env uses an ABSTRACTED discrete action space â€” docs literally say "The action space of NoLimit Holdem has been abstracted" â€” so it is not full-resolution HUNL. (2) It is explicitly positioned as a research/education toolkit, with no mention anywhere of Slumbot, near-Nash, or pro-level play. (3) Its model zoo contains only leduc-holdem-cfr and rule-based models (limit-holdem-rule-v1, leduc-holdem-rule-v1/v2, doudizhu-rule-v1) â€” there is NO pretrained no-limit-holdem model. Its DQN/NFSP/DMC agents are benchmark/education-grade, not competition strength. Hardware (31GB/RTX5070) is adequate to train its agents, but that is moot: even fully trained, RLCard cannot approach Slumbot. It is the wrong tool for this goal, useful only as an environment/prototyping framework â€” which matches the entry's own caveats. Not independently verified: the secondary note about bupticybee's AlphaHoldem repro finding pot-size/post-flop action-order bugs in RLCard's NL env (plausible, not load-bearing).

- **DecisionHoldem (AI-Decision/DecisionHoldem)** — holds=False: DecisionHoldem (AI-Decision/DecisionHoldem) is open-source AND realistically usable on 31GB RAM / RTX 5070 to reach ~pro/Slumbot level without a cluster, via a downloadable pretrained blueprint.
  - VERIFIED-TRUE parts: (1) Open-source â€” AGPL-3.0, live public repo (github.com/AI-Decision/DecisionHoldem). (2) Full-game HUNL preflop->river (blueprint + safe depth-limited real-time solving). (3) Headless/scriptable â€” ships play_with_slumbot.py (direct Slumbot API harness) plus C++/.so libs. (4) Pretrained blueprint IS downloadable (blueprint_strategy.dat + 5 .bin files), so 512GB/3-4-day CPU training is avoidable. (5) The Slumbot result is real-but-self-reported: paper (arXiv:2201.11580v2) claims '>730 mbb/h' over '~20,000 games', ranked #1 as zqbAgent (Nov 2021), NO confidence interval, not independently reproduced.

WHY IT FAILS THE SPECIFIC QUESTION (default-false, sources do NOT clearly support it): (a) The single load-bearing fact â€” RAM to LOAD the blueprint + abstraction files at PLAY time â€” is UNDOCUMENTED in README, paper, and all issues. Adverse signals point to it being LARGE and possibly >31GB: the build REQUIRES `-mcmodel=large` (confirms static data >2GB); the blueprint was computed on a 512GB-RAM workstation, and the avg-strategy tables it saves are a large fraction of that; the abstraction is sizeable (169/50,000/5,000/1,000 buckets pre/flop/turn/river x a 7-action tree). Whether it fits in 31GB is genuinely UNKNOWN and the evidence leans against it. (b) The RTX 5070 is IRRELEVANT â€” the system is pure CPU/CFR/C++, uses NO GPU, so the GPU buys nothing toward this bot. (c) Real setup friction: Linux-only build commands (no Windows support stated), pretrained files are Baidu-Netdisk-ONLY with an unresolved, maintainer-unanswered request for a mirror (issue #13, Feb 2025), and multiple OPEN issues suggest the harness is not turnkey (missing Depth_limit_Search.h #10, 'no file' #9, .so load error #3, action-length assertions #6/#11). CONCLUSION: it is genuinely open-source and a real full-game Slumbot-beater on paper, but 'realistically usable on 31GB/RTX5070 without a cluster' is UNVERIFIED and the balance of primary-source evidence (mcmodel=large + 512GB training box + undocumented play-time footprint + broken-build issues + Baidu-only download) does not clearly support it. Feasibility hinges entirely on the un-stated blueprint RAM footprint, which must be measured before relying on it.

- **AlphaNLHoldem (bupticybee/AlphaNLHoldem) â€” unofficial AlphaHoldem** — holds=False: AlphaNLHoldem (bupticybee/AlphaNLHoldem) is an open-source, pretrained-runnable HUNL bot realistically usable on 31GB/RTX5070 to reach ~pro/Slumbot level WITHOUT a cluster.
  - Verified against the GitHub README (https://github.com/bupticybee/AlphaNLHoldem). The home-hardware and availability parts hold, but the load-bearing clause â€” "reach ~pro/Slumbot level" â€” is NOT supported, so the compound claim fails.

WHAT HOLDS: (a) Source is publicly available and pretrained weights ARE downloadable â€” README links Google Drive (file/d/1G_GwTaVe4syCwW43DauwSQi6FqjRS3nj) and Baidu, "Weights of all checkpoints ... ~1 billion of selfplay games." (b) It runs on a single home box: default config is "1 GPU and 89 cpu," GPU mandatory, num_workers tunable down to your 24 cores; single-GPU inference fits the RTX 5070. No cluster required. (c) Both a web UI (cd gui; python3 play_against_ai_in_ui.py -> localhost:8000) and a headless training entrypoint (train_league.py) exist.

WHY IT FAILS the "~pro/Slumbot level" bar: (1) The author explicitly states the model is NOT converged: "Even after ~1 billion self-play, over 1000 checkpoints, the model seems still not converge." (2) There is NO Slumbot/DeepStack (or any quantified) benchmark in the repo â€” only an anecdote that "Pro holdem players ... report that the ai's moves are all logical," which is unquantified and not a strength measurement. (3) The env is non-standard and buggy by the author's own admission: it is a "50bb 1v1 env, not the standard 100bb ACPC one," bet sizes differ from ACPC, and "Rlcard environment sucks, 50bb pot, wrong pot sizes, wrong action order after flop" â€” so even the trained agent is on a flawed/off-spec game, undermining any claim of matching Slumbot (100bb ACPC). (4) It is explicitly an UNOFFICIAL reproduction, not the official AlphaHoldem that claimed to beat Slumbot; the claim's own text concedes it is "almost certainly below Slumbot."

LICENSE CAVEAT: README says AGPL-3.0 but adds a non-standard restriction â€” "It's illegal to use this code in any way to commercial purpose." That extra field-of-use restriction is inconsistent with the OSI open-source definition, so "genuinely open-source" is itself shaky (source-available, yes; cleanly open-source, arguably no).

Net: it runs on your hardware without a cluster, but the sources provide zero evidence it reaches pro/Slumbot strength and the author affirmatively says it hasn't converged and has no benchmark. Default holds=false stands.

- **slumbot2019 (Eric G. Jackson) â€” the actual Slumbot codebase** — holds=False: slumbot2019 (Eric G. Jackson) is genuinely open-source AND realistically usable on 31GB RAM / RTX 5070 to reach ~pro/Slumbot level WITHOUT a cluster.
  - Verified against primary sources (WebFetched the repo README, LICENSE, and notes/to_do). The open-source half is TRUE: LICENSE is MIT, Copyright (c) 2019 Eric Jackson; it is headless C++ with scripted binaries (build_hand_value_tree, build_betting_tree, run_cfrp, run_tcfr/run_ecfr, head_to_head, solve_all_subgames) and covers full 4-street 52-card HUNL. But the 'realistically usable on 31GB/RTX5070 to reach Slumbot level without a cluster' half is FALSE, and the sources clearly support that it fails: (1) it is CPU-only tabular CFR (C++ 96.6%, no GPU/CUDA path), so the RTX 5070 is irrelevant; (2) it ships ZERO pre-trained weights ('None included; users must solve games from scratch'), so Slumbot strength requires reproducing the full training pipeline; (3) notes/to_do states verbatim 'I guess I had 768 GB of RAM for CFR.', 'Flop sumprobs for one system: 514.4 GB', 'Need 540GB + 135GB = 700 GB?', and 'One river state is 2.7b hands. With 5 bytes per hand, that's 13.5 GB.' â€” i.e. a strong full-game blueprint needs ~700-768 GB RAM, ~20-25x the user's 31 GB. On 31GB you can only train a weak, coarsely-abstracted blueprint. The claim entry itself honestly concedes hardware is 'NOT feasible on your 31GB/RTX5070,' so the compound assertion of usability-to-Slumbot-level on this hardware without a cluster does not hold. (Minor caveat: README also notes multiplayer support via MCCFR, but the HUNL/full-game and RAM facts are all confirmed.)

- **slumbot2017 (Eric G. Jackson) â€” earlier Slumbot codebase** — holds=False: slumbot2017 (Eric G. Jackson) is open-source AND realistically usable on 31GB RAM / RTX 5070 to reach ~pro/Slumbot level without a cluster.
  - Open-source is confirmed (MIT-licensed public C++ repo, github.com/ericgjackson/slumbot2017; GitHub API shows spdx_id=MIT, C++, last push 2019). But the second half fails, so the conjunction does not hold. (1) It is CPU tabular abstraction CFR (CFR+/MCCFR) with ZERO CUDA/GPU source files in the entire git tree â€” the RTX 5070 provides no benefit and would sit idle. (2) No pre-trained weights ship; you must train the blueprint from scratch (must-train). (3) The 2017 repo is a bare artifact: README is 13 bytes (title only), no build/usage/hardware docs; the author's own documented successor is slumbot2019, whose README lists 'Disk-Based CFR+' as TODO. (4) Scale is off by ~2 orders of magnitude: the real Slumbot strategy was computed with ~250,000 core-hours and ~2 TB RAM (per GTO Wizard citing the system's figures); 31 GB is ~1.5% of that. Reaching genuine near-Slumbot strength requires a fine card abstraction whose regret/strategy tables vastly exceed 31 GB RAM. The claim's own fields (must-train, 'not consumer-scale for full strength', no pre-trained model) are accurate and support holds=false. Sources: https://github.com/ericgjackson/slumbot2017 (MIT, empty README), https://github.com/ericgjackson/slumbot2019 (README: CFR+/MCCFR, no pretrained, Disk-Based CFR+ TODO), https://blog.gtowizard.com/crushing-a-top-hunl-poker-bot/ (~250k core-hours, ~2TB RAM).

---

## ⚠️ DOWNLOAD REALITY CHECK (2026-07-08, actually attempted)

The research above said DyypHoldem "ships downloadable pretrained nets." **FALSE as of 2026-07-08 — verified by attempting the download:**

- **DyypHoldem** (`lucky72s/dyypholdem`) — cloned OK (code, 7.4M) but the Git-LFS pretrained nets
  **error `[410] Object does not exist on the server`** (e.g. `data/models/flop/final_cpu.tar`,
  192 MB). The LFS storage is dead. Code is at `C:/Users/explo/claude2/dyypholdem` (models missing).
- **DeepHoldem** (`happypepper/DeepHoldem`, the upstream source) — README: *"the counterfactual value
  networks are not included as part of this release, you will need to generate them yourself."* Only
  the preflop aux net ships.
- **The one community model share** (DeepHoldem issue #28, comment 689021950, IgnacioBolivar, 2020) was
  a **permission-restricted Google Drive** (`drive.google.com/file/d/1k5EiO-lkrerf2B3EGZbS...`) that
  multiple people reported they **could not download** ("access right"). Almost certainly dead now.

**Conclusion: DyypHoldem = DEAD END for a turnkey run** (no obtainable models; training the CFV nets
is cluster-scale, infeasible on 31GB). The remaining "download a pretrained bot" option is
**DecisionHoldem** (ships a blueprint, but **Baidu-only** download + **unverified 31GB RAM**). Net:
the "just run an open pretrained pro bot" avenue is largely BLOCKED. The reliable, in-our-control
lever is the **postflop-solver engine swap -> real-time TURN solving** (validated tonight by the RTR
river test).
