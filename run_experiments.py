import random
from poker_sim import (equity, parse_hand, parse_board, build_top_range,
                       preflop_ranking, class_combo_count)

# Warm the ranking cache with decent precision (used for all range experiments)
preflop_ranking(iters_per_class=40000)

ITERS = 150000
RANGE_ITERS = 120000

def cls_to_hand(spec):
    # spec like 'KTo','K9s','22' -> a concrete representative hand string
    if len(spec)==2:
        r=spec[0]; return r+'s'+r+'h'
    r1,r2,t=spec[0],spec[1],spec[2]
    if t=='s':
        return r1+'s'+r2+'s'
    else:
        return r1+'s'+r2+'h'

def eq_vs_random(spec, opps=1, iters=ITERS, seed=1):
    rng=random.Random(seed)
    h=parse_hand(cls_to_hand(spec))
    return equity([h],opponents=opps,board=[],iters=iters,rng=rng)[0]*100

def eq_vs_range(spec, pct, opps=1, iters=RANGE_ITERS, seed=2):
    rng=random.Random(seed)
    hs=cls_to_hand(spec); h=parse_hand(hs)
    used=set(h)
    rng_combos,_=build_top_range(pct,exclude_cards=used)
    return equity([h],opponents=opps,board=[],iters=iters,rng=rng,opp_range=rng_combos)[0]*100

print("=== EXPERIMENT A: equity vs single random hand ===")
A=['KTo','K9s','A6s','A8o','KQo','K9o','ATo','A2o','QJs','JTs','76s','22','55','AA','72o']
resA={}
for h in A:
    v=eq_vs_random(h); resA[h]=v
    print(f"{h:5s} {v:5.2f}%")

print("\n=== EXPERIMENT B: extrapolation ===")
print("-- +1%/rank claim (K9s..KQs) --")
B1=['K9s','KTs','KJs','KQs']
prev=None
for h in B1:
    v=eq_vs_random(h)
    d='' if prev is None else f"(+{v-prev:.2f})"
    print(f"{h:5s} {v:5.2f}% {d}"); prev=v
print("-- +3%/pair-level claim (22..TT) --")
B2=['22','55','66','77','88','99','TT']
prev=None
for h in B2:
    v=eq_vs_random(h)
    d='' if prev is None else f"(+{v-prev:.2f})"
    print(f"{h:5s} {v:5.2f}% {d}"); prev=v

print("\n=== EXPERIMENT C: vs random vs vs ranges ===")
C=['K9o','A6s','A8o','KTo','AJo','76s']
print(f"{'hand':6s}{'rand':>8s}{'top20':>8s}{'top10':>8s}{'top5':>8s}")
resC={}
for h in C:
    r=eq_vs_random(h)
    t20=eq_vs_range(h,20)
    t10=eq_vs_range(h,10)
    t5=eq_vs_range(h,5)
    resC[h]=(r,t20,t10,t5)
    print(f"{h:6s}{r:7.2f}%{t20:7.2f}%{t10:7.2f}%{t5:7.2f}%")

print("\n=== EXPERIMENT D: multiway (equity to win whole pot) vs N random ===")
D=['AA','AKo','KTo','A6s','76s','99']
print(f"{'hand':6s}{'1opp':>8s}{'2opp':>8s}{'3opp':>8s}{'5opp':>8s}")
resD={}
for h in D:
    vals=[]
    for n in [1,2,3,5]:
        vals.append(eq_vs_random(h,opps=n,iters=120000))
    resD[h]=vals
    print(f"{h:6s}"+"".join(f"{v:7.2f}%" for v in vals))

print("\n=== EXPERIMENT E: postflop boards vs top-20% continuing range ===")
def board_eq(handstr, boardstr, pct=20, iters=120000, seed=5):
    rng=random.Random(seed)
    h=parse_hand(handstr); b=parse_board(boardstr)
    used=set(h)|set(b)
    rng_combos,_=build_top_range(pct,exclude_cards=used)
    return equity([h],opponents=1,board=b,iters=iters,rng=rng,opp_range=rng_combos)[0]*100

e1=board_eq("9s9d","AhKd4c")
print(f"9s9d on Ah Kd 4c (two overcards), vs top20%: {e1:.2f}%")
e2=board_eq("TsTh","Jh8h3h")
print(f"TsTh on Jh 8h 3h (3-flush, hold none), vs top20%: {e2:.2f}%")
e3=board_eq("KdKs","QcJdTh")
print(f"KdKs on Qc Jd Th (4-to-straight board), vs top20%: {e3:.2f}%")
# also vs random for reference
def board_eq_rand(handstr, boardstr, iters=120000, seed=6):
    rng=random.Random(seed)
    h=parse_hand(handstr); b=parse_board(boardstr)
    return equity([h],opponents=1,board=b,iters=iters,rng=rng)[0]*100
print(f"  (ref vs random) 99 board1: {board_eq_rand('9s9d','AhKd4c'):.2f}%  TT board2: {board_eq_rand('TsTh','Jh8h3h'):.2f}%  KK board3: {board_eq_rand('KdKs','QcJdTh'):.2f}%")
