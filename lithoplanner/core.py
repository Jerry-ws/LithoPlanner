"""Nexperia PSPRP data, constructive dispatching, and independent validation.

Seconds use a 1/25 tick so quantity-scaled processing times remain exact.
Source semantics follow Deenen et al. (2023): no initial setup or transfer.
"""
from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

import openpyxl

SCALE = 25


class SetupTable:
    """Compact (matrix, from_product, to_product) -> seconds table (numpy int32).
    Behaves like the original dict for indexing, .values() and len()."""

    def __init__(self, entries):
        import numpy as np
        mats = sorted({k[0] for k in entries})
        prods = sorted({k[1] for k in entries} | {k[2] for k in entries})
        self.mi = {m: i for i, m in enumerate(mats)}
        self.pi = {p: i for i, p in enumerate(prods)}
        self.arr = np.full((len(mats), len(prods), len(prods)), -1, dtype=np.int32)
        for (m, a, b), v in entries.items():
            self.arr[self.mi[m], self.pi[a], self.pi[b]] = v

    def __getitem__(self, key):
        m, a, b = key
        v = int(self.arr[self.mi[m], self.pi[a], self.pi[b]])
        if v < 0:
            raise KeyError(key)
        return v

    def values(self):
        a = self.arr[self.arr >= 0]
        return a.tolist()

    def __len__(self):
        return int((self.arr >= 0).sum())


@dataclass
class Instance:
    name: str
    jobs: dict
    products: dict
    machines: dict
    pods: dict
    modes: dict
    setups: object
    transfer: int
    horizon: int
    sha256: str

    def duration(self, job, machine):
        product, quantity, due = self.jobs[job]
        return self.modes[product][machine] * quantity

    def setup(self, machine, previous, job):
        if previous is None:
            return 0
        key = (self.machines[machine], self.jobs[previous][0], self.jobs[job][0])
        return self.setups[key] * SCALE

    def reticle(self, job):
        return self.products[self.jobs[job][0]][0]

    def eligible_pods(self, job):
        layer = self.products[self.jobs[job][0]][1]
        return [pod for pod, name in self.pods.items() if name == layer]


def load(path: Path, cache_dir: Path | None = None):
    import pickle
    if Path(path).suffix == '.pkl':          # generated factory (genfactory.py)
        with Path(path).open('rb') as fh:
            return pickle.load(fh)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    fast = cache_dir / (digest + '.pkl') if cache_dir else None
    if fast and fast.exists():
        with fast.open('rb') as fh:
            inst = pickle.load(fh)
        inst.name = path.stem
        return inst
    cached = cache_dir / (digest + '.json') if cache_dir else None
    if cached and cached.exists():
        rows = json.loads(cached.read_text())
    else:
        tables = defaultdict(list)
        workbook = openpyxl.load_workbook(path, read_only=True, data_only=True)
        for sheet in workbook:
            for row in sheet.values:
                tag = row[0]
                if tag in {'SETTING', 'PRODUCT', 'ORDER', 'RESOURCE', 'POD',
                           'LAYER', 'MODE', 'SETUP', 'SETUP_MATRIX'}:
                    tables[tag].append(list(row[1:]))
        workbook.close()
        rows = dict(tables)
        if cached:
            cached.parent.mkdir(parents=True, exist_ok=True)
            cached.write_text(json.dumps(rows), encoding='utf-8')
    products = {int(r[0]): (r[2], r[3]) for r in rows['PRODUCT']}
    small = bool(rows.get('LAYER'))
    jobs = {int(r[0]): (int(r[1]), int(r[2]), round(r[4 if small else 3] * SCALE))
            for r in rows['ORDER']}
    machines = {int(r[0]): int(r[1]) for r in rows['RESOURCE']}
    pods = {int(r[0]): r[1] for r in rows['LAYER' if small else 'POD']}
    modes = defaultdict(dict)
    for product, number, machine, duration, *_ in rows['MODE']:
        if duration <= 0 or int(duration) != duration:
            raise ValueError('Expected positive integer per-25-wafer processing seconds')
        modes[int(product)][int(machine)] = int(duration)
    setups = SetupTable({(int(r[0]), int(r[1]), int(r[2])): int(r[3])
                         for r in rows['SETUP_MATRIX' if small else 'SETUP']})
    del rows['SETUP_MATRIX' if small else 'SETUP']
    settings = {r[0]: r[1] for r in rows['SETTING']}
    inst = Instance(path.stem, jobs, products, machines, pods, dict(modes), setups,
                    int(settings['transferTime']) * SCALE, 5400 * SCALE, digest)
    for job, (product, quantity, _) in jobs.items():
        if not 1 <= quantity <= 25 or not inst.eligible_pods(job) or product not in modes:
            raise ValueError(f'Invalid job {job}')
    if fast:
        with fast.open('wb') as fh:
            pickle.dump(inst, fh)
    return inst


def dispatch(inst, rule='edd', order=None):
    """Append-only serial schedule generation with exact resource transfers."""
    machine_last, reticle_last, pod_last = {}, {}, {}
    plan = {}
    remaining = set(inst.jobs)
    rank = {j: i for i, j in enumerate(order or [])}
    while remaining:
        candidates = []
        considered = [min(remaining, key=rank.__getitem__)] if order is not None else remaining
        for job in considered:
            reticle = inst.reticle(job)
            for machine in inst.modes[inst.jobs[job][0]]:
                previous = machine_last.get(machine)
                setup = inst.setup(machine, previous, job)
                ready = plan[previous][3] + setup if previous is not None else 0
                for pod in inst.eligible_pods(job):
                    start = ready
                    for previous in (reticle_last.get(reticle), pod_last.get(pod)):
                        if previous is not None:
                            prior_machine, _, _, end = plan[previous]
                            start = max(start, end + (inst.transfer if prior_machine != machine else 0))
                    end = start + inst.duration(job, machine)
                    if order is not None:
                        score = (rank[job], end, setup)
                    elif rule == 'edd':
                        score = (inst.jobs[job][2], end, setup)
                    elif rule == 'spt':
                        score = (inst.duration(job, machine), end, setup)
                    elif rule == 'setup':
                        score = (max(0, end - inst.jobs[job][2]), setup, end)
                    else:
                        raise ValueError(rule)
                    candidates.append((score, job, machine, pod, start, end))
        _, job, machine, pod, start, end = min(candidates)
        plan[job] = (machine, pod, start, end)
        machine_last[machine] = reticle_last[inst.reticle(job)] = pod_last[pod] = job
        remaining.remove(job)
    validate(inst, plan)
    return plan


def validate(inst, plan):
    if set(plan) != set(inst.jobs):
        raise ValueError('Missing or unknown jobs')
    machines, reticles, pods = defaultdict(list), defaultdict(list), defaultdict(list)
    for job, (machine, pod, start, end) in plan.items():
        if machine not in inst.modes[inst.jobs[job][0]] or pod not in inst.eligible_pods(job):
            raise ValueError('Resource eligibility violation')
        if start < 0 or end - start != inst.duration(job, machine):
            raise ValueError('Duration violation')
        machines[machine].append(job)
        reticles[inst.reticle(job)].append(job)
        pods[pod].append(job)
    for machine, jobs in machines.items():
        ordered = sorted(jobs, key=lambda j: (plan[j][2], j))
        for a, b in zip(ordered, ordered[1:]):
            if plan[b][2] < plan[a][3] + inst.setup(machine, a, b):
                raise ValueError('Machine setup/overlap violation')
    for groups in (reticles, pods):
        for jobs in groups.values():
            ordered = sorted(jobs, key=lambda j: (plan[j][2], j))
            for a, b in zip(ordered, ordered[1:]):
                travel = inst.transfer if plan[a][0] != plan[b][0] else 0
                if plan[b][2] < plan[a][3] + travel:
                    raise ValueError('Auxiliary resource transfer/overlap violation')


def metrics(inst, plan):
    validate(inst, plan)
    tard = [max(0, plan[j][3] - inst.jobs[j][2]) / SCALE for j in inst.jobs]
    setup = moves = 0
    groups = defaultdict(list)
    for job, (machine, pod, start, end) in plan.items():
        groups[machine].append(job)
    for machine, jobs in groups.items():
        ordered = sorted(jobs, key=lambda j: (plan[j][2], j))
        setup += sum(inst.setup(machine, a, b) for a, b in zip(ordered, ordered[1:]))
    for key in ('reticle', 'pod'):
        groups = defaultdict(list)
        for job, value in plan.items():
            groups[inst.reticle(job) if key == 'reticle' else value[1]].append(job)
        for jobs in groups.values():
            ordered = sorted(jobs, key=lambda j: (plan[j][2], j))
            moves += sum(plan[a][0] != plan[b][0] for a, b in zip(ordered, ordered[1:]))
    lower_bound = sum(max(0, min(inst.duration(j, m) for m in inst.modes[inst.jobs[j][0]])
                          - inst.jobs[j][2]) for j in inst.jobs) / SCALE
    return dict(jobs=len(plan), on_time=sum(t == 0 for t in tard),
                total_tardiness_s=sum(tard), squared_tardiness_s2=sum(t*t for t in tard),
                unavoidable_tardiness_lower_bound_s=lower_bound,
                tardiness_above_lower_bound_s=max(0, sum(tard)-lower_bound),
                setup_s=setup / SCALE, auxiliary_moves=moves,
                completed_in_90min=sum(v[3] <= inst.horizon for v in plan.values()),
                wafers_in_90min=sum(inst.jobs[j][1] for j, v in plan.items() if v[3] <= inst.horizon),
                makespan_s=max(v[3] for v in plan.values()) / SCALE)


def quality(inst, plan):
    """Explicit lexicographic objective: global tardiness, then setup, then completion."""
    m = metrics(inst, plan)
    return m['total_tardiness_s'], m['setup_s'], m['makespan_s']
