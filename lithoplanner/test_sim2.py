"""Correctness checks for the rolling simulation (amendment 3).

    python -m pytest lithoplanner/test_sim2.py -q
"""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from lithoplanner import sim, sim2  # noqa: E402
from lithoplanner.core import SCALE, load  # noqa: E402

PATH = ROOT / 'external/lithography_instances/10_real_world_instances/Instance_02_305jobs.xlsx'
CACHE = ROOT / 'lithoplanner/.cache'
pytestmark = pytest.mark.skipif(not PATH.exists(), reason='instance not downloaded')


def setup_inst(seed, days=0.5):
    inst = load(PATH, CACHE)
    arr = sim2.arrivals(inst, seed, days)
    inst.jobs.update({jid: tpl for _, jid, tpl in arr})
    return inst, arr


def test_crn_identical_draws_for_every_policy():
    inst, arr = setup_inst(7)
    inst2, arr2 = setup_inst(7)
    assert arr == arr2 and len(arr) > 50
    ids = list(inst.jobs)
    noise = sim.DEFAULT_NOISE
    assert sim2.lot_draws(inst, 7, noise, ids) == sim2.lot_draws(inst2, 7, noise, ids)
    assert sim2.arrivals(inst, 8, 0.5) != arr          # a different seed is a different scenario


def test_arrivals_follow_snapshot_mix_and_due_window():
    inst, arr = setup_inst(3, days=1)
    snap = {inst.jobs[j][:2] for j in inst.jobs if j < sim2.NEW_ID}
    for t, jid, (p, q, due) in arr:
        assert (p, q) in snap
        h = (due - t) / SCALE / 3600
        assert sim2.ARRIVAL['due_min_h'] - 1e-6 <= h <= sim2.ARRIVAL['due_max_h'] + 1e-6


@pytest.mark.parametrize('policy', ['nexperia', 'spt', 'edd', 'fifo', 'cr'])
def test_books_balance_and_shift_sums(policy):
    inst, arr = setup_inst(5)
    jobs_before = dict(inst.jobs)
    r = sim2.simulate(inst, policy, 5, days=0.5, arr=arr)
    assert inst.jobs == jobs_before                     # the simulation does not edit the instance
    released = (len(inst.jobs) - len(arr)) + r['arrivals']
    assert r['lots'] + r['wip_end'] == released          # unfinished lots never disappear
    assert r['tardy_lots'] == r['late_done'] + r['overdue_unfinished']
    assert sum(r['per_shift']) == r['lots']
    assert sum(r['shift_wafers']) == r['wafers']
    assert sum(r['shift_transfers']) <= r['transfers']   # moves of lots starting after the horizon are excluded
    assert abs(sum(r['shift_wtard']) - r['wtard_wafer_h']) <= len(r['shift_wtard'])


def test_fifo_and_cr_pick_by_their_definition():
    # amendment 7: FIFO = earliest released lot, CR = smallest (due - now) / p on this machine,
    # both over the same 300 s candidate set as the other rules
    inst, arr = setup_inst(5)
    release = {jid: t for t, jid, _ in arr}
    st = sim.State(0, {m: 0 for m in inst.machines}, {m: None for m in inst.machines}, {}, {}, set(inst.jobs))
    st.now = 4 * 3600 * SCALE
    m = sorted(inst.machines)[0]
    cands = [(sim.earliest(inst, st, j, m, pod), j, pod) for j in st.waiting
             if m in inst.modes[inst.jobs[j][0]] for pod in inst.eligible_pods(j)]
    smin = min(c[0] for c in cands)
    ready = [c for c in cands if c[0] <= smin + 300 * SCALE]
    t, j, pod = sim.choose_online(inst, st, m, 'fifo', {}, release)
    assert release.get(j, 0) == min(release.get(c[1], 0) for c in ready)
    t, j, pod = sim.choose_online(inst, st, m, 'cr', {}, release)
    cr = lambda jj: (inst.jobs[jj][2] - st.now) / inst.duration(jj, m)
    assert cr(j) == min(cr(c[1]) for c in ready)


def test_same_policy_same_seed_is_deterministic():
    inst, arr = setup_inst(11)
    a = sim2.simulate(inst, 'edd', 11, days=0.5, arr=arr)
    b = sim2.simulate(inst, 'edd', 11, days=0.5, arr=arr)
    assert a == b


def test_decode_rt_without_penalties_equals_decode():
    inst, _ = setup_inst(1)
    st = sim.State(0, {m: 0 for m in inst.machines}, {m: None for m in inst.machines}, {}, {},
                   {j for j in inst.jobs if j < sim2.NEW_ID})
    order = sorted(st.waiting, key=lambda j: (inst.jobs[j][2], j))
    assert sim2.decode_rt(inst, st, order, 0) == sim.decode(inst, st, order)
    c1, c2 = [0, 0.0], [0]
    sim2.decode_rt(inst, st, order, 0, c1)
    sim.decode(inst, st, order, c2)
    assert c1[0] == c2[0]


def test_atcsr_with_zero_discounts_is_atcs():
    inst, arr = setup_inst(13)
    a = sim2.simulate(inst, 'atcs', 13, days=0.25, arr=arr)
    b = sim2.simulate(inst, 'atcsr', 13, days=0.25, arr=arr, rt=dict(k_tr=0.0, k_wait=0.0))
    for k in ('lots', 'tardy_lots', 'transfers', 'wtard_wafer_h'):
        assert a[k] == b[k]


def test_executed_schedule_is_valid_and_checker_catches_overlap():
    inst, arr = setup_inst(17)
    r = sim2.simulate(inst, 'atcsr', 17, days=0.25, arr=arr)      # simulate() runs validate_exec itself
    assert r['lots'] > 0 and r['p95_wait_h'] <= r['max_wait_h']
    done = {1: None}
    j0, j1 = sorted(j for j in inst.jobs if j < sim2.NEW_ID)[:2]
    m = next(m for m in inst.modes[inst.jobs[j0][0]] if m in inst.modes[inst.jobs[j1][0]]) \
        if set(inst.modes[inst.jobs[j0][0]]) & set(inst.modes[inst.jobs[j1][0]]) else None
    if m is not None:
        p0, p1 = inst.eligible_pods(j0)[0], inst.eligible_pods(j1)[0]
        d0 = inst.duration(j0, m)
        bad = {j0: (m, p0, 0, d0), j1: (m, p1, d0 // 2, d0 // 2 + inst.duration(j1, m))}
        with pytest.raises(ValueError):
            sim2.validate_exec(inst, bad)
