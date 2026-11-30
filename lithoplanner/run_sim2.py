"""Rolling multi-day simulation runner (amendment 3).

    python lithoplanner/run_sim2.py --set dev  --seeds 101 --out results_v3/sim2_dev.csv
    python lithoplanner/run_sim2.py --set test --seeds 201 202 --out results_v3/sim2_test.csv
    python lithoplanner/run_sim2.py ... --policies resched-RT --rt '{"c_min": 10}' --tag c10

One process pool per (instance, seed) so the workers know that scenario's arrival lots.
Rows are appended; existing (instance, seed, label) rows are skipped.
"""
import argparse
import csv
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from lithoplanner.core import load  # noqa: E402
from lithoplanner import sim2  # noqa: E402

DATA = ROOT / 'external/lithography_instances/10_real_world_instances'
CACHE = ROOT / 'lithoplanner/.cache'
LISTS = ['per_shift', 'shift_wafers', 'shift_wtard', 'shift_overdue_open', 'shift_transfers',
         'shift_transfer_wait_h']
FIELDS = ['instance', 'seed', 'policy', 'lots', 'lots_per_shift', 'core_lots_per_shift', 'core_wafers_per_shift',
          'min_shift_lots', 'wafers', 'tardy_lots', 'late_done', 'overdue_unfinished', 'wtard_wafer_h', 'transfers',
          'transfer_wait_h', 'setup_h', 'new_lots_done', 'new_on_time', 'wip_end', 'arrivals', 'replans', 'kept_plans', 'cp_tried', 'cp_used',
          'cp_invalid', 'arm_use', 'hyb_diag', 'max_wait_h',
          'p95_wait_h', 'mean_wait_h', 'oldest_open_h'] + LISTS + [
          'procs', 'budget_s', 'rho', 'wall_s']


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--set', choices=['dev', 'test'], default='dev')
    ap.add_argument('--instances', nargs='+')
    ap.add_argument('--seeds', type=int, nargs='+', required=True)
    ap.add_argument('--policies', nargs='+',
                    default=['nexperia', 'atcs', 'spt', 'edd', 'resched-SA', 'resched-GA', 'resched-RT'])
    ap.add_argument('--days', type=float, default=2.0)
    ap.add_argument('--budget', type=float, default=10.0)
    ap.add_argument('--interval', type=float, default=7200.0)
    ap.add_argument('--rt', default='{}')
    ap.add_argument('--tag', default='')
    ap.add_argument('--arrival', default='{}')
    ap.add_argument('--out', required=True)
    ap.add_argument('--procs', type=int, default=4, help='planner worker processes (run 4 sims x 4 in parallel)')
    a = ap.parse_args()
    proto = json.loads((ROOT / 'lithoplanner/protocol.json').read_text(encoding='utf-8'))
    names = a.instances or proto[a.set + '_instances']
    out = ROOT / 'lithoplanner' / a.out
    out.parent.mkdir(parents=True, exist_ok=True)
    done = set()
    if out.exists():
        done = {(r['instance'], r['seed'], r['policy']) for r in csv.DictReader(out.open(encoding='utf-8'))}
    new = not out.exists()
    f = out.open('a', newline='', encoding='utf-8')
    w = csv.DictWriter(f, FIELDS)
    if new:
        w.writeheader()
    rt, spec = json.loads(a.rt), json.loads(a.arrival)
    for name in names:
        path = (ROOT / 'lithoplanner/results_v3/genfac' / f'{name}.pkl' if name.startswith('GEN')
                else DATA / f'{name}.xlsx')
        for seed in a.seeds:
            inst = load(path, CACHE)
            spec_i = dict(spec)
            if getattr(inst, 'gen_rho', None) is not None and 'rho' not in spec:
                spec_i['rho'] = inst.gen_rho                  # generated factory: its own load level
            arr = sim2.arrivals(inst, seed, a.days, spec_i)
            extra = {jid: tpl for _, jid, tpl in arr}
            inst.jobs.update(extra)
            pool = None
            for pol in a.policies:
                label = pol + (':' + a.tag if a.tag and pol in ('resched-RT', 'atcsr', 'gprule', 'prioodd', 'srp', 'twophase', 'hybtp') else '')
                if (inst.name, str(seed), label) in done:
                    continue
                if pol.startswith('resched') and pool is None:
                    pool = sim2.make_pool(path, CACHE, extra, procs=a.procs)
                t = time.perf_counter()
                r = sim2.simulate(inst, pol, seed, days=a.days, interval_s=a.interval, budget_s=a.budget,
                                  pool=pool, rt=rt, arr=arr, procs=a.procs)
                r.update(instance=inst.name, policy=label, wall_s=round(time.perf_counter() - t, 1),
                         procs=a.procs, budget_s=a.budget, rho=spec_i.get('rho', sim2.ARRIVAL['rho']),
                         **{k: ' '.join(map(str, r[k])) for k in LISTS})
                w.writerow({k: r[k] for k in FIELDS})
                f.flush()
                print(inst.name, seed, f'{label:<16}', 'lots/shift', round(r['lots_per_shift'], 1),
                      'tardy', r['tardy_lots'], 'wtard', round(r['wtard_wafer_h']), 'transfers', r['transfers'],
                      'trwait_h', round(r['transfer_wait_h'], 2), 'wip_end', r['wip_end'], 'wall', r['wall_s'],
                      flush=True)
            if pool is not None:
                pool.shutdown()
    f.close()


if __name__ == '__main__':
    main()
