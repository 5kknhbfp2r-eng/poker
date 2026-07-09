#!/usr/bin/env python3
"""
river_build.py -- river layer for v4 (Phase R).

Full-tree river dumps OOM the box, so we solve the river as many ISOLATED 1-street
spots. collect_spots walks each surviving flop+turn dump to the river-chance nodes and
captures the REACH-WEIGHTED arriving OOP/IP ranges + pot (the ranges that actually
reach the river given the solved flop+turn play). Each (spot x sampled river card) is a
tiny TexasSolver river solve (~5s); results aggregate into hu_rules_v4.json
street='river' via hu_buckets -- the same vocabulary as flop/turn.

Usage:
  python river_build.py spots         # extract + print spot stats (no solving)
  python river_build.py solve [P]     # solve all sampled (spot x river) -> river dumps (P procs)
  python river_build.py aggregate     # aggregate river dumps -> merge street='river' into rules
"""
import glob
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor

import poker_sim
import hero
import hu_buckets
import ts_solve as TS
import v4_aggregate as V

TURN_SAMPLE = 6
RIVER_SAMPLE = 6
RWORK = V.OLD + "/ts_river"       # river solve dumps live here (scratch, not git)
os.makedirs(RWORK, exist_ok=True)


# ---------------------------------------------------------------------------
# 1. Collect river spots (arriving ranges + pot) by walking flop+turn
# ---------------------------------------------------------------------------
def collect_spots(node, board, street, pot, contrib, reach, spots, fam):
    nt = node.get("node_type")
    if nt == "chance_node":
        if street == 1:                       # turn deal
            kids = V._valid_turn_kids(node)
            if len(kids) > TURN_SAMPLE:
                kids = sorted(kids, key=lambda kc: V._shash(kc[0]))[:TURN_SAMPLE]
            for card, child in kids:
                pc = poker_sim.parse_card(card)
                if pc in board:
                    continue
                collect_spots(child, board + [pc], 2, pot, {0: 0.0, 1: 0.0},
                              reach, spots, fam)
        elif street == 2:                     # RIVER deal -> record arriving spot
            spots.append({"board": [list(c) for c in board], "pot": pot,
                          "reach": {0: dict(reach[0]), 1: dict(reach[1])}})
        return
    if nt != "action_node":
        return
    player = node["player"]
    strat = node.get("strategy") or {}
    acts = strat.get("actions") or []
    per = strat.get("strategy") or {}
    snum = 1 if street == 1 else 2
    ch = node.get("childrens") or {}
    for i, a in enumerate(acts):
        child = ch.get(a)
        if child is None:
            continue
        if V.abstract(a, fam, snum, pot) in ("r", "ai"):
            continue                          # prune re-raise / all-in lines
        nr = {0: reach[0], 1: reach[1]}
        nr[player] = {c: reach[player].get(c, 0.0) * probs[i]
                      for c, probs in per.items()}
        npot, nc = V._apply(a, player, pot, contrib)
        collect_spots(child, board, street, npot, nc, nr, spots, fam)


def spots_from_dump(path, fam):
    d = json.load(open(path))
    f = V.FAMILIES[fam]
    oop_per = (d.get("strategy") or {}).get("strategy") or {}
    ipsrc = V.check_child(d) or V.small_bet_child(d)
    ip_per = ((ipsrc or {}).get("strategy") or {}).get("strategy") or {}
    reach = {1: {c: 1.0 for c in oop_per}, 0: {c: 1.0 for c in ip_per}}
    flop = [tuple(c) for c in
            poker_sim.parse_board(os.path.basename(path)[len("out_"):-len(".json")])]
    spots = []
    collect_spots(d, list(flop), 1, f["pot"], {0: 0.0, 1: 0.0}, reach, spots, fam)
    for s in spots:
        s["fam"] = fam
    return spots


def all_spots():
    spots = []
    for fam in ("3bp", "srp"):
        for path in sorted(glob.glob(V.FAMILIES[fam]["dir"] + "/out_*.json")):
            spots.extend(spots_from_dump(path, fam))
    return spots


# ---------------------------------------------------------------------------
# 2. Solve one isolated river spot x river card
# ---------------------------------------------------------------------------
RIVER_PARAMS = """set_pot {pot}
set_effective_stack {stack}
set_board {board}
set_range_oop {oop}
set_range_ip {ip}
set_bet_sizes oop,river,bet,75
set_bet_sizes ip,river,bet,75
set_bet_sizes oop,river,raise,60
set_bet_sizes ip,river,raise,60
set_bet_sizes oop,river,allin
set_bet_sizes ip,river,allin
set_allin_threshold 0.67
set_raise_limit 2
build_tree
set_thread_num 3
set_accuracy 0.5
set_max_iteration 150
set_use_isomorphism 1
start_solve
set_dump_rounds 1
dump_result {out}
"""


def _arriving_range(reach_p, base_w, dead):
    """{combo: range_freq*reach} for combos not conflicting with the board."""
    out = {}
    for combo, r in reach_p.items():
        if r <= 0:
            continue
        h = poker_sim.parse_hand(combo)
        if h[0] in dead or h[1] in dead:
            continue
        w = base_w.get(hero.hand_class(list(h)), 0.0) * r
        if w > 1e-4:
            out[combo] = w
    return out


def solve_spot(args):
    idx, spot, river = args
    fam = spot["fam"]
    f = V.FAMILIES[fam]
    board5 = [tuple(c) for c in spot["board"]] + [poker_sim.parse_card(river)]
    dead = set(board5)
    oop = _arriving_range(spot["reach"][1], f["oop"], dead)
    ip = _arriving_range(spot["reach"][0], f["ip"], dead)
    if len(oop) < 5 or len(ip) < 5:
        return None
    pot = spot["pot"]
    stack = f["stack"] - (pot - f["pot"]) / 2.0
    if stack < 1:
        return None
    rs = ",".join(f"{c}:{w:.4f}" for c, w in oop.items())
    is_ = ",".join(f"{c}:{w:.4f}" for c, w in ip.items())
    board = ",".join(poker_sim.card_str(c) for c in board5)
    out = f"{RWORK}/r_{fam}_{idx}.json"
    pf = f"{RWORK}/p_{fam}_{idx}.txt"
    open(pf, "w").write(RIVER_PARAMS.format(pot=round(pot, 1), stack=round(stack, 1),
                        board=board, oop=rs, ip=is_, out=out))
    try:
        subprocess.run([TS.TS, "--input_file", pf], cwd=TS.TSDIR,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120)
    except Exception:
        return None
    return out if os.path.exists(out) else None


def _shash_pick(items, keyfn, n):
    return sorted(items, key=keyfn)[:n] if len(items) > n else items


def build_solve_jobs(spots):
    """(idx, spot, river_card) for a hash-shuffled sample of river cards per spot."""
    jobs = []
    idx = 0
    for spot in spots:
        dead = set(tuple(c) for c in spot["board"])
        cards = [r + s for r in poker_sim.RANKS for s in "cdhs"]
        cards = [c for c in cards if poker_sim.parse_card(c) not in dead]
        cards = _shash_pick(cards, V._shash, RIVER_SAMPLE)
        for rc in cards:
            jobs.append((idx, spot, rc)); idx += 1
    return jobs


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------
def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "spots"
    if mode == "spots":
        spots = all_spots()
        n3 = sum(1 for s in spots if s["fam"] == "3bp")
        print(f"{len(spots)} river spots (3bp {n3}, srp {len(spots)-n3})")
        jobs = build_solve_jobs(spots)
        print(f"{len(jobs)} (spot x river) solve jobs @ ~5s each")
        s = spots[len(spots) // 3]
        f = V.FAMILIES[s["fam"]]
        oop = _arriving_range(s["reach"][1], f["oop"], set(tuple(c) for c in s["board"]))
        ip = _arriving_range(s["reach"][0], f["ip"], set(tuple(c) for c in s["board"]))
        bs = "".join(poker_sim.card_str(tuple(c)) for c in s["board"])
        print(f"sample spot [{s['fam']}]: turn={bs} pot={s['pot']:.1f} "
              f"stack={f['stack']-(s['pot']-f['pot'])/2:.1f} "
              f"| oop {len(oop)} combos w={sum(oop.values()):.1f} "
              f"| ip {len(ip)} combos w={sum(ip.values()):.1f}")
    elif mode == "solve":
        procs = int(sys.argv[2]) if len(sys.argv) > 2 else 20
        jobs = build_solve_jobs(all_spots())
        print(f"solving {len(jobs)} river spots across {procs} procs...")
        t0 = time.time()
        ok = 0
        with ProcessPoolExecutor(max_workers=procs) as ex:
            for i, r in enumerate(ex.map(solve_spot, jobs)):
                if r:
                    ok += 1
                if (i + 1) % 200 == 0:
                    print(f"  {i+1}/{len(jobs)} ({ok} ok) {(i+1)/(time.time()-t0):.1f}/s",
                          flush=True)
        print(f"done: {ok}/{len(jobs)} solved in {time.time()-t0:.0f}s")


if __name__ == "__main__":
    main()
