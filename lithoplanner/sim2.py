"""Rolling multi-day execution with continuous lot arrivals (amendment 3).

Start state: the real snapshot WIP (all lots released at t = 0). New lots then arrive
as a Poisson stream; each new lot copies the (product, wafers) of a uniformly drawn
snapshot lot, so the product / reticle / machine-eligibility mix is the real one. Its
due date is arrival + U(due_min_h, due_max_h) hours. The arrival rate is set so the
offered work (mean processing time over a lot's eligible machines) is `rho` of the
area's machine time. Processing noise, operator-delayed setups and machine downs as in
sim.py. All of these distributions are ASSUMPTIONS (no MES data is public).

Common random numbers: for a given (instance, seed) every policy sees the same arrival
stream, the same per-lot processing factors and the same per-machine delay / down
sequences.

What a re-planner is told (realistic information): running lots end at their NOMINAL
time, a machine that went down is back after the MEAN repair time; realised values are
only seen when they happen.

Policies
  nexperia, atcs, spt, edd   real-time dispatching (no plan)
  resched-SA                 every interval: SA (16 chains) on the paper objective,
                             full list decode; machines follow the plan
  resched-GA                 same loop with the steady-state GA of metaheur.py
  resched-RT                 ours: same loop and budget, plus (i) objective = PE + tardiness
                             + lam * transfers, lam = cost of c minutes of machine time per
                             transfer; (ii) rolling window decode; (iii) warm start from the
                             previous plan + EDD / slack seeds; (iv) real-time repair: a free
                             machine starts the earliest-startable of its next K planned lots
  All re-planning policies re-plan every `interval_s` and right after a machine down, with
  the same wall budget, and fall back to `fallback` when a machine's plan runs out.

KPIs over the horizon (8 h shifts): lots and wafers completed per shift, tardy lots
(completed late, or unfinished and past due at the end), wafer-weighted tardiness in
wafer-hours, transfers, machine wait caused by transfers, setup hours.
"""
from __future__ import annotations

import math
import random
import time
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from .core import SCALE, load
from .paper import ALPHA, H_SECONDS, d_norm, min_proc
from .sim import DEFAULT_NOISE, State, choose_online, decode, earliest, nexperia_review, plan_objective

ARRIVAL = dict(rho=0.85, due_min_h=8.0, due_max_h=24.0)
NEW_ID = 1_000_000


def arrivals(inst, seed, days, spec=None):
    """[(release_tick, job_id, (product, wafers, due_tick))] for one scenario."""
    spec = dict(ARRIVAL, **(spec or {}))
    rng = random.Random(9_000_011 * seed + 3)
    tmpl = [inst.jobs[j][:2] for j in sorted(inst.jobs) if j < NEW_ID]
    mean_work = sum(sum(inst.modes[p].values()) / len(inst.modes[p]) * q for p, q in tmpl) / len(tmpl)
    rate = spec['rho'] * len(inst.machines) / mean_work          # lots per tick
    out, t, k = [], 0.0, 0
    H = int(days * 24 * 3600 * SCALE)
    while True:
        t += rng.expovariate(rate)
        if t >= H:
            break
        p, q = tmpl[rng.randrange(len(tmpl))]
        due = int(t + rng.uniform(spec['due_min_h'], spec['due_max_h']) * 3600 * SCALE)
        out.append((int(t), NEW_ID + k, (p, q, due)))
        k += 1
    return out


def lot_draws(inst, seed, noise, ids):
    rng = random.Random(1_000_003 * seed + 17)
    proc = {}
    for j in sorted(ids):
        f = math.exp(rng.gauss(0, noise['cv_p']))
        if rng.random() < noise['p_hiccup']:
            f *= 1 + rng.uniform(0.2, 1.0)
        proc[j] = f
    seq = {}
    for m in inst.machines:
        r = random.Random(7919 * seed + 31 * m + 5)
        delays, downs = [], []
        for _ in range(20000):
            delays.append(r.expovariate(1 / noise['delay_s']) if r.random() < noise['p_delay'] else 0.0)
            if r.random() < noise['p_down']:
                mu = noise['down_mean_s']
                s2 = math.log(2.0)
                downs.append(r.lognormvariate(math.log(mu) - s2 / 2, math.sqrt(s2)))
            else:
                downs.append(0.0)
        seq[m] = (delays, downs)
    return proc, seq


# ---------------------------------------------------------------- worker pool
_I = None


def _init(path, cache, extra):
    global _I
    _I = load(Path(path), Path(cache))
    _I.jobs.update(extra)


def pe_and_tard(inst, plan, now):
    h = H_SECONDS * SCALE
    pe = 0.0
    for j, (m, p, s, e) in plan.items():
        s0 = max(s, now)
        g = (e - s0) / (e - s) if e <= now + h else max(now + h - s0, 0) / (e - s)
        pe += g * min_proc(inst, j)
    return pe / (h * len(inst.machines))


def next_users(inst, order, L, now):
    """For position i: the lots within the next L positions that need the same reticle,
    and those of the same layer (pod candidates), each with an urgency weight
    w = wafers / 25 * (3 if due within 4 h of now else 1)."""
    urgent = now + 4 * 3600 * SCALE
    w = [inst.jobs[j][1] / 25 * (3.0 if inst.jobs[j][2] < urgent else 1.0) for j in order]
    ret = [inst.reticle(j) for j in order]
    lay = [inst.products[inst.jobs[j][0]][1] for j in order]
    nr, nl = [], []
    for i in range(len(order)):
        a, b = [], []
        for k in range(i + 1, min(len(order), i + 1 + L)):
            if ret[k] == ret[i]:
                a.append((order[k], w[k]))
            if lay[k] == lay[i]:
                b.append((order[k], w[k]))
        nr.append(a)
        nl.append(b)
    return nr, nl


def decode_rt(inst, st, order, pen, count=None, kappa=0.0, dyn=0.0, L=40, wait_w=0.0):
    """List decode like sim.decode, but a machine/pod choice that moves the reticle or
    pod to another machine is charged `pen` extra ticks when choosing, and a slower than
    fastest machine kappa * (extra processing ticks) (the real start time is unchanged).
    pen = kappa = 0 reproduces sim.decode.
    dyn > 0 adds the expected-wait opportunity cost of a move: lots among the next L of
    the list that need the same reticle (or a pod of the same layer, divided by the
    number of such pods) and can run on the machine the resource leaves but NOT on the
    machine it goes to, must wait for a transfer back: cost = dyn * transfer * sum w.
    count[1] accumulates that cost (ticks of machine time)."""
    if dyn:
        nr, nl = next_users(inst, order, L, st.now)
        npods = defaultdict(int)
        for name in inst.pods.values():
            npods[name] += 1
    s = State(st.now, dict(st.machine_free), dict(st.machine_last), dict(st.ret_use), dict(st.pod_use))
    plan = {}
    for i, j in enumerate(order):
        best = None
        r = inst.reticle(j)
        pmin = min_proc(inst, j)
        layer = inst.products[inst.jobs[j][0]][1]
        for m in inst.modes[inst.jobs[j][0]]:
            if m not in s.machine_free:
                continue
            for pod in inst.eligible_pods(j):
                t = earliest(inst, s, j, m, pod)
                e = t + inst.duration(j, m)
                moves = sum(1 for u in (s.ret_use.get(r), s.pod_use.get(pod)) if u is not None and u[0] != m)
                loss = 0.0
                if dyn and moves:
                    ru, pu = s.ret_use.get(r), s.pod_use.get(pod)
                    if ru is not None and ru[0] != m:
                        um = ru[0]
                        loss += sum(wk for k, wk in nr[i]
                                    if um in inst.modes[inst.jobs[k][0]] and m not in inst.modes[inst.jobs[k][0]])
                    if pu is not None and pu[0] != m:
                        um = pu[0]
                        loss += sum(wk for k, wk in nl[i]
                                    if um in inst.modes[inst.jobs[k][0]] and m not in inst.modes[inst.jobs[k][0]]
                                    ) / npods[layer]
                    loss *= dyn * inst.transfer
                if wait_w and moves:
                    # machine idle caused only by the transfer (a tight hand-off from another machine)
                    tn = max(s.machine_free[m], s.now) + (inst.setup(m, s.machine_last.get(m), j)
                                                         if s.machine_last.get(m) is not None else 0)
                    for u in (s.ret_use.get(r), s.pod_use.get(pod)):
                        if u is not None:
                            tn = max(tn, u[1])
                    loss += wait_w * (t - tn)
                key = e + pen * moves + kappa * (inst.duration(j, m) - pmin) + loss
                if best is None or key < best[0]:
                    best = (key, m, pod, t, e, moves, loss)
        _, m, pod, t, e, moves, loss = best
        plan[j] = (m, pod, t, e)
        if count is not None:
            count[0] += moves
            if len(count) > 1:
                count[1] += loss
        s.machine_free[m] = e
        s.machine_last[m] = j
        s.ret_use[r] = (m, e)
        s.pod_use[pod] = (m, e)
    return plan


def batched_order(inst, waiting):
    """Reticle-aware seed: lots grouped by reticle, groups by earliest due date, EDD inside."""
    grp = defaultdict(list)
    for j in waiting:
        grp[inst.reticle(j)].append(j)
    out = []
    for r in sorted(grp, key=lambda r: min(inst.jobs[j][2] for j in grp[r])):
        out += sorted(grp[r], key=lambda j: (inst.jobs[j][2], j))
    return out


def rt_cost(inst, st, order, opt):
    """ALPHA (1 - PE_h) + (1 - ALPHA) * tardiness term + lam * transfers.
    Tardiness term 'sq' = paper sum T^2 / d_norm^2; 'lin' = wafer-weighted tardiness
    plus a tardy-lot count, both normalised by the waiting volume."""
    n_win, lam, mode = opt['n_win'], opt['lam'], opt['tard']
    cnt = [0, 0.0]
    part = order[:n_win] if n_win else order
    plan = decode_rt(inst, st, part, opt['pen'], cnt, opt['kappa'], opt['dyn'], wait_w=opt.get('wait_w', 0.0))
    pe = pe_and_tard(inst, plan, st.now)
    tend = max(v[3] for v in plan.values())
    ends = {j: v[3] for j, v in plan.items()}
    for j in order[len(part):]:
        ends[j] = tend + min_proc(inst, j)
    if mode == 'sq':
        dn = d_norm(inst)
        tard = sum((max(e - inst.jobs[j][2], 0) / SCALE) ** 2 for j, e in ends.items()) / (dn * dn)
    else:
        wsum = sum(inst.jobs[j][1] for j in ends) or 1
        wt = sum(inst.jobs[j][1] * max(e - inst.jobs[j][2], 0) for j, e in ends.items()) / (SCALE * 3600)
        late = sum(1 for j, e in ends.items() if e > inst.jobs[j][2])
        tard = wt / wsum + opt.get('late_w', 1.0) * late / len(ends)
    cost = (ALPHA * (1 - pe) + (1 - ALPHA) * tard + lam * cnt[0]
            + ALPHA * cnt[1] / (H_SECONDS * SCALE * len(inst.machines)))
    if opt.get('tr_cap') is not None:
        # epsilon-constraint: moves above tr_cap per planned lot cost 60 min of machine time each
        excess = max(0.0, cnt[0] - opt['tr_cap'] * len(part))
        cost += excess * 60 * 60 * SCALE * ALPHA / (H_SECONDS * SCALE * len(inst.machines))
    return cost


def plan_cost(inst, st, plan, rest, opt, c_eval):
    """Cost of an explicit plan (+ list-decoded rest charged as in rt_cost), with moves
    counted by replaying the plan; used to compare the SA plan with its CP repair."""
    order = sorted(plan, key=lambda j: (plan[j][2], j))
    cur_r, cur_p = {r: u[0] for r, u in st.ret_use.items()}, {q: u[0] for q, u in st.pod_use.items()}
    moves = 0
    for j in order:
        m, q = plan[j][0], plan[j][1]
        r = inst.reticle(j)
        moves += (r in cur_r and cur_r[r] != m) + (q in cur_p and cur_p[q] != m)
        cur_r[r], cur_p[q] = m, m
    pe = pe_and_tard(inst, plan, st.now)
    tend = max(v[3] for v in plan.values())
    ends = {j: v[3] for j, v in plan.items()}
    for j in rest:
        ends[j] = tend + min_proc(inst, j)
    wsum = sum(inst.jobs[j][1] for j in ends) or 1
    wt = sum(inst.jobs[j][1] * max(e - inst.jobs[j][2], 0) for j, e in ends.items()) / (SCALE * 3600)
    late = sum(1 for j, e in ends.items() if e > inst.jobs[j][2])
    lam = c_eval * 60 * SCALE * ALPHA / (H_SECONDS * SCALE * len(inst.machines))
    return ALPHA * (1 - pe) + (1 - ALPHA) * (wt / wsum + late / len(ends)) + lam * moves


def _cp(args):
    from .cprepair import solve_head
    st, head, seconds, c_min, kappa, hint, seed, wsum = args
    try:
        return solve_head(_I, st, head, seconds=seconds, workers=4, c_min=c_min, kappa=kappa, hint=hint,
                          seed=seed, wsum=wsum)
    except Exception as ex:          # never let a repair failure stop the shop
        return None


def _move(cur, rng, span):
    c = list(cur)
    n = len(c)
    a = rng.randrange(span)
    b = min(n - 1, max(0, a + int(rng.gauss(0, max(2, span * 0.05)))))
    if rng.random() < 0.5:
        c.insert(b, c.pop(a))
    else:
        c[a], c[b] = c[b], c[a]
    return c


def _sa(args):
    st, order, seconds, seed, opt = args
    rng = random.Random(seed)
    end = time.perf_counter() + seconds
    if opt is None:
        f_of = lambda o: plan_objective(_I, decode(_I, st, o), st.now)
        span = len(order)
    else:
        f_of = lambda o: rt_cost(_I, st, o, opt)
        span = len(order) if not opt['n_win'] else min(len(order), int(1.5 * opt['n_win']))
    cur = list(order)
    cur_f = f_of(cur)
    best, best_f = cur, cur_f
    T0 = max(1e-7, cur_f * 2e-4)
    T = T0
    while time.perf_counter() < end and len(cur) > 1:
        c = _move(cur, rng, span)
        f = f_of(c)
        if f <= cur_f or rng.random() < math.exp(-(f - cur_f) / T):
            cur, cur_f = c, f
            if f < best_f:
                best, best_f = c, f
        T = max(T0 * 1e-3, T * 0.995)
    return best_f, best


def _ox(p1, p2, rng):
    n = len(p1)
    a, b = sorted(rng.sample(range(n), 2))
    mid = p1[a:b]
    s = set(mid)
    rest = [g for g in p2 if g not in s]
    return rest[:a] + mid + rest[a:]


def _ga(args):
    st, order, seconds, seed, pop_size = args
    rng = random.Random(seed)
    end = time.perf_counter() + seconds
    f_of = lambda o: plan_objective(_I, decode(_I, st, o), st.now)
    n = len(order)
    if n < 3:
        return f_of(order), order
    pop = [list(order)] + [_move(_move(order, rng, n), rng, n) for _ in range(pop_size - 1)]
    fit = [f_of(p) for p in pop]
    while time.perf_counter() < end:
        def pick():
            i, j = rng.randrange(pop_size), rng.randrange(pop_size)
            return pop[i] if fit[i] < fit[j] else pop[j]
        child = _ox(pick(), pick(), rng)
        if rng.random() < 0.7:
            child = _move(child, rng, n)
        f = f_of(child)
        worst = max(range(pop_size), key=fit.__getitem__)
        if f < fit[worst]:
            pop[worst], fit[worst] = child, f
    i = min(range(pop_size), key=fit.__getitem__)
    return fit[i], pop[i]


_ATCS_CACHE = {}


def choose_atcsr(inst, st, m, k=1.0, kw=0.0, allowed=None, eff_g=0.0):
    """ATCS-R: the ATCS rule of sim.choose_online (same candidates, same 'ready within
    300 s' set, K1 = 2, K2 = 0.5) with the index multiplied by
        exp(-k  * moves * transfer / pbar)     moves = reticle/pod transfers this choice needs
        exp(-kw * hand-off wait / pbar)        machine idle caused only by the transfer
    k = kw = 0 is exactly ATCS (test_sim2.py). allowed(j) -> bool restricts the candidates."""
    key_c = id(inst)
    if key_c not in _ATCS_CACHE:
        sv = [v for v in inst.setups.values() if v > 0]
        _ATCS_CACHE[key_c] = (sum(sv) / len(sv) * SCALE, len(inst.jobs), None)
    sbar, _, _ = _ATCS_CACHE[key_c]
    pbar = sum(min_proc(inst, j) for j in inst.jobs) / len(inst.jobs)
    cands = []
    for j in st.waiting:
        if m not in inst.modes[inst.jobs[j][0]]:
            continue
        for pod in inst.eligible_pods(j):
            if allowed is None or allowed(j, pod):
                cands.append((earliest(inst, st, j, m, pod), j, pod))
    if not cands:
        return None
    smin = min(c[0] for c in cands)
    ready = [c for c in cands if c[0] <= smin + 300 * SCALE]
    prev = st.machine_last.get(m)

    def key(c):
        t, j, pod = c
        p = inst.duration(j, m)
        ss = inst.setup(m, prev, j) if prev is not None else 0
        idx = (1 / p) * math.exp(-max(inst.jobs[j][2] - p - st.now, 0) / (2 * pbar)) * math.exp(-ss / (0.5 * sbar))
        if eff_g:
            # machine efficiency (what SPT exploits): fastest processing time / time on this machine
            idx *= (min_proc(inst, j) / p) ** eff_g
        if k or kw:
            uses = [u for u in (st.ret_use.get(inst.reticle(j)), st.pod_use.get(pod)) if u is not None]
            moves = sum(1 for u in uses if u[0] != m)
            if moves:
                tn = max([max(st.machine_free[m], st.now) + ss] + [u[1] for u in uses])
                idx *= math.exp(-k * moves * inst.transfer / pbar) * math.exp(-kw * max(0, t - tn) / pbar)
        return (-idx, t)
    return min(ready, key=key)


def choose_gp(inst, st, m, f, release, allowed=None, overdue_first=False, smooth_w=None, smooth_s0=0.1):
    """GP rule: highest f(features) among the lots allowed on m that can start within 300 s
    (features documented in gp.py)."""
    cands = []
    cong = defaultdict(int)
    for j in st.waiting:
        cong[inst.reticle(j)] += 1
    for j in st.waiting:
        if m not in inst.modes[inst.jobs[j][0]]:
            continue
        for pod in inst.eligible_pods(j):
            if allowed is None or allowed(j, pod):
                cands.append((earliest(inst, st, j, m, pod), j, pod))
    if not cands:
        return None
    smin = min(c[0] for c in cands)
    prev = st.machine_last.get(m)
    hr = 3600 * SCALE
    best, best_k = None, None
    for t, j, pod in cands:
        if t > smin + 300 * SCALE:
            continue
        p = inst.duration(j, m)
        ss = inst.setup(m, prev, j) if prev is not None else 0
        uses = [u for u in (st.ret_use.get(inst.reticle(j)), st.pod_use.get(pod)) if u is not None]
        moves = sum(1 for u in uses if u[0] != m)
        tn = max([max(st.machine_free[m], st.now) + ss] + [u[1] for u in uses])
        slack = (inst.jobs[j][2] - st.now - p) / hr
        if smooth_w is not None and slack <= 0:
            slack = smooth_s0   # F3c: 0.1 h (most urgent); F3d: an ordinary value (mid-queue), no 1/SLACK pathology
        try:
            v = float(f(P=p / hr, EFF=min_proc(inst, j) / p, SLACK=slack,
                        SETUP=ss / hr, MOVES=moves, HAND=max(0, t - tn) / hr,
                        WAIT=(st.now - release.get(j, 0)) / hr, CONG=cong[inst.reticle(j)],
                        CR=(inst.jobs[j][2] - st.now) / p))
        except (OverflowError, ValueError, ZeroDivisionError):
            v = -1e18
        if v != v:                                  # NaN
            v = -1e18
        if smooth_w is not None and (inst.jobs[j][2] - st.now - p) <= 0:
            v += smooth_w * max(0, st.now - inst.jobs[j][2]) / hr      # F3c: moves forward smoothly with lateness
        if overdue_first:
            # GP v3 (amendment 5): fixed layer - overdue lots first, the more overdue the earlier;
            # the evolved tree only orders the lots that are not overdue
            late = st.now - inst.jobs[j][2]
            v = 1e12 + late if late > 0 else max(-1e9, min(1e9, v))
        k = (v, -t)
        if best_k is None or k > best_k:
            best, best_k = (t, j, pod), k
    return best


def choose_rtd(inst, st, m, allowed=None, hot_h=2.0, cr_tier=False):
    """F5 (amendment 5), fab RTD-style tiered dispatching among the lots allowed on m that can
    start within 300 s:
      tier 1  hot lots: overdue by more than hot_h hours -> most overdue first
      tier 2  lots whose reticle and pod are already on m (no transfer) -> smallest critical ratio
      tier 3  the rest -> smallest critical ratio
    critical ratio = (due - now) / processing time on m (Lu & Kumar style CR; negative = late).
    cr_tier (F5b): an extra tier between 1 and 2 for lots behind schedule (CR < 1), smallest CR first."""
    cands = []
    for j in st.waiting:
        if m not in inst.modes[inst.jobs[j][0]]:
            continue
        for pod in inst.eligible_pods(j):
            if allowed is None or allowed(j, pod):
                cands.append((earliest(inst, st, j, m, pod), j, pod))
    if not cands:
        return None
    smin = min(c[0] for c in cands)
    hot = hot_h * 3600 * SCALE

    def key(c):
        t, j, pod = c
        due = inst.jobs[j][2]
        late = st.now - due
        if late > hot:
            return (0, -late, t)
        uses = (st.ret_use.get(inst.reticle(j)), st.pod_use.get(pod))
        moves = sum(1 for u in uses if u is not None and u[0] != m)
        cr = (due - st.now) / inst.duration(j, m)
        if cr_tier and cr < 1:
            return (0.5, cr, t)
        return (1 if moves == 0 else 2, cr, t)
    return min((c for c in cands if c[0] <= smin + 300 * SCALE), key=key)


RT_DEFAULT = dict(c_min=5.0, tard='lin', lookahead=3, window=True, keep_prev=True, aware=True, batch_seed=True,
                  kappa=2.0, dyn=0.0, gain_gate=0.0, cp=0.0, head_min=45.0, head_max=30,
                  tr_cap=None, atcs_seed=False, late_w=1.0, wait_w=0.0, fallback=None, selector=None,
                  gp_expr=None, bound_h=5.0, lit_interval_min=20.0, hot_h=2.0, gp_overdue_first=False, cr_tier=False, gp_smooth_w=None, gp_smooth_s0=0.1,
                  k_tr=1.0, k_wait=0.0, exec='plan', hard=False, wait_off_min=10.0,
                  stay=False, urgent_h=0.0, urgent_idle_only=False, eff_g=0.0, load_release_h=0.0)


def make_pool(path, cache, extra, procs=16):
    return ProcessPoolExecutor(max_workers=procs, initializer=_init, initargs=(str(path), str(cache), extra))


def simulate(inst, policy, seed, days=2, noise=None, interval_s=7200, budget_s=10.0, procs=16, pool=None,
             rt=None, fallback='spt', arrival_spec=None, arr=None):
    """inst.jobs must already contain the arrival lots of `arr` (see run_sim2.py)."""
    noise = noise or DEFAULT_NOISE
    rt = dict(RT_DEFAULT, **(rt or {}))
    arr = arr if arr is not None else arrivals(inst, seed, days, arrival_spec)
    snapshot = [j for j in inst.jobs if j < NEW_ID]
    all_ids = snapshot + [a[1] for a in arr]
    proc_f, mseq = lot_draws(inst, seed, noise, all_ids)
    release = {a[1]: a[0] for a in arr}
    pending = sorted(arr)                       # not yet released
    H = int(days * 24 * 3600 * SCALE)
    st = State(0, {m: 0 for m in inst.machines}, {m: None for m in inst.machines}, {}, {}, set(snapshot))
    plan_free = {m: 0 for m in inst.machines}
    mean_p = sum(min_proc(inst, j) for j in snapshot) / len(snapshot)

    def make_opt(rt):
        return dict(lam=rt['c_min'] * 60 * SCALE * ALPHA / (H_SECONDS * SCALE * len(inst.machines)),
                    n_win=int(math.ceil(2 * 3600 * SCALE * len(inst.machines) / mean_p)) if rt['window'] else 0,
                    tard=rt['tard'], kappa=rt['kappa'], dyn=rt['dyn'], tr_cap=rt['tr_cap'], late_w=rt['late_w'],
                    wait_w=rt['wait_w'], pen=int(rt['c_min'] * 60 * SCALE) if rt['aware'] else 0)

    opt = make_opt(rt)
    base_rt = rt
    sel = None
    if policy == 'resched-RT' and rt['selector']:
        from . import rlsel
        sel = rlsel.Selector(rt['selector'])
        lot_min = rlsel.mean_lot_minutes(inst)
    dec = dict(t=0, tr=0, wait=0, x=None, a=None, last={}, next=0)
    arm_use = defaultdict(int)

    def decide_outcome(t1):
        r, last = rlsel.interval_stats(inst, done, snapshot + [pending[i][1] for i in range(pi)], dec['t'], t1,
                                       transfers - dec['tr'], tr_wait - dec['wait'], lot_min)
        if dec['a'] is not None:
            sel.record(dec['x'], dec['a'], r)
        dec.update(t=t1, tr=transfers, wait=tr_wait, last=last)
    done = {}
    setup_total = transfers = tr_wait = 0
    n_shift = max(1, int(round(H / (8 * 3600 * SCALE))))
    shift = H // n_shift
    sh_tr, sh_wait = [0] * n_shift, [0] * n_shift
    k_event = defaultdict(int)
    plan_seq, prev_order, layer_assign = {}, [], {}
    lot_m, lot_p, ret_m = {}, {}, {}
    hyb = defaultdict(int)          # hybrid diagnostics: how each dispatch relates to the plan
    idle_start = {}
    next_review = next_plan = 0
    gpf = None
    if rt.get('gp_expr') is not None:
        from .gp import compile_rule
        gpf = compile_rule(rt['gp_expr'])
    lit = dict(next=0, ret={}, job={})
    replans = kept_plans = cp_tried = cp_used = cp_invalid = 0
    replanning = policy.startswith('resched')
    pi = 0

    def release_until(t):
        nonlocal pi
        while pi < len(pending) and pending[pi][0] <= t:
            st.waiting.add(pending[pi][1])
            pi += 1

    t_wall0 = time.perf_counter()
    n_ev = 0
    while True:
        n_ev += 1
        if rt.get('max_wall_s') and n_ev % 200 == 0 and time.perf_counter() - t_wall0 > rt['max_wall_s']:
            raise TimeoutError('simulation wall-time cap (used for GP fitness only)')
        m = min(st.machine_free, key=lambda mm: (st.machine_free[mm], mm))
        st.now = st.machine_free[m]
        if st.now >= H:
            break
        release_until(st.now)
        if policy == 'nexperia' and st.now >= next_review:
            nexperia_review(inst, st, layer_assign)
            next_review = st.now + 4 * 3600 * SCALE
        if replanning and st.now >= next_plan and st.waiting:
            pst = State(st.now, {mm: max(plan_free[mm], st.now) if st.machine_free[mm] > st.now else st.machine_free[mm]
                                 for mm in st.machine_free}, dict(st.machine_last), dict(st.ret_use), dict(st.pod_use))
            base = decode(inst, pst, sorted(st.waiting, key=lambda j: (
                min(inst.duration(j, mm) for mm in inst.modes[inst.jobs[j][0]]), j)))
            order = sorted(base, key=lambda j: (base[j][2], j))
            rng = random.Random(seed * 1000 + replans)
            if policy == 'resched-SA':
                res = list(pool.map(_sa, [(pst, order, budget_s, rng.randrange(10 ** 9), None) for _ in range(procs)]))
                best = min(res, key=lambda r: r[0])[1]
                planned = decode(inst, pst, best)
            elif policy == 'resched-GA':
                res = list(pool.map(_ga, [(pst, order, budget_s, rng.randrange(10 ** 9), 20) for _ in range(procs)]))
                best = min(res, key=lambda r: r[0])[1]
                planned = decode(inst, pst, best)
            elif policy == 'resched-RT':
                if sel is not None and st.now >= dec['next']:
                    decide_outcome(st.now)
                    x = rlsel.context(inst, st, H, dec['last'])
                    a = sel.choose(x)
                    dec.update(x=x, a=a, next=st.now + interval_s * SCALE)
                    arm_use[a] += 1
                    rt = dict(base_rt, **rlsel.ARMS[a])
                    opt = make_opt(rt)
                seeds = [order, sorted(st.waiting, key=lambda j: (inst.jobs[j][2], j)),
                         sorted(st.waiting, key=lambda j: (inst.jobs[j][2] - min_proc(inst, j), j))]
                if rt['batch_seed']:
                    seeds.append(batched_order(inst, st.waiting))
                if rt['atcs_seed']:
                    pbar = sum(min_proc(inst, j) for j in st.waiting) / len(st.waiting)
                    seeds.append(sorted(st.waiting, key=lambda j: (-math.exp(
                        -max(inst.jobs[j][2] - min_proc(inst, j) - st.now, 0) / (2 * pbar)) / min_proc(inst, j), j)))
                if rt['keep_prev'] and prev_order:
                    kept = [j for j in prev_order if j in st.waiting]
                    seeds.append(kept + sorted(st.waiting - set(kept), key=lambda j: (inst.jobs[j][2], j)))
                t_sa = budget_s - rt['cp'] if rt['cp'] else budget_s
                res = list(pool.map(_sa, [(pst, seeds[i % len(seeds)], t_sa, rng.randrange(10 ** 9), opt)
                                          for i in range(procs)]))
                f_best, best = min(res, key=lambda r: r[0])
                if rt['gain_gate'] > 0 and rt['keep_prev'] and prev_order:
                    # keep the current plan unless re-planning gains at least gain_gate (relative)
                    f_keep = rt_cost(inst, pst, seeds[-1], opt)
                    if f_keep - f_best < rt['gain_gate'] * abs(f_keep):
                        best = seeds[-1]
                        kept_plans += 1
                prev_order = best
                planned = decode_rt(inst, pst, best[:opt['n_win']] if opt['n_win'] else best, opt['pen'],
                                    kappa=opt['kappa'], dyn=opt['dyn'], wait_w=opt['wait_w'])
                if rt['cp'] and len(planned) > 2:
                    from .cprepair import check_head, state_after
                    lim = st.now + rt['head_min'] * 60 * SCALE
                    head = [j for j in sorted(planned, key=lambda j: planned[j][2]) if planned[j][2] < lim]
                    head = head[:rt['head_max']]
                    wsum = sum(inst.jobs[j][1] for j in st.waiting)
                    c_eval = max(rt['c_min'], 2.0)
                    sol = pool.submit(_cp, (pst, head, rt['cp'], c_eval, rt['kappa'],
                                            {j: planned[j] for j in head}, rng.randrange(10 ** 6), wsum)).result()
                    cp_tried += 1
                    if sol is not None:
                        try:
                            check_head(inst, pst, sol)
                            rest = [j for j in best if j not in sol]
                            win = rest[:max(0, (opt['n_win'] or len(rest)) - len(sol))]
                            tail = decode_rt(inst, state_after(inst, pst, sol), win, opt['pen'],
                                             kappa=opt['kappa'], dyn=opt['dyn'])
                            cand = dict(sol)
                            cand.update(tail)
                            later = rest[len(win):]
                            if plan_cost(inst, pst, cand, later, opt, c_eval) < \
                                    plan_cost(inst, pst, planned, [j for j in best if j not in planned], opt, c_eval):
                                planned = cand
                                cp_used += 1
                        except ValueError:
                            cp_invalid += 1
            else:
                raise ValueError(policy)
            plan_seq = defaultdict(list)
            for j in sorted(planned, key=lambda j: planned[j][2]):
                plan_seq[planned[j][0]].append((j, planned[j][1]))
            lot_m = {j: v[0] for j, v in planned.items()}
            lot_p = {j: v[1] for j, v in planned.items()}
            ret_m = {}
            for j in sorted(planned, key=lambda j: planned[j][2]):
                ret_m.setdefault(inst.reticle(j), planned[j][0])
            replans += 1
            next_plan = st.now + interval_s * SCALE
        choice = None
        if policy == 'hybtp' and st.now >= lit['next'] and st.waiting:
            from . import lit_baselines as lb
            lit['job'] = lb.twophase_assign(inst, st, seconds=rt.get('lit_seconds', 10.0))
            lit['next'] = st.now + int(rt['lit_interval_min'] * 60 * SCALE)
            lot_m, lot_p = dict(lit['job']), {}
            ret_m = {}
            for jj, kk in sorted(lot_m.items(), key=lambda x: (inst.jobs[x[0]][2], x[0])):
                ret_m.setdefault(inst.reticle(jj), kk)
        if (policy == 'resched-RT' and rt['exec'] in ('atcsr', 'gp', 'rtd')) or policy == 'hybtp':
            # hybrid: the plan fixes WHERE (lot / reticle -> machine), ATCS-R decides WHAT next, in real time
            wl_cache = {}

            def allowed(j, pod, m=m):
                if j in lot_m:
                    return lot_m[j] == m and (not rt['hard'] or j not in lot_p or lot_p[j] == pod)
                r = inst.reticle(j)
                if r in ret_m:
                    return ret_m[r] == m
                due = inst.jobs[j][2]
                if rt['urgent_h'] and st.now < due <= st.now + rt['urgent_h'] * 3600 * SCALE:
                    if not rt['urgent_idle_only']:
                        return True   # about to turn tardy: may move a reticle / pod to start now
                    # ... but only resources that are already idle long enough to travel (no hand-off wait)
                    ready = max(st.machine_free[m], st.now)
                    if all(u is None or u[0] == m or u[1] + inst.transfer <= ready
                           for u in (st.ret_use.get(r), st.pod_use.get(pod))):
                        return True
                if rt['load_release_h']:
                    # F1 (from PrioODD, Doleschal et al. 2013): the machine holding the reticle is overloaded,
                    # this machine is free and the reticle / pod are idle long enough to travel -> may move
                    ru = st.ret_use.get(r)
                    if ru is not None and ru[0] != m:
                        if ru[0] not in wl_cache:
                            from .lit_baselines import workload_h
                            wl_cache[ru[0]] = workload_h(inst, st, ru[0])
                        ready = max(st.machine_free[m], st.now)
                        if wl_cache[ru[0]] > rt['load_release_h'] and all(
                                u is None or u[0] == m or u[1] + inst.transfer <= ready
                                for u in (ru, st.pod_use.get(pod))):
                            return True
                if rt['stay']:
                    # lot outside the plan: run it where its reticle and pod already are (no move)
                    ru, pu = st.ret_use.get(r), st.pod_use.get(pod)
                    return (ru is None or ru[0] == m) and (pu is None or pu[0] == m)
                return True
            if not st.waiting:
                choice = None
            elif rt['exec'] == 'gp':
                choice = choose_gp(inst, st, m, gpf, release, allowed, rt['gp_overdue_first'], rt['gp_smooth_w'], rt['gp_smooth_s0'])
            elif rt['exec'] == 'rtd':
                choice = choose_rtd(inst, st, m, allowed, rt['hot_h'], rt['cr_tier'])
            else:
                choice = choose_atcsr(inst, st, m, rt['k_tr'], rt['k_wait'], allowed, rt['eff_g'])
            tag = None
            if choice is not None:
                j0 = choice[1]
                tag = 'planned' if j0 in lot_m else 'unplanned'
                if j0 in lot_m and j0 in lot_p and lot_p[j0] != choice[2]:
                    tag = 'planned_other_pod'
            elif st.waiting:
                if rt['hard']:
                    # nothing assigned to this machine can run: wait (check every 2 min) up to wait_off_min
                    t0 = idle_start.setdefault(m, st.now)
                    if st.now - t0 < rt['wait_off_min'] * 60 * SCALE:
                        st.machine_free[m] = st.now + 120 * SCALE
                        plan_free[m] = st.machine_free[m]
                        hyb['wait_polls'] += 1
                        continue
                choice = (choose_gp(inst, st, m, gpf, release, None, rt['gp_overdue_first'], rt['gp_smooth_w'], rt['gp_smooth_s0']) if rt['exec'] == 'gp' else
                          choose_rtd(inst, st, m, None, rt['hot_h'], rt['cr_tier']) if rt['exec'] == 'rtd' else
                          choose_atcsr(inst, st, m, rt['k_tr'], rt['k_wait'], eff_g=rt['eff_g']))
                tag = 'fallback'
            if choice is not None:
                idle_start.pop(m, None)
                hyb['n_' + tag] += 1
                uses = (st.ret_use.get(inst.reticle(choice[1])), st.pod_use.get(choice[2]))
                hyb['moves_' + tag] += sum(1 for u in uses if u is not None and u[0] != m)
        elif replanning:
            seq = plan_seq.get(m, [])
            while seq and seq[0][0] not in st.waiting:
                seq.pop(0)
            if seq and policy == 'resched-RT' and rt['lookahead'] > 1:
                live = [i for i, (jj, _) in enumerate(seq) if jj in st.waiting][:rt['lookahead']]
                def rkey(i):
                    jj, pp = seq[i]
                    mv = sum(1 for u in (st.ret_use.get(inst.reticle(jj)), st.pod_use.get(pp))
                             if u is not None and u[0] != m)
                    return (earliest(inst, st, jj, m, pp) + opt['pen'] * mv, i)
                i = min(live, key=rkey)
                j, pod = seq.pop(i)
                choice = (earliest(inst, st, j, m, pod), j, pod)
            elif seq:
                j, pod = seq.pop(0)
                choice = (earliest(inst, st, j, m, pod), j, pod)
        if choice is None:
            rule = policy if policy in ('nexperia', 'atcs', 'edd', 'spt', 'fifo', 'cr', 'atcsr', 'gprule',
                                        'prioodd', 'srp', 'twophase') else (
                rt['fallback'] if policy == 'resched-RT' and rt['fallback'] else fallback)
            if rule == 'nexperia' and m not in layer_assign:
                nexperia_review(inst, st, layer_assign)
            if not st.waiting:
                choice = None
            elif rule == 'atcsr':
                choice = choose_atcsr(inst, st, m, rt['k_tr'], rt['k_wait'])
            elif rule == 'gprule':
                choice = choose_gp(inst, st, m, gpf, release, None, rt['gp_overdue_first'], rt['gp_smooth_w'], rt['gp_smooth_s0'])
            elif rule in ('prioodd', 'srp', 'twophase'):
                from . import lit_baselines as lb
                if rule in ('srp', 'twophase') and st.now >= lit['next']:
                    if rule == 'srp':
                        lit['ret'] = lb.srp_assign(inst, st, seconds=rt.get('lit_seconds', 10.0))
                    else:
                        lit['job'] = lb.twophase_assign(inst, st, seconds=rt.get('lit_seconds', 10.0))
                    lit['next'] = st.now + int(rt['lit_interval_min'] * 60 * SCALE)
                cache = {}

                def podd(j, m=m, cache=cache):
                    return lb.prioodd_allows(inst, st, j, m, rt['bound_h'], cache)
                if rule == 'prioodd':
                    choice = lb.choose_odd(inst, st, m, podd)
                else:
                    # planned (assigned) jobs first, but never let the machine wait for a busy
                    # reticle while another allowed job could start now (dispatching business rule)
                    if rule == 'srp':
                        mine = lambda j, m=m: lit['ret'].get(inst.reticle(j)) == m
                        other = lambda j, m=m: inst.reticle(j) not in lit['ret'] and podd(j)
                    else:
                        mine = lambda j, m=m: lit['job'].get(j) == m
                        other = lambda j: j not in lit['job'] and podd(j)
                    choice = (lb.choose_odd(inst, st, m, mine, ready_only=True)
                              or lb.choose_odd(inst, st, m, other, ready_only=True)
                              or lb.choose_odd(inst, st, m, mine) or lb.choose_odd(inst, st, m, other))
            else:
                choice = choose_online(inst, st, m, rule, layer_assign, release)
        if choice is None:            # idle until the next arrival
            if pi < len(pending):
                st.machine_free[m] = max(st.now + 1, pending[pi][0])
                plan_free[m] = st.machine_free[m]
                continue
            st.machine_free[m] = H
            continue
        _, j, pod = choice
        k = k_event[m]
        k_event[m] += 1
        delays, downs = mseq[m]
        prev = st.machine_last.get(m)
        nominal_setup = inst.setup(m, prev, j) if prev is not None else 0
        extra = int(delays[k % len(delays)] * SCALE) if nominal_setup > 0 else 0
        t_mach = max(st.machine_free[m], st.now) + nominal_setup + extra
        t_no, t_tr = t_mach, t_mach
        moved = 0
        for use in (st.ret_use.get(inst.reticle(j)), st.pod_use.get(pod)):
            if use is not None:
                um, ue = use
                t_no = max(t_no, ue)
                t_tr = max(t_tr, ue + (inst.transfer if um != m else 0))
                if um != m:
                    transfers += 1
                    moved += 1
        start = t_tr
        tr_wait += start - t_no
        if start < H:
            si = min(n_shift - 1, start // shift)
            sh_tr[si] += moved
            sh_wait[si] += start - t_no
        dur = int(round(inst.duration(j, m) * proc_f[j]))
        end = start + dur
        setup_total += nominal_setup + extra
        st.waiting.discard(j)
        done[j] = (m, pod, start, end)
        st.machine_last[m] = j
        st.ret_use[inst.reticle(j)] = (m, end)
        st.pod_use[pod] = (m, end)
        down = int(downs[k % len(downs)] * SCALE)
        st.machine_free[m] = end + down
        plan_free[m] = start + inst.duration(j, m) + (int(noise['down_mean_s'] * SCALE) if down else 0)
        if down and replanning:
            next_plan = st.now           # machine down: re-plan at the next event
    if sel is not None:
        decide_outcome(H)
        sel.flush()
    validate_exec(inst, done)            # every executed schedule is checked
    res = kpis(inst, snapshot, arr, done, H, n_shift, sh_tr, sh_wait, policy, seed, transfers, tr_wait,
               setup_total, replans)
    res['arm_use'] = ' '.join(f'{k}:{v}' for k, v in sorted(arm_use.items()))
    res['hyb_diag'] = ' '.join(f'{k}:{v}' for k, v in sorted(hyb.items()))
    res.update(kept_plans=kept_plans, cp_tried=cp_tried, cp_used=cp_used, cp_invalid=cp_invalid)
    return res


def validate_exec(inst, done):
    """Exact check of an executed schedule {lot: (machine, pod, start, end)}: eligibility,
    no overlap on a machine with at least the nominal sequence-dependent setup between
    consecutive lots, and reticle / pod exclusivity with the transfer time whenever the
    resource changes machine. Raises ValueError."""
    by_m, by_r, by_p = defaultdict(list), defaultdict(list), defaultdict(list)
    for j, (m, pod, a, b) in done.items():
        if m not in inst.modes[inst.jobs[j][0]] or pod not in inst.eligible_pods(j):
            raise ValueError(f'ineligible {j}')
        if b < a + inst.duration(j, m) * 0.5:
            raise ValueError(f'too short {j}')
        by_m[m].append(j)
        by_r[inst.reticle(j)].append(j)
        by_p[pod].append(j)
    for m, js in by_m.items():
        js.sort(key=lambda j: done[j][2])
        for x, y in zip(js, js[1:]):
            if done[y][2] < done[x][3] + inst.setup(m, x, y):
                raise ValueError(f'machine {m}: {x} -> {y}')
    for group in (by_r, by_p):
        for key, js in group.items():
            js.sort(key=lambda j: done[j][2])
            for x, y in zip(js, js[1:]):
                need = done[x][3] + (inst.transfer if done[x][0] != done[y][0] else 0)
                if done[y][2] < need:
                    raise ValueError(f'resource {key}: {x} -> {y}')


def kpis(inst, snapshot, arr, done, H, n_shift, sh_tr, sh_wait, policy, seed, transfers, tr_wait, setup_total,
         replans):
    """Every released lot stays in the books: a lot unfinished at the horizon end keeps
    accruing tardiness up to H and is counted in wip_end and, if past due, in
    overdue_unfinished. Weighted tardiness is split over shifts by time overlap (tardiness
    accrued before t = 0 by already-late snapshot lots is put in shift 1), so the
    per-shift values sum to the total."""
    shift = H // n_shift
    fin = {j: v for j, v in done.items() if v[3] <= H}
    released = snapshot + [a[1] for a in arr if a[0] < H]
    rel_t = {a[1]: a[0] for a in arr}
    sh_lots, sh_waf, sh_wt, sh_over = [0] * n_shift, [0] * n_shift, [0.0] * n_shift, [0] * n_shift
    for j, v in fin.items():
        si = min(n_shift - 1, v[3] // shift)
        sh_lots[si] += 1
        sh_waf[si] += inst.jobs[j][1]
    tardy = late_done = 0
    wt = 0.0
    for j in released:
        due, w = inst.jobs[j][2], inst.jobs[j][1]
        c = fin[j][3] if j in fin else H
        if c > due and (j in fin or due < H):
            tardy += 1
            late_done += j in fin
        if c > due:
            wt += w * (c - due) / (SCALE * 3600)
            lo = max(due, 0)
            for si in range(n_shift):
                a, b = max(lo, si * shift), min(c, (si + 1) * shift)
                if b > a:
                    sh_wt[si] += w * (b - a) / (SCALE * 3600)
            if due < 0:
                sh_wt[0] += w * (-due) / (SCALE * 3600)
        for si in range(n_shift):
            t_end = (si + 1) * shift
            if rel_t.get(j, 0) <= t_end and due < t_end and c > t_end:
                sh_over[si] += 1
    # starvation check: queue time = start - release (unfinished / unstarted lots: up to H)
    waits = []
    for j in released:
        r0 = rel_t.get(j, 0)
        a = done[j][2] if j in done and done[j][2] <= H else H
        waits.append((a - r0) / SCALE / 3600)
    waits.sort()
    p95 = waits[min(len(waits) - 1, int(0.95 * len(waits)))] if waits else 0.0
    open_ages = [(H - rel_t.get(j, 0)) / SCALE / 3600 for j in released if j not in fin]
    new_fin = [j for j in fin if j >= NEW_ID]
    core = list(range(1, n_shift - 1)) if n_shift > 2 else list(range(n_shift))
    return dict(policy=policy, seed=seed, lots=len(fin), lots_per_shift=len(fin) / n_shift,
                core_lots_per_shift=sum(sh_lots[i] for i in core) / len(core),
                core_wafers_per_shift=sum(sh_waf[i] for i in core) / len(core),
                min_shift_lots=min(sh_lots), wafers=sum(sh_waf),
                tardy_lots=tardy, late_done=late_done, overdue_unfinished=tardy - late_done,
                wtard_wafer_h=wt, transfers=transfers,
                transfer_wait_h=tr_wait / SCALE / 3600, setup_h=setup_total / SCALE / 3600,
                new_lots_done=len(new_fin), new_on_time=sum(1 for j in new_fin if fin[j][3] <= inst.jobs[j][2]),
                wip_end=len(released) - len(fin), arrivals=len(released) - len(snapshot), replans=replans,
                max_wait_h=waits[-1] if waits else 0.0, p95_wait_h=p95, mean_wait_h=sum(waits) / max(1, len(waits)),
                oldest_open_h=max(open_ages) if open_ages else 0.0,
                per_shift=sh_lots, shift_wafers=sh_waf, shift_wtard=[round(x) for x in sh_wt],
                shift_overdue_open=sh_over, shift_transfers=sh_tr,
                shift_transfer_wait_h=[round(x / SCALE / 3600, 2) for x in sh_wait])
