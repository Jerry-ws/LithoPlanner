"""Dynamic execution of a Nexperia snapshot under uncertainty (discrete-event).

Why: a static plan assumes nominal times. The Nexperia digital-twin study (Deenen,
Adriaensen & Fowler, WSC 2022) reports that in the real area processing times are
right-skewed by machine "hiccups", setup times are very stochastic because one
operator serves several steppers, and machine downs are rare but long. The
compendium gives no MES samples, so the distributions below are explicit,
swept ASSUMPTIONS shaped after that description:

  processing  nominal * exp(N(0, cv_p)) * (1 + hiccup), hiccup ~ U(0.2, 1.0) w.p. p_hiccup
  setup       nominal + operator delay ~ Exp(mean delay_s) w.p. p_delay
  downs       after a lot, w.p. p_down the machine is down for LogNormal(mean down_mean_s, cv 1)

All random draws are pre-generated per replication (per job, per machine event
index) and shared by every policy: common random numbers, so policy differences
are not luck.

Policies
  online rules  'nexperia' (published current practice), 'atcs', 'edd', 'spt'
  'resched-rule' ablation: same hourly re-planning loop but the plan is the SPT
                list decode without any search
  'resched-SA'  every `interval_s` the remaining WIP is re-planned from the current
                state with simulated annealing for `budget_s` wall seconds (16 cores,
                nominal times); machines then follow their planned sequences; if a
                machine's plan is exhausted it falls back to 'spt'.
Realised KPIs over the horizon: wafers completed, squared tardiness (incomplete
jobs charged at the horizon end), on-time completions, setup seconds, reticle/pod
transfers, utilisation.
"""
from __future__ import annotations

import math
import random
import time
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

from .core import SCALE, load
from .paper import ALPHA, H_SECONDS, d_norm, min_proc

DEFAULT_NOISE = dict(cv_p=0.05, p_hiccup=0.05, p_delay=0.4, delay_s=180.0, p_down=0.02,
                     down_mean_s=5400.0)


@dataclass
class State:
    now: int = 0
    machine_free: dict = field(default_factory=dict)     # m -> tick
    machine_last: dict = field(default_factory=dict)     # m -> job or None
    ret_use: dict = field(default_factory=dict)          # reticle -> (machine, end)
    pod_use: dict = field(default_factory=dict)          # pod -> (machine, end)
    waiting: set = field(default_factory=set)


def draws(inst, rep, noise):
    rng = random.Random(1_000_003 * rep + 17)
    proc = {}
    for j in sorted(inst.jobs):
        f = math.exp(rng.gauss(0, noise['cv_p']))
        if rng.random() < noise['p_hiccup']:
            f *= 1 + rng.uniform(0.2, 1.0)
        proc[j] = f
    mrng = {m: random.Random(7919 * rep + 31 * m + 5) for m in inst.machines}
    seq = {}
    for m, r in mrng.items():
        delays, downs = [], []
        for _ in range(4000):
            delays.append(r.expovariate(1 / noise['delay_s']) if r.random() < noise['p_delay'] else 0.0)
            if r.random() < noise['p_down']:
                mu, sd = noise['down_mean_s'], noise['down_mean_s']
                s2 = math.log(1 + (sd / mu) ** 2)
                downs.append(r.lognormvariate(math.log(mu) - s2 / 2, math.sqrt(s2)))
            else:
                downs.append(0.0)
        seq[m] = (delays, downs)
    return proc, seq


# ---------------------------------------------------------------- decoding from a state
def earliest(inst, st, j, m, pod, nominal=True, setup_extra=0):
    prev = st.machine_last.get(m)
    t = max(st.machine_free[m], st.now)
    t += (inst.setup(m, prev, j) if prev is not None else 0) + setup_extra
    for use in (st.ret_use.get(inst.reticle(j)), st.pod_use.get(pod)):
        if use is not None:
            um, ue = use
            t = max(t, ue + (inst.transfer if um != m else 0))
    return t


def decode(inst, st, order, count=None):
    """Nominal list scheduling of `order` from state st: each job takes the
    machine/pod with the earliest completion. Returns {job: (m, pod, s, e)}."""
    s = State(st.now, dict(st.machine_free), dict(st.machine_last), dict(st.ret_use), dict(st.pod_use))
    plan = {}
    for j in order:
        best = None
        for m in inst.modes[inst.jobs[j][0]]:
            if m not in s.machine_free:
                continue
            for pod in inst.eligible_pods(j):
                t = earliest(inst, s, j, m, pod)
                e = t + inst.duration(j, m)
                if best is None or e < best[0]:
                    best = (e, m, pod, t)
        e, m, pod, t = best
        plan[j] = (m, pod, t, e)
        if count is not None:          # reticle / pod transfers this plan implies
            for use in (s.ret_use.get(inst.reticle(j)), s.pod_use.get(pod)):
                if use is not None and use[0] != m:
                    count[0] += 1
        s.machine_free[m] = e
        s.machine_last[m] = j
        s.ret_use[inst.reticle(j)] = (m, e)
        s.pod_use[pod] = (m, e)
    return plan


def plan_objective(inst, plan, now, alpha=ALPHA):
    """Paper objective re-anchored at `now` (PE horizon [now, now+h])."""
    h = H_SECONDS * SCALE
    pe = st_ = 0.0
    for j, (m, p, s, e) in plan.items():
        s0, e0 = max(s, now), e
        if e0 <= now + h:
            g = (e0 - s0) / (e - s) if e > s else 1.0
        else:
            g = max(now + h - s0, 0) / (e - s)
        pe += g * min_proc(inst, j)
        t = max(e - inst.jobs[j][2], 0) / SCALE
        st_ += t * t
    pe /= h * len(inst.machines)
    dn = d_norm(inst)
    return alpha * (1 - pe) + (1 - alpha) * st_ / (dn * dn)


# ---------------------------------------------------------------- SA re-planning (pool)
_I = None


def _init(path, cache):
    global _I
    _I = load(Path(path), Path(cache))


def _sa(args):
    st, order, seconds, seed = args
    rng = random.Random(seed)
    end = time.perf_counter() + seconds
    cur = list(order)
    cur_f = plan_objective(_I, decode(_I, st, cur), st.now)
    best, best_f = cur, cur_f
    T0 = max(1e-7, cur_f * 2e-4)
    T = T0
    n = len(cur)
    while time.perf_counter() < end and n > 1:
        c = list(cur)
        a = rng.randrange(n)
        b = min(n - 1, max(0, a + int(rng.gauss(0, max(2, n * 0.05)))))
        if rng.random() < 0.5:
            c.insert(b, c.pop(a))
        else:
            c[a], c[b] = c[b], c[a]
        f = plan_objective(_I, decode(_I, st, c), st.now)
        if f <= cur_f or rng.random() < math.exp(-(f - cur_f) / T):
            cur, cur_f = c, f
            if f < best_f:
                best, best_f = c, f
        T = max(T0 * 1e-3, T * 0.995)
    return best_f, best


def rt_objective(inst, st, order, lam, n_win):
    """Re-planning objective of 'resched-RT': the paper objective re-anchored at now,
    plus lam per implied reticle/pod transfer. Only the first n_win jobs of the list
    are decoded (rolling horizon); every later job is charged the tardiness it would
    have if it finished right after the window (min processing time), so urgent jobs
    are still pulled into the window."""
    cnt = [0]
    part = order[:n_win] if n_win else order
    plan = decode(inst, st, part, cnt)
    f = plan_objective(inst, plan, st.now)
    if n_win and len(order) > n_win:
        tend = max(v[3] for v in plan.values())
        dn = d_norm(inst)
        extra = sum((max(tend + min_proc(inst, j) - inst.jobs[j][2], 0) / SCALE) ** 2 for j in order[n_win:])
        f += (1 - ALPHA) * extra / (dn * dn)
    return f + lam * cnt[0]


def _sa_rt(args):
    st, order, seconds, seed, lam, n_win = args
    rng = random.Random(seed)
    end = time.perf_counter() + seconds
    cur = list(order)
    cur_f = rt_objective(_I, st, cur, lam, n_win)
    best, best_f = cur, cur_f
    T0 = max(1e-7, cur_f * 2e-4)
    T = T0
    n = len(cur)
    span = n if not n_win else min(n, int(1.5 * n_win))   # moves focus on the window
    while time.perf_counter() < end and n > 1:
        c = list(cur)
        a = rng.randrange(span)
        b = min(n - 1, max(0, a + int(rng.gauss(0, max(2, span * 0.05)))))
        if rng.random() < 0.5:
            c.insert(b, c.pop(a))
        else:
            c[a], c[b] = c[b], c[a]
        f = rt_objective(_I, st, c, lam, n_win)
        if f <= cur_f or rng.random() < math.exp(-(f - cur_f) / T):
            cur, cur_f = c, f
            if f < best_f:
                best, best_f = c, f
        T = max(T0 * 1e-3, T * 0.995)
    return best_f, best


RT_DEFAULT = dict(lam_k=1.0, lookahead=3, window=True, event_replan=True, keep_prev=True)


# ---------------------------------------------------------------- online choosers
def choose_online(inst, st, m, rule, layer_assign, release=None):
    cands = []
    for j in st.waiting:
        if m not in inst.modes[inst.jobs[j][0]]:
            continue
        for pod in inst.eligible_pods(j):
            cands.append((earliest(inst, st, j, m, pod), j, pod))
    if not cands:
        return None
    smin = min(c[0] for c in cands)
    ready = [c for c in cands if c[0] <= smin + 300 * SCALE]
    prev = st.machine_last.get(m)
    if rule == 'edd':
        key = lambda c: (inst.jobs[c[1]][2], c[0])
    elif rule == 'spt':
        key = lambda c: (inst.duration(c[1], m) / min_proc(inst, c[1]), c[0])
    elif rule == 'atcs':
        pbar = sum(min_proc(inst, j) for j in inst.jobs) / len(inst.jobs)
        sv = [v for v in inst.setups.values() if v > 0]
        sbar = sum(sv) / len(sv) * SCALE

        def key(c):
            t, j, pod = c
            p = inst.duration(j, m)
            ss = inst.setup(m, prev, j) if prev is not None else 0
            idx = (1 / p) * math.exp(-max(inst.jobs[j][2] - p - st.now, 0) / (2 * pbar)) * math.exp(-ss / (0.5 * sbar))
            return (-idx, t)
    elif rule == 'fifo':            # amendment 7: earliest released lot (snapshot WIP at t = 0)
        rel = release or {}
        key = lambda c: (rel.get(c[1], 0), c[0], c[1])
    elif rule == 'cr':              # amendment 7: critical ratio (due - now) / p on this machine
        key = lambda c: ((inst.jobs[c[1]][2] - st.now) / inst.duration(c[1], m), c[0], c[1])
    elif rule == 'nexperia':
        layer = layer_assign.get(m)
        loaded = inst.reticle(prev) if prev is not None else None

        def key(c):
            t, j, pod = c
            lay = inst.products[inst.jobs[j][0]][1]
            g = 0 if (lay == layer and inst.reticle(j) == loaded) else 1 if lay == layer else 2
            return (g, inst.jobs[j][2], t)
    else:
        raise ValueError(rule)
    return min(ready, key=key)


def nexperia_review(inst, st, assign, max_per_layer=2):
    layer_of = lambda j: inst.products[inst.jobs[j][0]][1]
    urgency = defaultdict(lambda: float('inf'))
    for j in st.waiting:
        urgency[layer_of(j)] = min(urgency[layer_of(j)], inst.jobs[j][2])
    assign.clear()
    count = defaultdict(int)
    for layer in sorted(urgency, key=urgency.get):
        for m in sorted(inst.machines):
            if m in assign or count[layer] >= max_per_layer:
                continue
            if any(layer_of(j) == layer and m in inst.modes[inst.jobs[j][0]] for j in st.waiting):
                assign[m] = layer
                count[layer] += 1


# ---------------------------------------------------------------- simulation loop
def simulate(inst, path, cache, policy, rep=0, horizon_s=12 * 3600, noise=None,
             interval_s=3600, budget_s=20.0, procs=16, pool=None, rt=None):
    noise = noise or DEFAULT_NOISE
    rt = dict(RT_DEFAULT, **(rt or {}))
    lam = rt['lam_k'] * ALPHA * inst.transfer / (H_SECONDS * SCALE * len(inst.machines))
    mean_p = sum(min_proc(inst, j) for j in inst.jobs) / len(inst.jobs)
    n_win = int(math.ceil(2 * interval_s * SCALE * len(inst.machines) / mean_p)) if rt['window'] else 0
    plan_free = {m: 0 for m in inst.machines}   # what the planner knows: nominal ends, expected repair
    prev_order = []
    proc_f, mseq = draws(inst, rep, noise)
    st = State(0, {m: 0 for m in inst.machines}, {m: None for m in inst.machines}, {}, {}, set(inst.jobs))
    H = horizon_s * SCALE
    done = {}
    setup_total = 0
    transfers = 0
    busy = defaultdict(int)
    k_event = defaultdict(int)
    plan_seq = {}
    layer_assign = {}
    next_review = 0
    next_plan = 0
    replans = 0
    own_pool = None
    replanning = policy in ('resched-SA', 'resched-rule', 'resched-RT')
    if policy in ('resched-SA', 'resched-RT') and pool is None:
        own_pool = ProcessPoolExecutor(max_workers=procs, initializer=_init, initargs=(str(path), str(cache)))
        pool = own_pool
    try:
        while st.waiting:
            m = min(st.machine_free, key=lambda mm: (st.machine_free[mm], mm))
            st.now = st.machine_free[m]
            if st.now >= H:
                break
            if policy == 'nexperia' and st.now >= next_review:
                nexperia_review(inst, st, layer_assign)
                next_review = st.now + 4 * 3600 * SCALE
            if replanning and st.now >= next_plan:
                order = sorted(st.waiting, key=lambda j: (inst.jobs[j][2], j))
                base = decode(inst, st, sorted(st.waiting, key=lambda j: (
                    min(inst.duration(j, mm) for mm in inst.modes[inst.jobs[j][0]]), j)))
                order = sorted(base, key=lambda j: (base[j][2], j))
                if policy == 'resched-SA':
                    rng = random.Random(rep * 100 + replans)
                    res = list(pool.map(_sa, [(st, order, budget_s, rng.randrange(10 ** 9)) for _ in range(procs)]))
                    _, best = min(res, key=lambda r: r[0])
                    planned = decode(inst, st, best)
                elif policy == 'resched-RT':
                    pst = State(st.now, {mm: plan_free[mm] for mm in st.machine_free}, dict(st.machine_last),
                                dict(st.ret_use), dict(st.pod_use))
                    seeds = [order, sorted(st.waiting, key=lambda j: (inst.jobs[j][2], j)),
                             sorted(st.waiting, key=lambda j: (inst.jobs[j][2] - min_proc(inst, j), j))]
                    if rt['keep_prev'] and prev_order:
                        kept = [j for j in prev_order if j in st.waiting]
                        seeds.append(kept + sorted(set(st.waiting) - set(kept), key=lambda j: (inst.jobs[j][2], j)))
                    rng = random.Random(rep * 100 + replans)
                    res = list(pool.map(_sa_rt, [(pst, seeds[i % len(seeds)], budget_s, rng.randrange(10 ** 9),
                                                  lam, n_win) for i in range(procs)]))
                    _, best = min(res, key=lambda r: r[0])
                    prev_order = best
                    planned = decode(inst, pst, best[:n_win] if n_win else best)
                else:          # ablation: same re-planning loop, plan = SPT list decode, no search
                    planned = base
                plan_seq = defaultdict(list)
                for j in sorted(planned, key=lambda j: planned[j][2]):
                    plan_seq[planned[j][0]].append((j, planned[j][1]))
                replans += 1
                next_plan = st.now + interval_s * SCALE
            choice = None
            if replanning:
                seq = plan_seq.get(m, [])
                while seq and seq[0][0] not in st.waiting:
                    seq.pop(0)
                if seq and policy == 'resched-RT' and rt['lookahead'] > 1:
                    # real-time repair: of the next few planned lots, start the one that can
                    # start first (a lot whose reticle/pod is still busy elsewhere waits)
                    live = [i for i, (jj, _) in enumerate(seq) if jj in st.waiting][:rt['lookahead']]
                    i = min(live, key=lambda i: (earliest(inst, st, seq[i][0], m, seq[i][1]), i))
                    j, pod = seq.pop(i)
                    choice = (earliest(inst, st, j, m, pod), j, pod)
                elif seq:
                    j, pod = seq.pop(0)
                    choice = (earliest(inst, st, j, m, pod), j, pod)
            if choice is None:
                rule = policy if policy in ('nexperia', 'atcs', 'edd', 'spt') else 'spt'
                if rule == 'nexperia' and m not in layer_assign:
                    nexperia_review(inst, st, layer_assign)
                choice = choose_online(inst, st, m, rule, layer_assign)
            if choice is None:            # nothing this machine can do any more
                st.machine_free.pop(m)
                if not st.machine_free:
                    break
                continue
            _, j, pod = choice
            k = k_event[m]
            k_event[m] += 1
            delays, downs = mseq[m]
            prev = st.machine_last.get(m)
            nominal_setup = inst.setup(m, prev, j) if prev is not None else 0
            extra = int(delays[k % len(delays)] * SCALE) if nominal_setup > 0 else 0
            start = earliest(inst, st, j, m, pod, setup_extra=extra)
            dur = int(round(inst.duration(j, m) * proc_f[j]))
            end = start + dur
            for use in (st.ret_use.get(inst.reticle(j)), st.pod_use.get(pod)):
                if use is not None and use[0] != m:
                    transfers += 1
            setup_total += nominal_setup + extra
            busy[m] += dur
            st.waiting.discard(j)
            done[j] = (m, pod, start, end)
            st.machine_last[m] = j
            st.ret_use[inst.reticle(j)] = (m, end)
            st.pod_use[pod] = (m, end)
            down = int(downs[k % len(downs)] * SCALE)
            st.machine_free[m] = end + down
            plan_free[m] = start + inst.duration(j, m) + (int(noise['down_mean_s'] * SCALE) if down else 0)
            if down and policy == 'resched-RT' and rt['event_replan']:
                next_plan = st.now          # machine down: re-plan at the next event
    finally:
        if own_pool is not None:
            own_pool.shutdown()
    fin = {j: v for j, v in done.items() if v[3] <= H}
    sq = 0.0
    for j in inst.jobs:
        c = fin[j][3] if j in fin else H
        t = max(c - inst.jobs[j][2], 0) / SCALE
        sq += t * t
    dn = d_norm(inst)
    return dict(policy=policy, rep=rep, wafers=sum(inst.jobs[j][1] for j in fin), lots=len(fin),
                on_time=sum(1 for j, v in fin.items() if v[3] <= inst.jobs[j][2]),
                ST_norm=sq / (dn * dn), setup_s=setup_total / SCALE, transfers=transfers,
                utilisation=sum(min(b, H) for b in busy.values()) / (H * len(inst.machines)),
                replans=replans)
