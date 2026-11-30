"""Reticle-aware opponents from the literature, re-implemented for the rolling simulation
(amendment 4). All three plug into sim2.simulate as policies.

1. 'prioodd'  Doleschal, Weigert, Klemmt & Lehmann (WSC 2013), Sec. 2.4 "PrioODD".
   Jobs are tried in order of priority value (equal priorities here) and operational due
   date (ODD); job j is allowed on machine m if (paper Fig. 1) its reticle is located in m,
   or the reticle is in the central storage, or the machine m_o holding the reticle has a
   workload above a bound. Assumptions (paper details we cannot reproduce):
     * no vertical dedication and no cost function / send-ahead lots in the Nexperia
       data, so the cost-benefit branches of Fig. 1 reduce to "allow";
     * a reticle is 'in storage' if it has not been used yet in the run (in the Nexperia
       data a reticle stays at the machine of its last use);
     * workload of m_o = remaining busy time + processing time on m_o of the waiting jobs
       whose reticle is on m_o, in hours; bound B (paper: 20 / 50 / 100, unit not stated)
       is chosen on dev from {2, 5, 10} h;
     * pods (not in the paper): use a pod already on m if one is eligible, else the
       eligible pod that is free earliest;
     * a job is only taken if it can start within 300 s of the earliest possible start
       on m (same 'ready' rule as every other dispatcher here).
2. 'srp'  Same paper, Sec. 3 "secondary resource planner", called every X = 20 min with no
   look-ahead (MIP20 0). With no cost function and equal priorities, stages 1-2 allocate
   every reticle that has waiting jobs to exactly one eligible machine; stage 3 (eq. 8-12)
   is solved with CP-SAT: minimise UB - K1 * sum I_k - K2 * sum l_vk D_vk subject to
   u_k + sum_v D_vk * W_vk <= UB, I_k <= sum_v D_vk, sum_k D_vk = 1, where W_vk is the
   processing time on k of reticle v's waiting jobs and l_vk = 1 if v is on k now.
   K1 = mean job processing time, K2 = transfer time + mean setup (our choice; the paper
   gives no values). Dispatching (paper Sec. 4.1): a job may only use its reticle's
   assigned machine, ODD order. Jobs whose reticle arrived after the last SRP call follow
   the PrioODD test.
3. 'twophase'  Ham & Cho, "A Practical Two-Phase Approach to Scheduling of Photolithography
   Production", IEEE TSM 2015 (doi 10.1109/TSM.2015.2451512). FULL TEXT NOT ACCESSIBLE
   (closed access); reconstructed from the published summary: phase 1 a transportation
   model assigns jobs to reticle-machine pairs at least cost, phase 2 sequences with the
   same dispatching business rules. Our reconstruction: every 20 min, an assignment of
   waiting jobs to machines (or to 'not now') with machine capacity = the next 2 h minus
   remaining busy time; cost = processing time + transfer time if the job's reticle is
   elsewhere + a 'not now' penalty growing with urgency (2 h / (slack + 1 h)); a reticle is
   assigned to at most one machine per round (jobs are assigned to reticle-machine PAIRS;
   without this, dev showed reticles shuttling between machines: 1211 lots, 23 h transfer
   wait on seed 101, so it was added before any comparison was drawn); solved
   with CP-SAT; phase 2 = ODD among the jobs assigned to the machine, then the PrioODD
   test for the rest.
"""
from __future__ import annotations

from collections import defaultdict

from ortools.sat.python import cp_model

from .core import SCALE
from .paper import min_proc
from .sim import earliest


def _pick_pod(inst, st, j, m):
    pods = inst.eligible_pods(j)
    here = [p for p in pods if st.pod_use.get(p) is not None and st.pod_use[p][0] == m]
    if here:
        return min(here, key=lambda p: earliest(inst, st, j, m, p))
    return min(pods, key=lambda p: earliest(inst, st, j, m, p))


def workload_h(inst, st, k):
    busy = max(0, st.machine_free.get(k, st.now) - st.now)
    q = sum(inst.duration(j, k) for j in st.waiting
            if k in inst.modes[inst.jobs[j][0]] and (u := st.ret_use.get(inst.reticle(j))) is not None and u[0] == k)
    return (busy + q) / SCALE / 3600


def prioodd_allows(inst, st, j, m, bound_h, cache):
    u = st.ret_use.get(inst.reticle(j))
    if u is None or u[0] == m:
        return True
    mo = u[0]
    if mo not in cache:
        cache[mo] = workload_h(inst, st, mo)
    return cache[mo] > bound_h


def choose_odd(inst, st, m, allowed, ready_only=False):
    """ODD order (due date, then job id) among jobs allowed on m that can start within 300 s
    of the earliest of them; with ready_only, only jobs that can start within 300 s of the
    machine being ready (no waiting for a reticle / pod that is busy elsewhere)."""
    cands = []
    for j in st.waiting:
        if m not in inst.modes[inst.jobs[j][0]] or not allowed(j):
            continue
        pod = _pick_pod(inst, st, j, m)
        cands.append((earliest(inst, st, j, m, pod), inst.jobs[j][2], j, pod))
    if not cands:
        return None
    smin = min(c[0] for c in cands)
    if ready_only and smin > max(st.machine_free[m], st.now) + 300 * SCALE:
        return None
    t, _, j, pod = min((c for c in cands if c[0] <= smin + 300 * SCALE), key=lambda c: (c[1], c[2]))
    return (t, j, pod)


def srp_assign(inst, st, seconds=10.0, workers=4):
    """Stage 3 of the SRP (see module doc). Returns {reticle: machine}."""
    work = defaultdict(lambda: defaultdict(int))
    elig = {}
    for j in st.waiting:
        r = inst.reticle(j)
        ms = set(inst.modes[inst.jobs[j][0]])
        elig[r] = elig[r] & ms if r in elig else ms
        for k in inst.modes[inst.jobs[j][0]]:
            work[r][k] += inst.duration(j, k)
    machines = [k for k in inst.machines if k in st.machine_free]
    if not work:
        return {}
    md = cp_model.CpModel()
    D = {}
    for r in work:
        ks = [k for k in machines if k in elig[r]] or [k for k in machines if k in work[r]]
        for k in ks:
            D[r, k] = md.new_bool_var('')
        md.add_exactly_one(D[r, k] for k in ks)
    hor = sum(max(w.values()) for w in work.values()) + max(1, max(st.machine_free.values()) - st.now)
    UB = md.new_int_var(0, hor, 'UB')
    I = {k: md.new_bool_var('') for k in machines}
    for k in machines:
        u_k = max(0, st.machine_free[k] - st.now)
        md.add(u_k + sum(D[r, kk] * work[r][kk] for (r, kk) in D if kk == k) <= UB)
        md.add(I[k] <= sum(D[r, kk] for (r, kk) in D if kk == k))
    njobs = max(1, len(st.waiting))
    K1 = int(sum(min_proc(inst, j) for j in st.waiting) / njobs)
    sv = [v for v in inst.setups.values() if v > 0]
    K2 = int(inst.transfer + sum(sv) / len(sv) * SCALE)
    keep = [D[r, k] for (r, k) in D if (u := st.ret_use.get(r)) is not None and u[0] == k]
    md.minimize(UB - K1 * sum(I.values()) - K2 * sum(keep))
    sol = cp_model.CpSolver()
    sol.parameters.max_time_in_seconds = seconds
    sol.parameters.num_workers = workers
    if sol.solve(md) not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return {}
    return {r: k for (r, k), v in D.items() if sol.value(v)}


def twophase_assign(inst, st, horizon_h=2.0, seconds=10.0, workers=4):
    """Phase 1 of the Ham & Cho reconstruction (see module doc). Returns {job: machine}."""
    machines = [k for k in inst.machines if k in st.machine_free]
    cap = {k: max(0, int(horizon_h * 3600 * SCALE) - max(0, st.machine_free[k] - st.now)) for k in machines}
    md = cp_model.CpModel()
    x = {}
    y = {}             # reticle r is on machine k for this planning round (one machine per reticle)
    terms = []
    for j in st.waiting:
        ks = [k for k in inst.modes[inst.jobs[j][0]] if k in cap]
        if not ks:
            continue
        lits = []
        u = st.ret_use.get(inst.reticle(j))
        for k in ks:
            v = md.new_bool_var('')
            x[j, k] = v
            lits.append(v)
            r = inst.reticle(j)
            if (r, k) not in y:
                y[r, k] = md.new_bool_var('')
            md.add_implication(v, y[r, k])
            cost = inst.duration(j, k) + (inst.transfer if u is not None and u[0] != k else 0)
            terms.append(v * int(cost))
        notnow = md.new_bool_var('')
        lits.append(notnow)
        slack_h = max(0.0, (inst.jobs[j][2] - st.now) / SCALE / 3600)
        pen = int(min_proc(inst, j) * 3 * 2.0 / (slack_h + 1.0)) + int(min(inst.duration(j, k) for k in ks))
        terms.append(notnow * pen)
        md.add_exactly_one(lits)
    for k in machines:
        md.add(sum(x[j, kk] * inst.duration(j, kk) for (j, kk) in x if kk == k) <= cap[k])
    by_r = {}
    for (r, k), v in y.items():
        by_r.setdefault(r, []).append(v)
    for vs in by_r.values():
        md.add_at_most_one(vs)
    md.minimize(sum(terms))
    sol = cp_model.CpSolver()
    sol.parameters.max_time_in_seconds = seconds
    sol.parameters.num_workers = workers
    if sol.solve(md) not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return {}
    return {j: k for (j, k), v in x.items() if sol.value(v)}
