"""Tests for the paper objective, the corrected lower bound, compaction and the
window CP model. Run: python -m pytest lithoplanner/test_paper.py -q"""
import itertools
import random
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from lithoplanner.core import load, validate  # noqa: E402
from lithoplanner.paper import compact, dispatch_nexperia, dispatch_rule, lower_bound, objective  # noqa: E402

DATA = ROOT / 'external/lithography_instances'
CACHE = ROOT / 'lithoplanner/.cache'


def slot_bound(p, M):
    p = np.sort(np.asarray(p, float))
    return np.maximum(np.cumsum(p) / M, p)


def exact_identical(p, d, M):
    """Brute force min sum max(C-d,0)^2 on M identical machines (tiny n)."""
    n = len(p)
    best = float('inf')
    for assign in itertools.product(range(M), repeat=n):
        cost = 0.0
        for m in range(M):
            js = [j for j in range(n) if assign[j] == m]
            sub = float('inf')
            for perm in itertools.permutations(js):
                t = c = 0.0
                for j in perm:
                    t += p[j]
                    c += max(t - d[j], 0) ** 2
                sub = min(sub, c)
            cost += sub if js else 0.0
        best = min(best, cost)
    return best


def assignment_bound(p, d, M):
    from scipy.optimize import linear_sum_assignment
    slots = slot_bound(p, M)
    cost = np.maximum(slots[None, :] - np.asarray(d, float)[:, None], 0) ** 2
    r, c = linear_sum_assignment(cost)
    return float(cost[r, c].sum())


def test_counterexample_to_old_spt_bound():
    p, d = [2, 2, 3], [3, 3, 3]
    opt = exact_identical(p, d, 2)
    assert opt == 1.0                       # completions 2, 3, 4
    assert assignment_bound(p, d, 2) <= opt  # new bound is valid
    # the old SPT-slot bound (2, 2, 5) would give 4 > 1
    assert (5 - 3) ** 2 > opt


def test_bound_never_exceeds_optimum_random():
    rng = random.Random(7)
    for _ in range(150):
        n, M = rng.randint(2, 6), rng.randint(1, 3)
        p = [rng.randint(1, 9) for _ in range(n)]
        d = [rng.randint(-5, 15) for _ in range(n)]
        assert assignment_bound(p, d, M) <= exact_identical(p, d, M) + 1e-9


@pytest.mark.parametrize('name', ['Small_3jobs', 'Small_5jobs', 'Small_10jobs'])
def test_bound_below_feasible_on_author_small_instances(name):
    inst = load(DATA / 'small_instances' / f'{name}.xlsx', CACHE)
    lb = lower_bound(inst)['F_lb']
    for rule in ['edd', 'spt', 'atcs']:
        assert lb <= objective(inst, dispatch_rule(inst, rule))['F'] + 1e-12


def test_compaction_never_worse_and_valid():
    inst = load(DATA / '10_real_world_instances' / 'Instance_01_292jobs.xlsx', CACHE)
    for plan in (dispatch_rule(inst, 'edd'), dispatch_nexperia(inst)):
        c = compact(inst, plan)
        validate(inst, c)
        assert objective(inst, c)['F'] <= objective(inst, plan)['F'] + 1e-12

