#!/usr/bin/env python3
"""
v4_aggregate.py -- re-bucket the SURVIVING TexasSolver dumps into the finer v4
vocabulary (hu_buckets: equity-vs-range octile x draw flag), NO re-solve.

The dumps (out_*.json, 3bp + srp, flop+turn) live in the poker.2 scratch dir. The
poker.2 aggregator (ts_solve.tier_of) collapsed every combo into 7 coarse tiers and
range-AVERAGED the solver's per-combo mixes -- the D6 leak. Here we replace ONLY that
bucketing axis with the solver's own axis (equity vs the arriving range), for the
FLOP decision nodes of both families, and emit hu_rules_v4.json (keyed by
family / role / context / texture / bucket -> action distribution) for hu_decide.

Scope (this slice): FLOP only. We stop at the first chance (turn) node. Turn is a
later slice -- keeping the v3 turn follow-through that produced the -40 baseline, so
this is a clean single-variable test of "do finer buckets let flop solver content
help?".

Usage:
  python v4_aggregate.py            # aggregate -> hu_rules_v4.json + coverage report
  python v4_aggregate.py check      # load the emitted table + spot-check cells
"""
import glob
import json
import os
import sys

import poker_sim
import hero
import hu_buckets
from slumbot_hu import _texture

OLD = (r"C:/Users/explo/AppData/Local/Temp/claude/"
       r"C--Users-explo-claude2-poker/1948959d-9cca-48eb-a289-bc8e47cebe85/scratchpad")

FAMILIES = {
    "3bp": dict(pot=19.8, stack=190.1, dir=OLD + "/ts_3bp",
                oop=hu_buckets._bb_3bet(), ip=hu_buckets._btn_call_arrival()),
    "srp": dict(pot=4.5, stack=100.0, dir=OLD + "/ts_srp",
                oop=hu_buckets._bb_flat_arrival(), ip=hu_buckets._btn_open()),
}
OUT = "hu_rules_v4.json"


def texture_bucket(board_cards):
    tex = _texture(board_cards)
    return ("mono" if tex["mono"] else "paired" if tex["paired"]
            else "wet" if (tex["twotone"] or tex["connected"]) else "dry")


def abstract(a, family):
    """Solver action name -> our abstract action token."""
    w = a.split()
    v = w[0]
    if v == "CHECK":
        return "x"
    if v == "CALL":
        return "c"
    if v == "FOLD":
        return "f"
    if v == "ALLIN":
        return "ai"
    amt = float(w[1])
    f = FAMILIES[family]
    if amt >= f["stack"] - 1.0:
        return "ai"
    if v == "BET":
        return "bs" if amt / f["pot"] <= 0.5 else "bb"
    return "r"          # RAISE (non-allin) -> canonical raise


def small_bet_child(node):
    """The smallest non-check BET child (the c-bet / stab we model)."""
    bets = []
    for k, v in (node.get("childrens") or {}).items():
        if k.startswith("BET"):
            bets.append((float(k.split()[1]), v))
    bets.sort(key=lambda x: x[0])
    return bets[0][1] if bets else None


def check_child(node):
    for k, v in (node.get("childrens") or {}).items():
        if k.startswith("CHECK"):
            return v
    return None


def record(cells, node, board_cards, family, role, base_w, reach=None):
    """Accumulate a decision node's per-combo strategy into (tex,bucket) cells.
    role: 1=OOP, 0=IP.  base_w: {class: freq}.  reach: optional {combo: prob}."""
    strat = node.get("strategy") or {}
    acts = strat.get("actions") or []
    per = strat.get("strategy") or {}
    names = [abstract(a, family) for a in acts]
    # context = whether hero is DEFENDING (node offers a fold) vs leading/stabbing.
    # This separates e.g. IP-vs-c-bet ("face") from IP-stab ("lead"), which have
    # different action menus AND different ranges and must not merge.
    ctx = "face" if "f" in names else "lead"
    is_btn = (role == 0)
    role_s = "ip" if role == 0 else "oop"
    tex = texture_bucket(board_cards)
    for combo, probs in per.items():
        hole = tuple(poker_sim.parse_hand(combo))
        cls = hero.hand_class(list(hole))
        w = base_w.get(cls, 0.0)
        if reach is not None:
            w *= reach.get(combo, 0.0)
        if w <= 0:
            continue
        e, dl = hu_buckets.bucket(hole, board_cards, family, is_btn)
        key = (family, role_s, ctx, tex, hu_buckets.bkey(e, dl))
        cell = cells.setdefault(key, {"_w": 0.0})
        cell["_w"] += w
        for nm, p in zip(names, probs):
            cell[nm] = cell.get(nm, 0.0) + w * p


def process_dump(cells, family, path):
    d = json.load(open(path))
    board = os.path.basename(path)[len("out_"):-len(".json")]
    board_cards = poker_sim.parse_board(board)
    f = FAMILIES[family]

    # OOP flop lead (root, player 1). 3bp: check/bet/allin; srp: check/allin only.
    root = d
    if family == "3bp":
        record(cells, root, board_cards, family, 1, f["oop"])
        cb = small_bet_child(root)                       # IP faces the c-bet
        if cb is not None:
            record(cells, cb, board_cards, family, 0, f["ip"])
    # after OOP checks -> IP stab decision (player 0)
    cc = check_child(root)
    if cc is not None:
        record(cells, cc, board_cards, family, 0, f["ip"])
        # OOP faces the IP stab -- reach-weight by P(OOP checked the flop)
        racts = (root.get("strategy") or {}).get("actions") or []
        rper = (root.get("strategy") or {}).get("strategy") or {}
        ci = racts.index("CHECK") if "CHECK" in racts else None
        reach = ({combo: probs[ci] for combo, probs in rper.items()}
                 if ci is not None else None)
        stab = small_bet_child(cc)
        if stab is not None:
            record(cells, stab, board_cards, family, 1, f["oop"], reach=reach)
    return board


def normalize(cells):
    """cells{(fam,role,ctx,tex,bkey):{action:sum,_w}} -> rules[fam][role][ctx][tex][bkey]."""
    rules = {}
    for (fam, role, ctx, tex, bk), cell in cells.items():
        w = cell.pop("_w")
        dist = {k: round(v / w, 4) for k, v in cell.items()}
        (rules.setdefault(fam, {}).setdefault(role, {})
              .setdefault(ctx, {}).setdefault(tex, {}))[bk] = {
            "w": round(w, 2), **dist}
    return rules


def coverage(rules):
    print("\nCOVERAGE (weight per cell; sparse cells < ~5 fall back to v3 at play):")
    for fam in sorted(rules):
        for role in sorted(rules[fam]):
            for ctx in sorted(rules[fam][role]):
                for tex in sorted(rules[fam][role][ctx]):
                    cells = rules[fam][role][ctx][tex]
                    tw = sum(c["w"] for c in cells.values())
                    print(f"  {fam:3s} {role:3s} {ctx:4s} {tex:6s}: "
                          f"{len(cells):2d} cells, tot w={tw:7.1f}")


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "check":
        spot_check()
        return
    cells = {}
    for family, f in FAMILIES.items():
        dumps = sorted(glob.glob(f["dir"] + "/out_*.json"))
        print(f"[{family}] {len(dumps)} dumps")
        for i, p in enumerate(dumps):
            b = process_dump(cells, family, p)
            print(f"  ({i+1}/{len(dumps)}) {b}", flush=True)
    rules = normalize(cells)
    with open(OUT, "w") as fh:
        json.dump(rules, fh, indent=0, sort_keys=True)
    print(f"\nwrote {OUT}")
    coverage(rules)


def spot_check():
    rules = json.load(open(OUT))
    print("SPOT CHECKS (does the finer table behave sanely?):")

    def dump(fam, role, ctx, tex, label):
        cells = rules.get(fam, {}).get(role, {}).get(ctx, {}).get(tex, {})
        print(f"\n  [{label}] {fam}/{role}/{ctx}/{tex}:")
        for bk in sorted(cells):
            c = cells[bk]
            acts = " ".join(f"{k}={v}" for k, v in sorted(c.items()) if k != "w")
            print(f"    {bk} (w{c['w']:6.1f}): {acts}")

    # IP c-bet/stab on a dry board: high buckets should bet more; check monotonic.
    dump("3bp", "oop", "lead", "dry", "3bp OOP flop lead, dry")
    dump("srp", "ip", "lead", "dry", "srp IP stab, dry")
    dump("3bp", "ip", "face", "dry", "3bp IP vs c-bet, dry")


if __name__ == "__main__":
    main()
