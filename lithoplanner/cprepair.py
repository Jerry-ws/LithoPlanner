"""SA -> CP-SAT local repair of the plan head (amendment 3, idea 2).

After SA has produced a priority list, the lots planned to start within the next
`head_min` minutes (where reticle / pod contention is decided) are re-optimised
exactly with CP-SAT from the current shop state:
  * machine and pod choice per lot (eligibility from the instance),
  * per-machine sequence with sequence-dependent setups (circuit with an optional
    node per lot; depot = the lot currently / last on that machine),
  * reticle and pod exclusivity with exact transfer times between machines, including
    where each reticle / pod is right now (st.ret_use / st.pod_use),
  * objective: wafer-weighted tardiness + tardy lots + c minutes of machine time per
    reticle/pod move (move count from distinct machines visited) + kappa x slow-machine
    time + a small total-completion term (throughput).
The remaining lots are list-decoded after the head. The repaired plan is kept only if
its full re-planning cost (sim2.plan_cost) is lower than the SA plan's.
"""
from __future__ import annotations

import time
from collections import defaultdict

from ortools.sat.python import cp_model

from .core import SCALE
from .paper import min_proc
from .sim import State


def solve_head(inst, st, head, seconds=4.0, workers=4, c_min=5.0, kappa=2.0, hint=None, seed=0, wsum=None,
               force_hint=False, info=None):
    """Return {lot: (m, pod, start, end)} for the head lots, or None.
    Objective unit: wafer x tick of tardiness. A tardy lot counts 20 wafer-hours (as in
    sim2.rt_cost, where a tardy-lot share and wafer-hours / waiting wafers are added); a
    tick of machine time counts wsum x 3600 / (5400 x machines) wafer-ticks, the exchange rate
    between the PE and tardiness terms of rt_cost."""
    if len(head) < 2:
        return None
    md = cp_model.CpModel()
    tr = inst.transfer
    machines = [m for m in inst.machines if m in st.machine_free]
    big = max(st.machine_free.values()) + sum(max(inst.duration(j, m) for m in inst.modes[inst.jobs[j][0]])
                                              for j in head) + 10 * tr + 3 * 3600 * SCALE
    lo0 = st.now
    s, e, y, x = {}, {}, {}, {}
    for j in head:
        s[j] = md.new_int_var(lo0, big, '')
        e[j] = md.new_int_var(lo0, big, '')
        ms = [m for m in inst.modes[inst.jobs[j][0]] if m in machines]
        if not ms:
            return None
        for m in ms:
            y[j, m] = md.new_bool_var('')
            md.add(e[j] == s[j] + inst.duration(j, m)).only_enforce_if(y[j, m])
            for p in inst.eligible_pods(j):
                x[j, m, p] = md.new_bool_var('')
            md.add(sum(x[j, m, p] for p in inst.eligible_pods(j)) == y[j, m])
        md.add_exactly_one(y[j, m] for m in ms)
    z = {(j, p): md.new_bool_var('') for j in head for p in inst.eligible_pods(j)}
    for (j, p), v in z.items():
        md.add(v == sum(x[j, m, p] for m in machines if (j, m, p) in x))
    # machine sequences
    for m in machines:
        nodes = [j for j in head if (j, m) in y]
        if not nodes:
            continue
        idx = {j: i + 1 for i, j in enumerate(nodes)}
        arcs = []
        last = st.machine_last.get(m)
        for j in nodes:
            a = md.new_bool_var('')
            arcs.append((0, idx[j], a))
            md.add(s[j] >= st.machine_free[m] + inst.setup(m, last, j)).only_enforce_if(a)
            arcs.append((idx[j], 0, md.new_bool_var('')))
            arcs.append((idx[j], idx[j], y[j, m].Not()))
            for k in nodes:
                if k != j:
                    b = md.new_bool_var('')
                    arcs.append((idx[j], idx[k], b))
                    md.add(s[k] >= e[j] + inst.setup(m, j, k)).only_enforce_if(b)
        arcs.append((0, 0, md.new_bool_var('')))
        md.add_circuit(arcs)
    # same-machine indicator for pairs that share a reticle or a pod layer
    layer = {j: inst.products[inst.jobs[j][0]][1] for j in head}
    order_lit = {}

    def diff_var(i, j):
        d = md.new_bool_var('')
        for m in machines:
            if (i, m) in y and (j, m) in y:
                md.add(d >= y[i, m] - y[j, m])
            elif (i, m) in y:
                md.add(d >= y[i, m])
        return d

    for a_i, i in enumerate(head):
        for j in head[a_i + 1:]:
            same_r = inst.reticle(i) == inst.reticle(j)
            same_l = layer[i] == layer[j]
            if not (same_r or same_l):
                continue
            o = md.new_bool_var('')
            d = diff_var(i, j)
            order_lit[i, j] = o
            if same_r:
                md.add(s[j] >= e[i] + tr * d).only_enforce_if(o)
                md.add(s[i] >= e[j] + tr * d).only_enforce_if(o.Not())
            if same_l:
                for p in inst.eligible_pods(i):
                    if (j, p) not in z:
                        continue
                    both = md.new_bool_var('')
                    md.add_bool_and([z[i, p], z[j, p]]).only_enforce_if(both)
                    md.add_bool_or([z[i, p].Not(), z[j, p].Not()]).only_enforce_if(both.Not())
                    md.add(s[j] >= e[i] + tr * d).only_enforce_if([o, both])
                    md.add(s[i] >= e[j] + tr * d).only_enforce_if([o.Not(), both])
    # where each reticle / pod is now
    for j in head:
        ru = st.ret_use.get(inst.reticle(j))
        if ru is not None:
            um, ue = ru
            here = y.get((j, um))
            if here is None:
                md.add(s[j] >= ue + tr)
            else:
                md.add(s[j] >= ue + tr).only_enforce_if(here.Not())
                md.add(s[j] >= ue).only_enforce_if(here)
        for p in inst.eligible_pods(j):
            pu = st.pod_use.get(p)
            if pu is None:
                continue
            um, ue = pu
            here = y.get((j, um))
            if here is None:
                md.add(s[j] >= ue + tr).only_enforce_if(z[j, p])
            else:
                md.add(s[j] >= ue + tr).only_enforce_if([z[j, p], here.Not()])
                md.add(s[j] >= ue).only_enforce_if([z[j, p], here])
    # move proxy: machines visited by each reticle / pod beyond its current machine
    moves = []
    by_r = defaultdict(list)
    for j in head:
        by_r[inst.reticle(j)].append(j)
    for r, js in by_r.items():
        cur = st.ret_use.get(r)
        used = []
        for m in machines:
            lits = [y[j, m] for j in js if (j, m) in y]
            if not lits:
                continue
            u = md.new_bool_var('')
            md.add_max_equality(u, lits)
            used.append((m, u))
        mv = md.new_int_var(0, len(used), '')
        md.add(mv >= sum(u for _, u in used) - (sum(u for m, u in used if cur and m == cur[0]) if cur else 1))
        moves.append(mv)
    pods = sorted({p for (_, p) in z})
    for p in pods:
        cur = st.pod_use.get(p)
        used = []
        for m in machines:
            lits = [x[j, m, p] for j in head if (j, m, p) in x]
            if not lits:
                continue
            u = md.new_bool_var('')
            md.add_max_equality(u, lits)
            used.append((m, u))
        if not used:
            continue
        mv = md.new_int_var(0, len(used), '')
        md.add(mv >= sum(u for _, u in used) - (sum(u for m, u in used if cur and m == cur[0]) if cur else 1))
        moves.append(mv)
    # objective in seconds of (weighted) time
    wsum = wsum or sum(inst.jobs[j][1] for j in head)
    conv = wsum * 3600 / (5400 * len(inst.machines))   # wafer-ticks per machine tick, as in rt_cost
    terms = []
    for j in head:
        due = inst.jobs[j][2]
        w = inst.jobs[j][1]
        t = md.new_int_var(0, big + max(0, -due), '')
        md.add(t >= e[j] - due)
        late = md.new_bool_var('')
        md.add(e[j] <= due).only_enforce_if(late.Not())
        terms += [t * w, late * int(20 * 3600 * SCALE), e[j] * max(1, int(0.05 * conv))]
        pmin = min_proc(inst, j)
        for m in inst.modes[inst.jobs[j][0]]:
            if (j, m) in y and inst.duration(j, m) > pmin:
                terms.append(y[j, m] * int(kappa * w * (inst.duration(j, m) - pmin)))
    # same exchange rate as the list decoder: a move / slow machine costs as if that lot
    # (average wafers) finished c_min minutes / kappa x extra time later
    w_avg = sum(inst.jobs[j][1] for j in head) / len(head)
    terms += [mv * int(c_min * 60 * SCALE * w_avg) for mv in moves]
    # every later lot waits for the head: a machine that is free one tick later delays
    # the tail by about (tail wafers / machines) wafer-ticks
    tail_w = max(0, wsum - sum(inst.jobs[j][1] for j in head))
    for m in machines:
        lits = [j for j in head if (j, m) in y]
        if not lits:
            continue
        c_m = md.new_int_var(0, big, '')
        md.add(c_m >= st.machine_free[m])
        for j in lits:
            md.add(c_m >= e[j]).only_enforce_if(y[j, m])
        terms.append(c_m * max(1, int(tail_w / len(machines))))
    md.minimize(sum(terms))
    if hint:
        for j, (m, p, a, b) in hint.items():
            if j in s and (j, m) in y:
                md.add_hint(s[j], a)
                md.add_hint(y[j, m], 1)
                if (j, m, p) in x:
                    md.add_hint(x[j, m, p], 1)
                if force_hint:
                    md.add(s[j] == a)
                    md.add(y[j, m] == 1)
                    if (j, m, p) in x:
                        md.add(x[j, m, p] == 1)
    sol = cp_model.CpSolver()
    sol.parameters.max_time_in_seconds = max(0.2, seconds)
    sol.parameters.num_workers = workers
    sol.parameters.random_seed = seed
    status = sol.solve(md)
    if info is not None:
        info.update(status=sol.status_name(status), obj=sol.objective_value if status in (2, 4) else None,
                    bound=sol.best_objective_bound)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return None
    out = {}
    for j in head:
        m = next(m for m in machines if (j, m) in y and sol.value(y[j, m]))
        p = next(p for p in inst.eligible_pods(j) if (j, m, p) in x and sol.value(x[j, m, p]))
        out[j] = (m, p, sol.value(s[j]), sol.value(e[j]))
    return out


def state_after(inst, st, plan):
    """Shop state after executing `plan` (nominal), for decoding the rest."""
    s = State(st.now, dict(st.machine_free), dict(st.machine_last), dict(st.ret_use), dict(st.pod_use))
    for j in sorted(plan, key=lambda j: plan[j][2]):
        m, p, a, b = plan[j]
        s.machine_free[m] = max(s.machine_free[m], b)
        s.machine_last[m] = j
        s.ret_use[inst.reticle(j)] = (m, b)
        s.pod_use[p] = (m, b)
    return s


def check_head(inst, st, plan):
    """Exact feasibility of a head plan from state st (raises ValueError)."""
    from .sim import earliest
    s = State(st.now, dict(st.machine_free), dict(st.machine_last), dict(st.ret_use), dict(st.pod_use))
    for j in sorted(plan, key=lambda j: (plan[j][2], j)):
        m, p, a, b = plan[j]
        if m not in inst.modes[inst.jobs[j][0]] or p not in inst.eligible_pods(j):
            raise ValueError(f'ineligible {j}')
        if b - a != inst.duration(j, m):
            raise ValueError(f'duration {j}')
        if a < earliest(inst, s, j, m, p):
            raise ValueError(f'too early {j}')
        s.machine_free[m] = b
        s.machine_last[m] = j
        s.ret_use[inst.reticle(j)] = (m, b)
        s.pod_use[p] = (m, b)
