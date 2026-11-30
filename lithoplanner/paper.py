"""Deenen, Nuijten & Akcay (IEEE TSM 2023) objective, schedule compaction and
machine-driven dispatching rules for the PSPRP.

Plans are {job: (machine, pod, start_tick, end_tick)}, 1 tick = 1/25 s (core.SCALE).

Paper objective (eq. 5-10, alpha = 0.5, h = 5400 s, beta = 1):
    PE_h = sum_j gamma_j * min_m o_jm / (h * |M|)
    gamma_j = 1 if et_j <= h else max(h - st_j, 0) / (et_j - st_j)
    ST = sum_j max(et_j - d_j, 0)^2                          (seconds^2)
    d_norm = d_min if d_min < 0 else beta
    F = alpha * (1 - PE_h) + (1 - alpha) * ST / d_norm^2     (minimise)
"""
from __future__ import annotations

import math
from collections import defaultdict

from .core import SCALE, validate

ALPHA = 0.5
H_SECONDS = 5400


def min_proc(inst, job):
    return min(inst.duration(job, m) for m in inst.modes[inst.jobs[job][0]])


def d_norm(inst):
    dmin = min(d for _, _, d in inst.jobs.values()) / SCALE
    return dmin if dmin < 0 else 1.0


def objective(inst, plan, alpha=ALPHA):
    """Return dict with F, PE_h, ST (s^2) and the normalised ST term."""
    h = H_SECONDS * SCALE
    pe = 0.0
    st = 0.0
    for j, (m, p, s, e) in plan.items():
        gamma = 1.0 if e <= h else max(h - s, 0) / (e - s)
        pe += gamma * min_proc(inst, j)
        t = max(e - inst.jobs[j][2], 0) / SCALE
        st += t * t
    pe /= h * len(inst.machines)
    dn = d_norm(inst)
    st_norm = st / (dn * dn)
    return dict(F=alpha * (1 - pe) + (1 - alpha) * st_norm, PE_h=pe, ST=st, ST_norm=st_norm,
                F_ST=st_norm, F_PE=1 - pe)


def score(inst, plan, kind='combined'):
    o = objective(inst, plan)
    return {'combined': o['F'], 'st': o['ST_norm'], 'pe': 1 - o['PE_h']}[kind]


def sequences(plan, inst):
    """Machine, reticle and pod sequences ordered by start time."""
    mach, ret, pod = defaultdict(list), defaultdict(list), defaultdict(list)
    for j, (m, p, s, e) in plan.items():
        mach[m].append(j)
        ret[inst.reticle(j)].append(j)
        pod[p].append(j)
    key = lambda j: (plan[j][2], j)
    for d in (mach, ret, pod):
        for v in d.values():
            v.sort(key=key)
    return mach, ret, pod


def compact(inst, plan):
    """Left-shift every job as far as its machine/reticle/pod predecessors allow,
    keeping all sequences and assignments. For regular objectives (both PE_h and
    ST are regular) this never makes the schedule worse."""
    mach, ret, pod = sequences(plan, inst)
    preds = defaultdict(list)   # job -> [(pred, lag_kind)]
    for m, seq in mach.items():
        for a, b in zip(seq, seq[1:]):
            preds[b].append((a, 'setup', m))
    for d in (ret, pod):
        for seq in d.values():
            for a, b in zip(seq, seq[1:]):
                preds[b].append((a, 'transfer', None))
    order = sorted(plan, key=lambda j: (plan[j][2], j))
    new = {}
    for j in order:
        m, p, s, e = plan[j]
        start = 0
        for a, kind, mm in preds[j]:
            ea = new[a][3]
            if kind == 'setup':
                start = max(start, ea + inst.setup(mm, a, j))
            else:
                start = max(start, ea + (inst.transfer if new[a][0] != m else 0))
        new[j] = (m, p, start, start + inst.duration(j, m))
    validate(inst, new)
    return new


# ----------------------------------------------------------------- dispatching
def dispatch_rule(inst, rule='atcs', k1=2.0, k2=0.5, alpha=ALPHA, tol_s=300):
    """Machine-driven list scheduling, the way fab dispatchers work: whenever a
    machine becomes free, it picks one waiting job (and the best pod for it).

    rules: 'edd', 'spt' (fastest relative processing), 'setup' (minimum setup,
    EDD tie-break), 'atcs' (Lee & Pinedo apparent tardiness cost with setups),
    'sq' (largest current squared-tardiness growth first).
    """
    tol = tol_s * SCALE   # jobs that can start within tol of the earliest option are 'waiting'
    jobs = set(inst.jobs)
    free_at = {m: 0 for m in inst.machines}
    last_on = {m: None for m in inst.machines}
    ret_last, pod_last = {}, {}
    plan = {}
    elig = {m: set() for m in inst.machines}
    for j in jobs:
        for m in inst.modes[inst.jobs[j][0]]:
            elig[m].add(j)
    pbar = sum(min_proc(inst, j) for j in jobs) / len(jobs)
    setups = [v for v in inst.setups.values() if v > 0]
    sbar = (sum(setups) / len(setups) * SCALE) if setups else 1.0

    def start_for(j, m, pod):
        prev = last_on[m]
        t = free_at[m] + (inst.setup(m, prev, j) if prev is not None else 0)
        for q in (ret_last.get(inst.reticle(j)), pod_last.get(pod)):
            if q is not None:
                qm, _, _, qe = plan[q]
                t = max(t, qe + (inst.transfer if qm != m else 0))
        return t

    while jobs:
        live = [m for m in free_at if elig[m] & jobs]
        m = min(live, key=lambda mm: (free_at[mm], mm))
        t_now = free_at[m]
        prev = last_on[m]
        best = None
        opts = []
        for j in elig[m] & jobs:
            for pod in inst.eligible_pods(j):
                opts.append((start_for(j, m, pod), j, pod))
        s_min = min(o[0] for o in opts)
        ready = {(j, pod) for st_, j, pod in opts if st_ <= s_min + tol}
        for j in {j for j, _ in ready}:
            d = inst.jobs[j][2]
            p = inst.duration(j, m)
            s_setup = inst.setup(m, prev, j) if prev is not None else 0
            for pod in inst.eligible_pods(j):
                if (j, pod) not in ready:
                    continue
                st = start_for(j, m, pod)
                if rule == 'edd':
                    key = (d, st)
                elif rule == 'spt':
                    key = (p / min_proc(inst, j), st, d)
                elif rule == 'setup':
                    key = (s_setup, d, st)
                elif rule == 'atcs':
                    slack = max(d - p - t_now, 0)
                    idx = (1.0 / p) * math.exp(-slack / (k1 * pbar)) * math.exp(-s_setup / (k2 * sbar))
                    key = (-idx, st)
                elif rule == 'sq':   # marginal squared-tardiness rate (WSPT analogue)
                    key = (-max(st + p - d, 0) / p, d, st)
                else:
                    raise ValueError(rule)
                if best is None or key < best[0]:
                    best = (key, j, pod, st)
        _, j, pod, st = best
        e = st + inst.duration(j, m)
        plan[j] = (m, pod, st, e)
        free_at[m] = e
        last_on[m] = j
        ret_last[inst.reticle(j)] = j
        pod_last[pod] = j
        jobs.remove(j)
    validate(inst, plan)
    return plan


def lower_bound(inst, alpha=ALPHA):
    """Valid lower bound on F (corrected).

    Relaxation: |M| identical machines, p_j = min_m o_jm, no setups, reticles, pods
    or transfers (dropping constraints and shortening jobs never delays a job).
    For ANY schedule, the k-th smallest completion time C_[k] satisfies
        C_[k] >= sum of the k smallest p  / |M|   (their work is done by then)
        C_[k] >= k-th smallest p                   (k distinct jobs: one is that long)
    so C_[k] >= c_k := max of the two. (An earlier version used SPT list-schedule
    completions as c_k; that is NOT valid on parallel machines -- counter-example
    p = 2, 2, 3 on two machines, due 3: SPT gives completions 2, 2, 5, a feasible
    schedule gives 2, 3, 4.) Each job's cost max(C - d, 0)^2 is non-decreasing in C,
    so giving the job of rank k slot c_k costs no more than the schedule, and the
    min-cost assignment of jobs to slots is a lower bound on ST. PE_h <= 1.
    """
    import numpy as np
    from scipy.optimize import linear_sum_assignment
    jobs = list(inst.jobs)
    p = np.array(sorted(min_proc(inst, j) for j in jobs), dtype=float)
    M = len(inst.machines)
    slots = np.maximum(np.cumsum(p) / M, p)
    due = np.array([inst.jobs[j][2] for j in jobs], dtype=float)
    cost = (np.maximum(slots[None, :] - due[:, None], 0) / SCALE) ** 2
    r, c = linear_sum_assignment(cost)
    st_lb = float(cost[r, c].sum())
    st_triv = sum((max(min_proc(inst, j) - inst.jobs[j][2], 0) / SCALE) ** 2 for j in jobs)
    st_lb = max(st_lb, st_triv)
    dn = d_norm(inst)
    return dict(F_lb=alpha * (1 - 1.0) + (1 - alpha) * st_lb / (dn * dn), ST_lb=st_lb,
                ST_trivial=st_triv)


def dispatch_nexperia(inst, reassign_s=4 * 3600, max_per_layer=2, tol_s=300):
    """Replica of Nexperia's current production control as published in Deenen,
    Adriaensen & Fowler (WSC 2022, Sec. 2.3), limited to what a static snapshot has:

      * every 4 h each machine is assigned one layer type, each layer to at most two
        machines (to prevent reticle conflicts); layers further behind (most overdue
        work) are served first. (The daily WIP-balance production targets need
        fab-wide WIP that the snapshot does not contain; overdue work stands in.)
      * when a machine becomes idle it takes, in this order: lots of its layer using
        the reticle already loaded, then other lots of its layer; earliest due date
        first within each group. (No hot lots in the data.)
      * if its layer queue is empty the machine is given another layer at once.
    Pods: the first free compatible pod. Exact resource rules via the same start_for
    logic as dispatch_rule.
    """
    tol = tol_s * SCALE
    period = reassign_s * SCALE
    jobs = set(inst.jobs)
    layer_of = {j: inst.products[inst.jobs[j][0]][1] for j in jobs}
    elig = {m: {j for j in jobs if m in inst.modes[inst.jobs[j][0]]} for m in inst.machines}
    free_at = {m: 0 for m in inst.machines}
    last_on = {m: None for m in inst.machines}
    ret_last, pod_last, plan = {}, {}, {}
    assign = {}
    next_review = 0

    def start_for(j, m, pod):
        prev = last_on[m]
        t = free_at[m] + (inst.setup(m, prev, j) if prev is not None else 0)
        for q in (ret_last.get(inst.reticle(j)), pod_last.get(pod)):
            if q is not None:
                qm, _, _, qe = plan[q]
                t = max(t, qe + (inst.transfer if qm != m else 0))
        return t

    def urgency(layer):
        ds = [inst.jobs[j][2] for j in jobs if layer_of[j] == layer]
        return min(ds) if ds else float('inf')

    def review(now):
        assign.clear()
        layers = sorted({layer_of[j] for j in jobs}, key=urgency)
        count = defaultdict(int)
        for layer in layers:
            for m in sorted(inst.machines, key=lambda mm: free_at.get(mm, 0)):
                if m in assign or count[layer] >= max_per_layer:
                    continue
                if any(layer_of[j] == layer for j in elig[m] & jobs):
                    assign[m] = layer
                    count[layer] += 1

    def give_new_layer(m):
        count = defaultdict(int)
        for mm, l in assign.items():
            if mm != m:
                count[l] += 1
        options = sorted({layer_of[j] for j in elig[m] & jobs}, key=urgency)
        pick = next((l for l in options if count[l] < max_per_layer), options[0] if options else None)
        assign[m] = pick

    while jobs:
        live = [m for m in free_at if elig[m] & jobs]
        m = min(live, key=lambda mm: (free_at[mm], mm))
        now = free_at[m]
        if now >= next_review:
            review(now)
            next_review = now + period
        if m not in assign or not any(layer_of[j] == assign[m] for j in elig[m] & jobs):
            give_new_layer(m)
        layer = assign[m]
        loaded = inst.reticle(last_on[m]) if last_on[m] is not None else None
        opts = []
        for j in elig[m] & jobs:
            for pod in inst.eligible_pods(j):
                opts.append((start_for(j, m, pod), j, pod))
        s_min = min(o[0] for o in opts)
        ready = [o for o in opts if o[0] <= s_min + tol]

        def key(o):
            st_, j, pod = o
            group = 0 if (layer_of[j] == layer and inst.reticle(j) == loaded) else \
                1 if layer_of[j] == layer else 2
            return (group, inst.jobs[j][2], st_, pod)
        st_, j, pod = min(ready, key=key)
        e = st_ + inst.duration(j, m)
        plan[j] = (m, pod, st_, e)
        free_at[m] = e
        last_on[m] = j
        ret_last[inst.reticle(j)] = j
        pod_last[pod] = j
        jobs.remove(j)
    validate(inst, plan)
    return plan
