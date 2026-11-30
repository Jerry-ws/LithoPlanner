"""Genetic programming of a dispatching rule (amendment 4; cf. Pickardt et al. 2010,
Hildebrandt & Branke 2014 / Nguyen et al. 2017 surveys on GP hyper-heuristics for
scheduling).

A rule is an expression tree; when a machine m is free, every waiting lot j that may run
on m (with its best pod) and can start within 300 s gets score = tree(features) and the
highest score runs. Terminals (per candidate, scale-free or in hours):
  P      processing time on m (h)          EFF   fastest time / time on m
  SLACK  due - now - P (h)                  SETUP sequence-dependent setup (h)
  MOVES  reticle/pod transfers needed       HAND  machine idle caused by the transfer (h)
  WAIT   time since release (h)             CONG  waiting lots needing the same reticle
  constants 0.5, 1, 2
Functions: +, -, *, protected division (x / y, 1 if |y| < 1e-6), max, min. Depth <= 5.

Fitness (lower is better), on dev seed 101 x the 3 dev snapshots, relative to the
same-scenario references:
   - (lots / lots_atcs - 1) + (tardy / tardy_atcs - 1) + (wtard / wtard_atcs - 1)
   + 0.5 (transfers / transfers_nexperia - 1) + 0.5 (wait / wait_nexperia - 1)
v2: the wafer-weighted tardiness term was added after v1 (results_v3/gp_v1_rejected)
evolved a rule that pushes already-overdue lots to the back (they count as tardy anyway),
which improves the tardy-lot count while starving old lots.
Evaluation cap: a fitness simulation longer than 150 s wall (normal: 20-40 s) is aborted and
scored as the worst fitness; degenerate rules let the queue explode and slow everything.
Selection of the final rule: the best 5 rules of the last generation are re-evaluated on
dev seeds 102 and 103; the one with the best mean fitness there is kept (guards against
over-fitting the evolution seed). Test snapshots are never used.

Usage:
    python lithoplanner/gp.py evolve      # budget-capped, results_v3/gp/
    python lithoplanner/gp.py select
"""
from __future__ import annotations

import json
import math
import random
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

TERMS = ['P', 'EFF', 'SLACK', 'SETUP', 'MOVES', 'HAND', 'WAIT', 'CONG', 'CR', '0.5', '1', '2']
FUNCS = {'add': 2, 'sub': 2, 'mul': 2, 'pdiv': 2, 'max': 2, 'min': 2}
MAX_DEPTH = 5
OUT = ROOT / 'lithoplanner/results_v3/gp'
POP, GENS, TOUR, PX, PM, ELITE = 48, 20, 3, 0.8, 0.2, 2
BUDGET_H = 3.0
DEV = ['Instance_02_305jobs', 'Instance_05_417jobs', 'Instance_08_625jobs']


# ---------------------------------------------------------------- trees (nested lists)
def rand_tree(rng, depth, full=False):
    if depth <= 1 or (not full and rng.random() < 0.3):
        return rng.choice(TERMS)
    f = rng.choice(list(FUNCS))
    return [f] + [rand_tree(rng, depth - 1, full) for _ in range(FUNCS[f])]


def depth(t):
    return 1 if isinstance(t, str) else 1 + max(depth(c) for c in t[1:])


def nodes(t, path=()):
    yield path, t
    if not isinstance(t, str):
        for i, c in enumerate(t[1:], 1):
            yield from nodes(c, path + (i,))


def get(t, path):
    for i in path:
        t = t[i]
    return t


def put(t, path, sub):
    if not path:
        return sub
    t = json.loads(json.dumps(t))
    cur = t
    for i in path[:-1]:
        cur = cur[i]
    cur[path[-1]] = sub
    return t


def crossover(a, b, rng):
    for _ in range(10):
        pa, _ = rng.choice(list(nodes(a)))
        pb, sb = rng.choice(list(nodes(b)))
        c = put(a, pa, json.loads(json.dumps(sb)))
        if depth(c) <= MAX_DEPTH:
            return c
    return a


def mutate(a, rng):
    for _ in range(10):
        p, _ = rng.choice(list(nodes(a)))
        c = put(a, p, rand_tree(rng, rng.randint(1, 3)))
        if depth(c) <= MAX_DEPTH:
            return c
    return a


def to_str(t):
    if isinstance(t, str):
        return t
    return f"{t[0]}({', '.join(to_str(c) for c in t[1:])})"


def pdiv(x, y):
    return x / y if abs(y) > 1e-6 else 1.0


ENV = {'add': lambda a, b: a + b, 'sub': lambda a, b: a - b, 'mul': lambda a, b: a * b, 'pdiv': pdiv,
       'max': max, 'min': min, '__builtins__': {}}


def compile_rule(t):
    """-> f(P, EFF, SLACK, SETUP, MOVES, HAND, WAIT, CONG) -> float"""
    src = f"lambda P, EFF, SLACK, SETUP, MOVES, HAND, WAIT, CONG, CR=0.0: {to_str(t)}"
    return eval(src, ENV)          # the expression only contains names from TERMS / FUNCS


# hand-made individuals placed in the first population (documented seeding)
SEEDS = [
    ['mul', 'EFF', ['pdiv', '1', 'P']],                                   # efficiency-weighted SPT
    ['sub', ['pdiv', '1', 'P'], ['mul', '2', 'MOVES']],                   # SPT with move penalty
    ['sub', ['pdiv', 'EFF', ['max', 'SLACK', '0.5']], 'MOVES'],           # slack / efficiency, move penalty
    ['sub', ['min', ['sub', '0.5', 'SLACK'], '2'], ['add', 'MOVES', 'SETUP']],
]


# ---------------------------------------------------------------- fitness
def _fit_one(args):
    tree, seeds = args
    from lithoplanner import sim2
    from lithoplanner.core import load
    import csv
    refs = {}
    rows = list(csv.DictReader((ROOT / 'lithoplanner/results_v3/sim2_dev.csv').open(encoding='utf-8')))
    for r in rows:
        refs[(r['instance'], int(r['seed']), r['policy'])] = r
    data = ROOT / 'external/lithography_instances/10_real_world_instances'
    cache = ROOT / 'lithoplanner/.cache'
    vals, kpi = [], []
    for name in DEV:
        for seed in seeds:
            inst = load(data / f'{name}.xlsx', cache)
            arr = sim2.arrivals(inst, seed, 2)
            inst.jobs.update({j: t for _, j, t in arr})
            try:
                r = sim2.simulate(inst, 'gprule', seed, days=2, arr=arr, rt=dict(gp_expr=tree, max_wall_s=150))
            except Exception as ex:                 # a degenerate rule must not stop the run
                return 9e9, [repr(ex)]
            a, n = refs[(name, seed, 'atcs')], refs[(name, seed, 'nexperia')]
            f = (-(r['lots'] / float(a['lots']) - 1) + (r['tardy_lots'] / float(a['tardy_lots']) - 1)
                 + (r['wtard_wafer_h'] / float(a['wtard_wafer_h']) - 1)
                 + 0.5 * (r['transfers'] / float(n['transfers']) - 1)
                 + 0.5 * (r['transfer_wait_h'] / max(1e-6, float(n['transfer_wait_h'])) - 1))
            vals.append(f)
            kpi.append(dict(inst=name, seed=seed, lots=r['lots'], tardy=r['tardy_lots'], tr=r['transfers'],
                            trw=round(r['transfer_wait_h'], 2), wtard=round(r['wtard_wafer_h']),
                            open=r['overdue_unfinished'], meanw=round(r['mean_wait_h'], 2)))
    return sum(vals) / len(vals), kpi


def evolve(seed=0):
    OUT.mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed)
    pop = [json.loads(json.dumps(s)) for s in SEEDS]
    while len(pop) < POP:                          # ramped half-and-half
        d = rng.randint(2, MAX_DEPTH)
        pop.append(rand_tree(rng, d, full=rng.random() < 0.5))
    t0 = time.time()
    log = (OUT / 'evolve_log.jsonl').open('a', encoding='utf-8')
    seen = {}
    with ProcessPoolExecutor(4) as ex:
        for g in range(GENS):
            todo = [t for t in pop if to_str(t) not in seen]
            for t, res in zip(todo, ex.map(_fit_one, [(t, [101]) for t in todo])):
                seen[to_str(t)] = res
            fit = [seen[to_str(t)][0] for t in pop]
            order = sorted(range(len(pop)), key=lambda i: fit[i])
            best = pop[order[0]]
            rec = dict(gen=g, t=round(time.time() - t0), best=to_str(best), best_fit=fit[order[0]],
                       mean_fit=sum(f for f in fit if f < 1e9) / max(1, sum(f < 1e9 for f in fit)),
                       best_kpi=seen[to_str(best)][1])
            log.write(json.dumps(rec) + '\n')
            log.flush()
            print(json.dumps(rec)[:300], flush=True)
            if time.time() - t0 > BUDGET_H * 3600 or g == GENS - 1:
                break
            new = [pop[i] for i in order[:ELITE]]
            while len(new) < POP:
                def pick():
                    cand = rng.sample(range(len(pop)), TOUR)
                    return pop[min(cand, key=lambda i: fit[i])]
                c = crossover(pick(), pick(), rng) if rng.random() < PX else json.loads(json.dumps(pick()))
                if rng.random() < PM:
                    c = mutate(c, rng)
                new.append(c)
            pop = new
    final = sorted(pop, key=lambda t: seen[to_str(t)][0])[:5]
    (OUT / 'final_pop_top5.json').write_text(json.dumps([dict(tree=t, expr=to_str(t), fit101=seen[to_str(t)][0])
                                                         for t in final], indent=1), encoding='utf-8')


def select():
    top = json.loads((OUT / 'final_pop_top5.json').read_text(encoding='utf-8'))
    with ProcessPoolExecutor(4) as ex:
        res = list(ex.map(_fit_one, [(c['tree'], [102, 103]) for c in top]))
    for c, (f, k) in zip(top, res):
        c['fit_102_103'] = f
        c['kpi_102_103'] = k
    best = min(top, key=lambda c: c['fit_102_103'])
    (OUT / 'selected_rule.json').write_text(json.dumps(dict(selected=best, candidates=top), indent=1),
                                            encoding='utf-8')
    print('selected', best['expr'], best['fit_102_103'])


def from_str(e):
    """Inverse of to_str."""
    e = e.strip()
    if '(' not in e:
        return e
    f, rest = e.split('(', 1)
    rest = rest[:-1]
    args, depth_, cur = [], 0, ''
    for ch in rest:
        if ch == ',' and depth_ == 0:
            args.append(cur)
            cur = ''
            continue
        depth_ += ch == '('
        depth_ -= ch == ')'
        cur += ch
    args.append(cur)
    return [f.strip()] + [from_str(a) for a in args]


def top5_from_log():
    """Used when evolution is stopped early (v2b stopped after generation 14 because degenerate
    rules hit the evaluation cap): the five most recent DISTINCT best-of-generation rules from
    evolve_log.jsonl stand in for the final population's top 5."""
    rows = [json.loads(l) for l in (OUT / 'evolve_log.jsonl').read_text(encoding='utf-8').splitlines()]
    top, seen_e = [], set()
    for r in reversed(rows):
        if r['best'] not in seen_e:
            seen_e.add(r['best'])
            top.append(dict(tree=from_str(r['best']), expr=r['best'], fit101=r['best_fit'], gen=r['gen']))
        if len(top) == 5:
            break
    for c in top:
        assert to_str(c['tree']) == c['expr']
    (OUT / 'final_pop_top5.json').write_text(json.dumps(top, indent=1), encoding='utf-8')
    print(json.dumps([(c['gen'], round(c['fit101'], 3), c['expr']) for c in top], indent=1))


if __name__ == '__main__':
    {'evolve': evolve, 'select': select, 'top5-from-log': top5_from_log}[sys.argv[1]]()
