#!/usr/bin/env python3
"""
ts_solve.py -- TexasSolver console pipeline for HU spot families (Phase 1 step 4).

Family #1: BTN opens 2.25bb -> BB 3-bets to 9.9bb -> BTN calls. Pot 19.8bb,
190bb behind. OOP = BB's 3-bet range, IP = BTN's call-arrival range (both from
hu_ranges, including the same-mix cascade: a class 4-bets on m<r4 and calls on
r4<=m<r4+c, so its call arrival is the overlap of that slice with its open slice).

Per board: generate params -> console_solver.exe -> parse JSON -> aggregate the
combo-level solver mixes into OUR strategy's tiers (via hero.classify_made_hand)
so the rules we write are in the vocabulary hu_decide speaks.

Usage:
  python ts_solve.py test          # solve 1 board, print aggregate
  python ts_solve.py sweep         # solve all boards (writes agg JSONL)
  python ts_solve.py table         # print the cross-board rule table
"""
import json
import os
import subprocess
import sys
import time

import poker_sim
import hero
import hu_ranges as hr

TSDIR = r"C:/Users/explo/claude2/ts/TexasSolver-v0.2.0-Windows"
TS = os.path.join(TSDIR, "console_solver.exe")
_SCRATCH = r"C:/Users/explo/AppData/Local/Temp/claude/C--Users-explo-claude2-poker/1948959d-9cca-48eb-a289-bc8e47cebe85/scratchpad"
FAMILY = os.environ.get("TS_FAMILY", "3bp")
DUMP_ROUNDS = int(os.environ.get("TS_DUMP_ROUNDS", "2"))   # 2 = flop+turn; 3 = +river
WORK = os.environ.get("TS_WORK") or os.path.join(_SCRATCH, f"ts_{FAMILY}")
AGG = os.path.join(WORK, "agg.jsonl")

if FAMILY == "srp":
    POT = 4.5       # bb, after open 2.25 / BB call
    STACK = 100.0   # solve at 100bb effective: the full 197.75 (SPR 44) tree
                    # needs >19.7 GB and OOMs this 31 GB machine (watchdog-killed;
                    # almost certainly what crashed the box). 100bb is the standard
                    # solve depth; adjust late-street jam thresholds at transcription.
else:
    POT = 19.8      # bb, after open 2.25 / 3bet 9.9 / call
    STACK = 190.1   # bb behind

BOARDS = [
    ("Ah7d2c", "A-dry"),      ("As9s4d", "A-twotone"),   ("AsKd7h", "AK-high"),
    ("Kh8d3c", "K-dry"),      ("KsQd6h", "KQ-broadway"), ("KsTs5d", "K-twotone"),
    ("Qh7d2c", "Q-dry"),      ("QsJd8h", "QJ8-conn"),    ("QsTs6c", "Q-twotone"),
    ("JhTd7c", "JT7-conn"),   ("Jd6h2c", "J-dry"),       ("Ts9d5c", "T95-conn"),
    ("Ts8s3h", "T83-twotone"),("9s8d6c", "986-conn"),    ("8s7s4d", "874-twotone"),
    ("7h4d2c", "7-low-dry"),  ("6s5d3c", "653-low-conn"),("8h8d3c", "88-paired"),
    ("KsKd6h", "KK-paired"),  ("5s5c2d", "55-paired"),   ("Qs9s4s", "Q-monotone"),
    ("7s5s2s", "7-monotone"),
]
if FAMILY == "srp":
    # 12 representative boards (2-3 per texture bucket): SRP solves cost ~10-15
    # min each at ~10-16 GB, so the sweep is trimmed to what rule-aggregation needs.
    _SRP_KEEP = {"Ah7d2c", "Kh8d3c", "AsKd7h", "As9s4d", "Ts8s3h", "QsJd8h",
                 "Ts9d5c", "6s5d3c", "8h8d3c", "KsKd6h", "Qs9s4s", "7s5s2s"}
    BOARDS = [b for b in BOARDS if b[0] in _SRP_KEEP]


# ---------------------------------------------------------------------------
# Ranges (from hu_ranges, in solver "cls:freq" format)
# ---------------------------------------------------------------------------
def bb_3bet_range():
    if FAMILY == "srp":
        # SRP: OOP = the BB's flat-call arrival (the slice between 3-bet and fold)
        d = {}
        for cls in hr.ALL_CLASSES:
            r3, c = hr.rc(hr.BB_VS_OPEN, cls)
            w = max(0.0, min(r3 + c, 1.0) - r3)
            if w > 0.001:
                d[cls] = w
        return d
    return {c: f for c, f in hr._BB3.items() if f > 0.001}


def btn_call_arrival():
    if FAMILY == "srp":
        # SRP: IP = the full opening range
        return {c: f for c, f in hr.SB_OPEN.items() if f > 0.001}
    d = {}
    for cls in hr.ALL_CLASSES:
        fo = hr.SB_OPEN.get(cls, 0.0)
        r4, c = hr.rc(hr.SB_VS_3BET, cls)
        w = max(0.0, min(r4 + c, fo) - min(r4, fo))
        if w > 0.001:
            d[cls] = w
    return d


def rng_str(d):
    return ",".join(f"{c}:{f:.3f}" for c, f in sorted(d.items()))


def board_str(b):
    return ",".join(b[i:i + 2] for i in range(0, 6, 2))


# ---------------------------------------------------------------------------
# Solver run
# ---------------------------------------------------------------------------
PARAMS = """set_pot {pot}
set_effective_stack {stack}
set_board {board}
set_range_oop {oop}
set_range_ip {ip}
""" + ("" if FAMILY == "srp" else "set_bet_sizes oop,flop,bet,33\n") + \
    """set_bet_sizes ip,flop,bet,""" + ("33" if FAMILY == "srp" else "33,75") + """
set_bet_sizes oop,flop,raise,60
set_bet_sizes ip,flop,raise,60
set_bet_sizes oop,flop,allin
set_bet_sizes ip,flop,allin
set_bet_sizes oop,turn,bet,66
set_bet_sizes ip,turn,bet,66
set_bet_sizes oop,turn,raise,60
set_bet_sizes ip,turn,raise,60
set_bet_sizes oop,turn,allin
set_bet_sizes ip,turn,allin
set_bet_sizes oop,river,bet,75
set_bet_sizes ip,river,bet,75
set_bet_sizes oop,river,raise,60
set_bet_sizes ip,river,raise,60
set_bet_sizes oop,river,allin
set_bet_sizes ip,river,allin
set_allin_threshold 0.67
set_raise_limit 2
build_tree
set_thread_num 22
set_accuracy 0.5
set_max_iteration 250
set_print_interval 100
set_use_isomorphism 1
start_solve
set_dump_rounds {dump_rounds}
dump_result {out}
"""


MEM_CAP = 18e9      # kill the solver if it exceeds ~18 GB (31 GB machine --
                    # a runaway deep-SPR tree OOMing Windows is worse than a retry)


def _proc_mem(pid):
    try:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-c", f"(Get-Process -Id {pid}).WorkingSet64"],
            capture_output=True, text=True, timeout=20).stdout.strip()
        return int(out)
    except Exception:
        return 0


def solve_board(board, tag):
    os.makedirs(WORK, exist_ok=True)
    pfile = os.path.join(WORK, f"params_{board}.txt")
    ofile = os.path.join(WORK, f"out_{board}.json")
    with open(pfile, "w") as f:
        f.write(PARAMS.format(pot=POT, stack=STACK, board=board_str(board),
                              oop=rng_str(bb_3bet_range()),
                              ip=rng_str(btn_call_arrival()), out=ofile,
                              dump_rounds=DUMP_ROUNDS))
    t0 = time.time()
    p = subprocess.Popen([TS, "--input_file", pfile], cwd=TSDIR,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    peak = 0
    while p.poll() is None:
        time.sleep(5)
        mem = _proc_mem(p.pid)
        peak = max(peak, mem)
        if mem > MEM_CAP:
            p.kill()
            raise RuntimeError(f"{board}: killed at {mem/1e9:.1f} GB (mem cap)")
        if time.time() - t0 > 1800:
            p.kill()
            raise RuntimeError(f"{board}: killed after 30 min (time cap)")
    dt = time.time() - t0
    if not os.path.exists(ofile):
        raise RuntimeError(f"{board}: no output (exit {p.returncode}, peak "
                           f"{peak/1e9:.1f} GB)")
    print(f"  [{board}] peak mem {peak/1e9:.1f} GB", flush=True)
    return ofile, dt


# ---------------------------------------------------------------------------
# Aggregation: solver combo mixes -> our tier vocabulary
# ---------------------------------------------------------------------------
def tier_of(hole, board_cards):
    label, _ = hero.classify_made_hand(list(hole), board_cards)
    outs = hero.count_draw_outs(list(hole), board_cards)
    if label in ("two_pair", "trips_set", "straight", "flush", "full_house",
                 "quads", "straight_flush"):
        t = "strong"
    elif label in ("overpair", "top_pair_good_kick", "top_pair_weak_kick"):
        t = "tp"
    elif label in ("mid_pair", "bottom_pair", "underpair", "pair"):
        t = "mid"
    else:
        t = "air"
    if t in ("mid", "air") and outs >= 8:
        return t + "+sd"
    if t == "air" and outs >= 4:
        return "air+gs"
    return t


def agg_node(node, board_cards, range_w, label):
    """Aggregate a decision node's per-combo strategy by tier."""
    st = node.get("strategy", {})
    acts = st.get("actions", [])
    per = st.get("strategy", {})
    # simplify action names: FOLD/CALL/CHECK stay; BET/RAISE/ALLIN get bucketed
    def aname(a):
        w = a.split()
        if w[0] in ("FOLD", "CALL", "CHECK", "ALLIN"):
            return w[0]
        if float(w[1]) >= STACK - 1:                              # stack-sized = jam
            return "ALLIN"
        return f"{w[0]}{round(float(w[1]) / POT * 100 / 25) * 25}"  # pot% to nearest 25
    keys = [aname(a) for a in acts]
    out = {}
    for combo, probs in per.items():
        hole = tuple(poker_sim.parse_hand(combo))
        cls = hero.hand_class(list(hole))
        w = range_w.get(cls, 0.0)
        if w <= 0:
            continue
        t = tier_of(hole, board_cards)
        rec = out.setdefault(t, {})
        rec["_w"] = rec.get("_w", 0.0) + w
        for k, p in zip(keys, probs):
            rec[k] = rec.get(k, 0.0) + w * p
    # normalize
    for t, rec in out.items():
        wt = rec.pop("_w")
        for k in list(rec):
            rec[k] = round(rec[k] / wt, 3)
        rec["_weight"] = round(wt, 2)
    return {"node": label, "tiers": out}


def analyze(ofile, board, tag):
    d = json.load(open(ofile))
    board_cards = poker_sim.parse_board(board)
    bb_w = bb_3bet_range()
    btn_w = btn_call_arrival()
    res = {"board": board, "tag": tag, "nodes": []}
    # node 1: OOP (BB 3-bettor) flop lead decision
    res["nodes"].append(agg_node(d, board_cards, bb_w, "OOP-flop-lead"))
    ch = d.get("childrens", {})
    # node 2: IP response vs the 33% c-bet
    for k, v in ch.items():
        if k.startswith("BET"):
            res["nodes"].append(agg_node(v, board_cards, btn_w, f"IP-vs-cbet({k})"))
    # node 3: IP after OOP checks
    if "CHECK" in ch:
        res["nodes"].append(agg_node(ch["CHECK"], board_cards, btn_w, "IP-after-check"))
        # node 4: OOP response vs IP 33% stab (check-raise data)
        ch2 = ch["CHECK"].get("childrens", {})
        for k, v in ch2.items():
            if k.startswith("BET"):
                res["nodes"].append(agg_node(v, board_cards, bb_w, f"OOP-vs-stab({k})"))
                break
    return res


def show(res):
    print(f"\n=== {res['board']} ({res['tag']}) ===")
    for nd in res["nodes"]:
        print(f"  [{nd['node']}]")
        for t in ("strong", "tp", "mid", "mid+sd", "air+sd", "air+gs", "air"):
            rec = nd["tiers"].get(t)
            if not rec:
                continue
            acts = " ".join(f"{k}={v:.2f}" for k, v in sorted(rec.items())
                            if k != "_weight")
            print(f"    {t:7s} (w{rec['_weight']:6.1f}): {acts}")


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "test"
    if mode == "test":
        b, tag = BOARDS[0]
        ofile, dt = solve_board(b, tag)
        print(f"solved {b} in {dt:.0f}s")
        res = analyze(ofile, b, tag)
        show(res)
        os.makedirs(WORK, exist_ok=True)
        with open(AGG, "a") as f:
            f.write(json.dumps(res) + "\n")
    elif mode == "sweep":
        start = int(sys.argv[2]) if len(sys.argv) > 2 else 0
        for b, tag in BOARDS[start:]:
            ofile, dt = solve_board(b, tag)
            res = analyze(ofile, b, tag)
            with open(AGG, "a") as f:
                f.write(json.dumps(res) + "\n")
            print(f"done {b} ({tag}) in {dt:.0f}s", flush=True)
    elif mode == "table":
        rows = [json.loads(l) for l in open(AGG)]
        seen = {}
        for r in rows:                       # last write wins per board
            seen[r["board"]] = r
        for r in seen.values():
            show(r)


if __name__ == "__main__":
    main()
