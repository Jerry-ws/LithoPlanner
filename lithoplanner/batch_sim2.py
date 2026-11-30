"""Run a grid of rolling simulations, N at a time (default 4 parallel x 4 planner workers,
which fits the 16-thread / 16 GB PC). Each run writes its own part CSV; `merge` joins them.

    python lithoplanner/batch_sim2.py dev-pareto            # amendment-3 dev screen
    python lithoplanner/batch_sim2.py merge results_v3/parts_dev results_v3/sim2_dev.csv
"""
import csv
import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = sys.executable  # the interpreter running this script (the shared .venv)
PROTO = json.loads((ROOT / 'lithoplanner/protocol.json').read_text(encoding='utf-8'))

BASE = ['nexperia', 'atcs', 'spt', 'edd', 'resched-SA', 'resched-GA']
RT_GRID = {  # tag -> options; fixed move-penalty curve, plus urgency variants (dev round 2)
    'c0': dict(c_min=0), 'c2': dict(c_min=2), 'c5': dict(c_min=5), 'c10': dict(c_min=10),
    'c20': dict(c_min=20), 'c40': dict(c_min=40),
    'c20_urg': dict(c_min=20, atcs_seed=True, late_w=3.0)}
RT_R3 = {   # dev round 3: base = c20 (best of round 2); urgency-aware fallback and hand-off wait penalty
    'c20_fa': dict(c_min=20, fallback='atcs'),
    'c20_fa_w05': dict(c_min=20, fallback='atcs', wait_w=0.5),
    'c20_fa_w1': dict(c_min=20, fallback='atcs', wait_w=1.0),
    'c20_fa_l10': dict(c_min=20, fallback='atcs', late_w=10.0)}
RT_DYN = {'dyn': dict(c_min=0, dyn=1.0), 'dyn_c2': dict(c_min=2, dyn=1.0),
          'dyn_gate': dict(c_min=0, dyn=1.0, gain_gate=0.002)}   # round 1 only (seed 101)


def jobs_for(insts, seeds, base, grid, extra=None):
    out = []
    for seed in seeds:
        for inst in insts:
            for pol in base:
                out.append((inst, seed, pol, '{}', ''))
            for tag, opt in grid.items():
                out.append((inst, seed, 'resched-RT', json.dumps(opt), tag))
    return out


def run_one(job, parts, extra_args):
    inst, seed, pol, rt, tag = job
    name = f"{inst}_{seed}_{pol}{('_' + tag) if tag else ''}.csv"
    out = parts / name
    if out.exists():
        with out.open(encoding='utf-8') as fh:
            if len(list(csv.DictReader(fh))) >= 1:
                return name, 'skip'
        out.unlink()            # empty or header-only file = interrupted run: redo it
    cmd = [PY, '-u', str(ROOT / 'lithoplanner/run_sim2.py'), '--instances', inst, '--seeds', str(seed),
           '--policies', pol, '--rt', rt, '--out', str(out.relative_to(ROOT / 'lithoplanner')), '--procs', '4']
    if tag:
        cmd += ['--tag', tag]
    cmd += extra_args
    with (parts / (name + '.log')).open('w', encoding='utf-8') as log:
        rc = subprocess.call(cmd, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, cwd=ROOT)
    return name, rc


def run_grid(jobs, parts, parallel=4, extra_args=()):
    parts.mkdir(parents=True, exist_ok=True)
    # slow (re-planning) runs first so the pool stays full
    jobs = sorted(jobs, key=lambda j: (j[1], not j[2].startswith('resched')))
    import time as _t
    t0, done_n = _t.time(), 0
    prog = parts.parent / f'progress_{parts.name}_{len(jobs)}.json'
    with ThreadPoolExecutor(parallel) as ex:
        for name, rc in ex.map(lambda j: run_one(j, parts, list(extra_args)), jobs):
            done_n += 1
            el = _t.time() - t0
            eta = _t.strftime('%H:%M', _t.localtime(t0 + el / done_n * len(jobs)))
            prog.write_text(json.dumps(dict(done=done_n, total=len(jobs), elapsed_min=round(el / 60, 1),
                                            eta_clock=eta, last=name, last_rc=rc)), encoding='utf-8')
            print(name, rc, flush=True)


def merge(parts, out):
    rows, fields = [], None
    for f in sorted(parts.glob('*.csv')):
        with f.open(encoding='utf-8') as fh:
            rd = csv.DictReader(fh)
            if not rd.fieldnames:
                continue            # run still in progress
            fields = (fields or []) + [k for k in rd.fieldnames if k not in (fields or [])]
            rows += list(rd)
    with out.open('w', newline='', encoding='utf-8') as fh:
        w = csv.DictWriter(fh, fields, restval='')
        w.writeheader()
        w.writerows(rows)
    print('merged', len(rows), 'rows ->', out)


if __name__ == '__main__':
    cmd = sys.argv[1]
    L = ROOT / 'lithoplanner'
    if cmd == 'dev-pareto':
        run_grid(jobs_for(PROTO['dev_instances'], [101], [], RT_DYN) +
                 jobs_for(PROTO['dev_instances'], [101, 102, 103], BASE, RT_GRID), L / 'results_v3/parts_dev')
        merge(L / 'results_v3/parts_dev', L / 'results_v3/sim2_dev.csv')
    elif cmd == 'dev-r3':
        run_grid(jobs_for(PROTO['dev_instances'], [101, 102, 103], [], RT_R3), L / 'results_v3/parts_dev')
        merge(L / 'results_v3/parts_dev', L / 'results_v3/sim2_dev.csv')
    elif cmd == 'dev-atcsr':
        grid = {'k05': dict(k_tr=0.5), 'k1': dict(k_tr=1.0), 'k2': dict(k_tr=2.0), 'k4': dict(k_tr=4.0),
                'k1_w1': dict(k_tr=1.0, k_wait=1.0), 'k2_w1': dict(k_tr=2.0, k_wait=1.0)}
        jobs = [(i, sd, 'atcsr', json.dumps(o), t) for sd in [101, 102, 103] for i in PROTO['dev_instances']
                for t, o in grid.items()]
        run_grid(jobs, L / 'results_v3/parts_dev', parallel=int(sys.argv[2]) if len(sys.argv) > 2 else 1)
        merge(L / 'results_v3/parts_dev', L / 'results_v3/sim2_dev.csv')
    elif cmd == 'dev-hybrid':
        grid = {'hyb_k1': dict(c_min=20, exec='atcsr', k_tr=1.0), 'hyb_k2': dict(c_min=20, exec='atcsr', k_tr=2.0)}
        run_grid(jobs_for(PROTO['dev_instances'], [101, 102, 103], [], grid), L / 'results_v3/parts_dev')
        merge(L / 'results_v3/parts_dev', L / 'results_v3/sim2_dev.csv')
    elif cmd == 'test-final':
        # amendment 3 test: run ONCE after the final configuration is committed in protocol.json
        a3 = PROTO['amendment_3']['final']
        grid = {'final': a3['candidate'], 'c20': dict(c_min=20)}
        jobs = jobs_for(PROTO['test_instances'], a3['test_seeds'], BASE, grid)
        jobs += [(i, sd, 'atcsr', json.dumps(a3['backup']), 'backup') for sd in a3['test_seeds']
                 for i in PROTO['test_instances']]
        run_grid(jobs, L / 'results_v3/parts_test')
        merge(L / 'results_v3/parts_test', L / 'results_v3/sim2_test.csv')
    elif cmd == 'quick':
        # fast iteration: seed 101 x 3 dev snapshots, one or more RT configs given as JSON {tag: options}
        grid = json.loads(sys.argv[2])
        jobs = jobs_for(PROTO['dev_instances'], [101], [], grid)
        for pair in (json.loads(sys.argv[3]) if len(sys.argv) > 3 else []):   # extra [instance, seed] pairs
            jobs += jobs_for([pair[0]], [pair[1]], [], grid)
        run_grid(jobs, L / 'results_v3/parts_dev')
        merge(L / 'results_v3/parts_dev', L / 'results_v3/sim2_dev.csv')
    elif cmd == 'full':
        # confirmation on all 9 dev pairs for configs that passed the quick check
        grid = json.loads(sys.argv[2])
        run_grid(jobs_for(PROTO['dev_instances'], [101, 102, 103], [], grid), L / 'results_v3/parts_dev')
        merge(L / 'results_v3/parts_dev', L / 'results_v3/sim2_dev.csv')
    elif cmd == 'quick-pol':
        # fast iteration for non-RT policies: [[policy, tag, options], ...] on seed 101 x 3 dev snapshots
        specs = json.loads(sys.argv[2])
        seeds = json.loads(sys.argv[3]) if len(sys.argv) > 3 else [101]
        jobs = [(i, sd, pol, json.dumps(o), tag) for sd in seeds for i in PROTO['dev_instances'] for pol, tag, o in specs]
        run_grid(jobs, L / 'results_v3/parts_dev', parallel=6)
        merge(L / 'results_v3/parts_dev', L / 'results_v3/sim2_dev.csv')
    elif cmd in ('validate', 'validate-gen'):
        # amendment 4, plan A (see protocol.json amendment_4.plan_A)
        sel = json.loads((L / 'results_v3/gp/selected_rule.json').read_text(encoding='utf-8'))['selected']['tree']
        H5 = {"c_min": 20, "exec": "atcsr", "k_tr": 2.0, "hard": True, "stay": True, "wait_off_min": 10,
              "urgent_h": 2, "urgent_idle_only": True}
        A4 = PROTO['amendment_4']
        B = A4.get('prioodd_B', 20.0)
        LIT = json.dumps({'lit_seconds': A4['plan_A']['lit_seconds']})
        CAND_RT = {'hyb5': H5, 'F3_gp': dict(H5, exec='gp', gp_expr=sel),
                   'F1_B20': dict(H5, load_release_h=B), 'hyb6_e1': dict(H5, eff_g=1.0)}
        F4 = dict(H5, lit_seconds=A4['plan_A']['lit_seconds'])

        def grid_for(pairs, cands, outdir):
            timed, rules = [], []
            for g, sd in pairs:
                timed += jobs_for([g], [sd], ['resched-SA'], {t: o for t, o in CAND_RT.items() if t in cands})
                timed += [(g, sd, pol, LIT, 'x20') for pol in ('srp', 'twophase')]
                if 'F4' in cands:
                    timed += [(g, sd, 'hybtp', json.dumps(F4), 'F4')]
                rules += [(g, sd, pol, '{}', '') for pol in ('atcs', 'nexperia', 'spt', 'edd')]
                rules += [(g, sd, 'prioodd', json.dumps({'bound_h': B}), 'B')]
                if 'gp_rule' in cands:
                    rules += [(g, sd, 'gprule', json.dumps({'gp_expr': sel}), 'sel')]
            run_grid(timed, outdir, parallel=3)          # wall-clock budgets: low load
            run_grid(rules, outdir, parallel=6)

        elim_file = L / 'results_v3/val_elimination.json'
        if cmd == 'validate':
            out = L / 'results_v3/parts_val'
            insts = PROTO['dev_instances']
            cands = ['hyb5', 'F3_gp', 'gp_rule', 'F1_B20', 'hyb6_e1', 'F4']
            grid_for([(i, 104) for i in insts], cands, out)            # stage 1: first 3 pairs
            merge(out, L / 'results_v3/sim2_val.csv')
            rows = list(csv.DictReader((L / 'results_v3/sim2_val.csv').open(encoding='utf-8')))
            opp = ['atcs', 'nexperia', 'spt', 'edd', 'prioodd:B', 'srp:x20', 'twophase:x20', 'resched-SA']
            label = {'hyb5': 'resched-RT:hyb5', 'F3_gp': 'resched-RT:F3_gp', 'gp_rule': 'gprule:sel',
                     'F1_B20': 'resched-RT:F1_B20', 'hyb6_e1': 'resched-RT:hyb6_e1', 'F4': 'hybtp:F4'}

            def mean(pol, kpi):
                v = [float(r[kpi]) for r in rows if r['policy'] == pol]
                return sum(v) / len(v) if v else None
            core = [('lots', 1), ('tardy_lots', -1), ('transfers', -1), ('transfer_wait_h', -1)]
            report, keep = {}, []
            for c in cands:
                worst = {}
                for kpi, sign in core:
                    vals = [mean(o, kpi) for o in opp if mean(o, kpi) is not None]
                    best = max(vals) if sign > 0 else min(vals)
                    mine = mean(label[c], kpi)
                    gap = (best - mine) / best if sign > 0 else (mine - best) / max(best, 1e-9)
                    worst[kpi] = round(100 * gap, 2)
                out_c = any(g > 5.0 for g in worst.values()) and c != 'hyb5'
                report[c] = dict(gap_vs_best_opponent_pct=worst, eliminated_early=out_c)
                if not out_c:
                    keep.append(c)
            # candidate-vs-candidate dominance (added after partial seed-104 results; hyb5 always kept)
            means = {c: {kpi: mean(label[c], kpi) for kpi, _ in core} for c in cands}
            dominated = {}
            for c in list(keep):
                if c == 'hyb5':
                    continue
                for d2 in cands:
                    if d2 == c:
                        continue
                    no_better = all((means[c][k] <= means[d2][k]) if sg > 0 else (means[c][k] >= means[d2][k])
                                    for k, sg in core)
                    clear = any(((means[d2][k] - means[c][k]) / max(abs(means[d2][k]), 1e-9) > 0.02) if sg > 0 else
                                ((means[c][k] - means[d2][k]) / max(abs(means[d2][k]), 1e-9) > 0.02) for k, sg in core)
                    if no_better and clear:
                        dominated[c] = d2
                        break
            for c, d2 in dominated.items():
                report[c]['dominated_by'] = d2
                keep.remove(c)
            report['_means_seed104'] = means
            elim_file.write_text(json.dumps(dict(stage='layer 1, seed 104 (first 3 pairs)', candidates=report,
                                                 survivors=keep), indent=1), encoding='utf-8')
            print('early elimination:', json.dumps(report), flush=True)
            grid_for([(i, 105) for i in insts], keep, out)              # stage 2: opponents + survivors
            merge(out, L / 'results_v3/sim2_val.csv')
        else:
            if 'layer_2_skipped' in A4:
                print('layer 2 skipped by amendment 4:', A4['layer_2_skipped'][:120], flush=True)
                raise SystemExit(0)
            from lithoplanner.genfactory import FACTORIES
            keep = json.loads(elim_file.read_text(encoding='utf-8'))['survivors']
            out = L / 'results_v3/parts_gen'
            grid_for([(f['name'], f['seed']) for f in FACTORIES], keep, out)
            merge(out, L / 'results_v3/sim2_gen.csv')
    elif cmd == 'select-final':
        # amendment 4 final_selection on layer 1 (seeds 104 + 105)
        rows = list(csv.DictReader((L / 'results_v3/sim2_val.csv').open(encoding='utf-8')))
        cell = {}
        for r in rows:
            cell.setdefault((r['instance'], r['seed']), {})[r['policy']] = r
        pairs = sorted(k for k in cell if k[1] in ('104', '105'))
        opp = ['atcs', 'nexperia', 'spt', 'edd', 'prioodd:B', 'srp:x20', 'twophase:x20', 'resched-SA']
        cand = {'hyb5': 'resched-RT:hyb5', 'F3_gp': 'resched-RT:F3_gp', 'F1_B20': 'resched-RT:F1_B20',
                'hyb6_e1': 'resched-RT:hyb6_e1'}
        def m(pol, k):
            v = [float(cell[q][pol][k]) for q in pairs if pol in cell[q]]
            return sum(v) / len(v), len(v)
        core = [('lots', 1), ('tardy_lots', -1), ('transfers', -1), ('transfer_wait_h', -1)]
        guards = ['wtard_wafer_h', 'overdue_unfinished']
        res = {}
        for c, pol in cand.items():
            mv, n = m(pol, 'lots')
            if n != len(pairs):
                res[c] = dict(note=f'only {n} of {len(pairs)} pairs'); continue
            chk = {}
            for k, sg in core:
                best = (max if sg > 0 else min)(m(o, k)[0] for o in opp)
                me = m(pol, k)[0]
                chk[k] = round(100 * ((best - me) / best if sg > 0 else (me - best) / max(best, 1e-9)), 2)
            for k in guards:
                ref = m('atcs', k)[0]
                chk[k] = round(100 * (m(pol, k)[0] - ref) / max(ref, 1e-9), 2)
            ok = all(v <= 1.0 for v in chk.values())
            sc = []
            for q in pairs:
                r, at, nx = cell[q][pol], cell[q]['atcs'], cell[q]['nexperia']
                f = lambda a_, b_: float(a_) / max(float(b_), 1e-9) - 1
                sc.append(-f(r['lots'], at['lots']) + f(r['tardy_lots'], at['tardy_lots']) +
                          f(r['wtard_wafer_h'], at['wtard_wafer_h']) + 0.5 * f(r['transfers'], nx['transfers']) +
                          0.5 * f(r['transfer_wait_h'], nx['transfer_wait_h']))
            res[c] = dict(worse_than_ref_pct=chk, passes=ok, composite=round(sum(sc) / len(sc), 4))
        passing = sorted((c for c in res if res[c].get('passes')), key=lambda c: res[c]['composite'])
        primary = passing[0] if passing else 'hyb5'
        secondary = passing[1] if len(passing) > 1 and res[passing[1]]['composite'] - res[primary]['composite'] <= 0.05 else None
        out = dict(pairs=pairs, candidates=res, primary=primary, secondary=secondary, passing=passing)
        (L / 'results_v3/final_selection.json').write_text(json.dumps(out, indent=1), encoding='utf-8')
        print(json.dumps(out, indent=1))
    elif cmd == 'test-final2':
        # amendment 4 final test: 7 test snapshots x seeds 201-203, from scratch (results_v3/parts_test4)
        sel = json.loads((L / 'results_v3/final_selection.json').read_text(encoding='utf-8'))
        gp_tree = json.loads((L / 'results_v3/gp/selected_rule.json').read_text(encoding='utf-8'))['selected']['tree']
        H5 = {"c_min": 20, "exec": "atcsr", "k_tr": 2.0, "hard": True, "stay": True, "wait_off_min": 10,
              "urgent_h": 2, "urgent_idle_only": True}
        A4 = PROTO['amendment_4']
        B = A4.get('prioodd_B', 20.0)
        CAND = {'hyb5': H5, 'F3_gp': dict(H5, exec='gp', gp_expr=gp_tree), 'F1_B20': dict(H5, load_release_h=B),
                'hyb6_e1': dict(H5, eff_g=1.0)}
        grid = {'hyb5': H5, sel['primary']: CAND[sel['primary']], 'c20': dict(c_min=20)}
        if sel.get('secondary'):
            grid[sel['secondary']] = CAND[sel['secondary']]
        LIT = json.dumps({'lit_seconds': A4['plan_A']['lit_seconds']})
        seeds = [201, 202, 203]
        insts = PROTO['test_instances']
        timed = jobs_for(insts, seeds, ['resched-SA', 'resched-GA'], grid)
        timed += [(i, sd, pol, LIT, 'x20') for sd in seeds for i in insts for pol in ('srp', 'twophase')]
        rules = [(i, sd, pol, '{}', '') for sd in seeds for i in insts for pol in ('atcs', 'nexperia', 'spt', 'edd')]
        rules += [(i, sd, 'prioodd', json.dumps({'bound_h': B}), 'B') for sd in seeds for i in insts]
        out = L / 'results_v3/parts_test4'
        import threading
        th = threading.Thread(target=run_grid, args=(rules, out), kwargs=dict(parallel=3))
        th.start()                                   # rule methods use the remaining threads
        run_grid(timed, out, parallel=3)             # timed methods: 3 x (1 + 4 workers)
        th.join()
        merge(out, L / 'results_v3/sim2_test4.csv')
    elif cmd == 'rho75':
        # POST-TEST sensitivity: lighter load rho = 0.75 on the 7 test snapshots, seed 201 only
        sel = json.loads((L / 'results_v3/final_selection.json').read_text(encoding='utf-8'))
        gp_tree = json.loads((L / 'results_v3/gp/selected_rule.json').read_text(encoding='utf-8'))['selected']['tree']
        H5 = {"c_min": 20, "exec": "atcsr", "k_tr": 2.0, "hard": True, "stay": True, "wait_off_min": 10,
              "urgent_h": 2, "urgent_idle_only": True}
        A4 = PROTO['amendment_4']
        CAND = {'hyb5': H5, 'F3_gp': dict(H5, exec='gp', gp_expr=gp_tree)}
        LIT = json.dumps({'lit_seconds': A4['plan_A']['lit_seconds']})
        insts, seeds = PROTO['test_instances'], [201]
        ex = ['--arrival', json.dumps({'rho': 0.75})]
        timed = jobs_for(insts, seeds, ['resched-SA'], {k: CAND[k] for k in ('hyb5', sel['primary'])})
        timed += [(i, sd, pol, LIT, 'x20') for sd in seeds for i in insts for pol in ('srp', 'twophase')]
        rules = [(i, sd, pol, '{}', '') for sd in seeds for i in insts for pol in ('atcs', 'nexperia', 'spt', 'edd')]
        rules += [(i, sd, 'prioodd', json.dumps({'bound_h': A4.get('prioodd_B', 20.0)}), 'B') for sd in seeds for i in insts]
        out = L / 'results_v3/parts_rho75'
        import threading
        th = threading.Thread(target=run_grid, args=(rules, out), kwargs=dict(parallel=3, extra_args=ex))
        th.start()
        run_grid(timed, out, parallel=3, extra_args=ex)
        th.join()
        merge(out, L / 'results_v3/sim2_rho75.csv')
    elif cmd in ('a5-dev', 'a5-select', 'a5-test'):
        L5 = L / 'results_v5'
        L5.mkdir(exist_ok=True)
        H5 = {"c_min": 20, "exec": "atcsr", "k_tr": 2.0, "hard": True, "stay": True, "wait_off_min": 10,
              "urgent_h": 2, "urgent_idle_only": True}
        f3_tree = json.loads((L / 'results_v3/gp/selected_rule.json').read_text(encoding='utf-8'))['selected']['tree']
        CAND = {f'F5_X{x}': dict(H5, exec='rtd', hot_h=float(x)) for x in (0, 2, 4)}
        CAND['F5b_X2'] = dict(H5, exec='rtd', hot_h=2.0, cr_tier=True)
        for w in (0.05, 0.2, 1.0):
            CAND[f'F3c_w{w:g}'] = dict(H5, exec='gp', gp_expr=f3_tree, gp_smooth_w=w)
        for s0 in (8.0, 24.0):
            for w in (0.02, 0.1):
                CAND[f'F3d_s{s0:g}_w{w:g}'] = dict(H5, exec='gp', gp_expr=f3_tree, gp_smooth_w=w, gp_smooth_s0=s0)
        gp3f = L5 / 'gp3/selected_rule.json'
        if gp3f.exists():
            CAND['GP3'] = dict(H5, exec='gp', gp_overdue_first=True,
                               gp_expr=json.loads(gp3f.read_text(encoding='utf-8'))['selected']['tree'])
        REF = {'F3_gp': dict(H5, exec='gp', gp_expr=f3_tree), 'hyb5': H5,
               'F3b': dict(H5, exec='gp', gp_expr=f3_tree, gp_overdue_first=True)}
        if cmd == 'a5-dev':
            seeds = json.loads(sys.argv[2])
            only = json.loads(sys.argv[3]) if len(sys.argv) > 3 else None
            grid = {k: v for k, v in {**CAND, **REF}.items() if only is None or k in only}
            timed = jobs_for(PROTO['dev_instances'], seeds, [], grid)
            rules = [(i, sd, pol, '{}', '') for sd in seeds for i in PROTO['dev_instances'] for pol in ('atcs', 'nexperia')]
            import threading
            th = threading.Thread(target=run_grid, args=(rules, L5 / 'parts_dev5'), kwargs=dict(parallel=1))
            th.start()
            run_grid(timed, L5 / 'parts_dev5', parallel=3)
            th.join()
            merge(L5 / 'parts_dev5', L5 / 'sim2_dev5.csv')
        elif cmd == 'a5-select':
            rows = [r for r in csv.DictReader((L5 / 'sim2_dev5.csv').open(encoding='utf-8')) if r['seed'] in ('106', '107')]
            cell = {}
            for r in rows:
                r['ontime_share'] = (float(r['lots']) - float(r['late_done'])) / max(1.0, float(r['lots']))
                cell.setdefault((r['instance'], r['seed']), {})[r['policy']] = r
            pairs = sorted(cell)
            def mean(pol, k):
                v = [float(cell[q][pol][k]) for q in pairs if pol in cell[q]]
                return sum(v) / len(v) if len(v) == len(pairs) else None
            res = {}
            for c in CAND:
                pol = 'resched-RT:' + c
                if mean(pol, 'lots') is None:
                    continue
                viol = {}
                for k, sg in (('ontime_share', 1), ('wtard_wafer_h', -1), ('overdue_unfinished', -1)):
                    a_ = mean('atcs', k)
                    worse = 100 * ((a_ - mean(pol, k)) / a_ if sg > 0 else (mean(pol, k) - a_) / max(a_, 1e-9))
                    viol[k] = round(worse, 2)
                res[c] = dict(tier1_worse_than_atcs_pct=viol, passes=all(v <= 1.0 for v in viol.values()),
                              lots=mean(pol, 'lots'), mean_wait_h=mean(pol, 'mean_wait_h'), transfers=mean(pol, 'transfers'))
            passing = [c for c in res if res[c]['passes']]
            def lex_better(a_, b_):
                for k, sg in (('lots', 1), ('mean_wait_h', -1)):
                    rel = (res[a_][k] - res[b_][k]) / max(abs(res[b_][k]), 1e-9) * sg
                    if abs(rel) > 0.02:
                        return rel > 0
                return res[a_]['transfers'] < res[b_]['transfers']
            if passing:
                primary = passing[0]
                for c in passing[1:]:
                    if lex_better(c, primary):
                        primary = c
            else:
                primary = min(res, key=lambda c: (sum(v > 1.0 for v in res[c]['tier1_worse_than_atcs_pct'].values()),
                                                  sum(max(0, v) for v in res[c]['tier1_worse_than_atcs_pct'].values())))
            out = dict(pairs=pairs, candidates=res, passing=passing, primary=primary, primary_passes=bool(passing))
            (L5 / 'selection5.json').write_text(json.dumps(out, indent=1), encoding='utf-8')
            print(json.dumps(out, indent=1))
        else:
            sel = json.loads((L5 / 'selection5.json').read_text(encoding='utf-8'))['primary']
            insts, seeds = PROTO['test_instances'], [211]
            LIT = json.dumps({'lit_seconds': PROTO['amendment_4']['plan_A']['lit_seconds']})
            timed = jobs_for(insts, seeds, [], {sel: CAND[sel], 'F3_gp': REF['F3_gp'], 'hyb5': REF['hyb5']})
            timed += [(i, sd, pol, LIT, 'x20') for sd in seeds for i in insts for pol in ('srp', 'twophase')]
            rules = [(i, sd, pol, '{}', '') for sd in seeds for i in insts for pol in ('atcs', 'nexperia', 'spt', 'edd')]
            rules += [(i, sd, 'prioodd', json.dumps({'bound_h': PROTO['amendment_4'].get('prioodd_B', 20.0)}), 'B')
                      for sd in seeds for i in insts]
            import threading
            th = threading.Thread(target=run_grid, args=(rules, L5 / 'parts_test5'), kwargs=dict(parallel=1))
            th.start()
            run_grid(timed, L5 / 'parts_test5', parallel=3)
            th.join()
            merge(L5 / 'parts_test5', L5 / 'sim2_test5.csv')
    elif cmd == 'a6-test':
        # amendment 6: seeds 212, 213 on the 7 test snapshots, F3d frozen, same parameters as a5-test
        L5 = L / 'results_v5'
        H5 = {"c_min": 20, "exec": "atcsr", "k_tr": 2.0, "hard": True, "stay": True, "wait_off_min": 10,
              "urgent_h": 2, "urgent_idle_only": True}
        f3_tree = json.loads((L / 'results_v3/gp/selected_rule.json').read_text(encoding='utf-8'))['selected']['tree']
        grid = {'F3d_s8_w0.1': dict(H5, exec='gp', gp_expr=f3_tree, gp_smooth_w=0.1, gp_smooth_s0=8.0),
                'F3_gp': dict(H5, exec='gp', gp_expr=f3_tree), 'hyb5': H5}
        insts, seeds = PROTO['test_instances'], [212, 213]
        timed = jobs_for(insts, seeds, [], grid)
        rules = [(i, sd, pol, '{}', '') for sd in seeds for i in insts for pol in ('atcs', 'nexperia', 'spt', 'edd')]
        rules += [(i, sd, 'prioodd', json.dumps({'bound_h': PROTO['amendment_4'].get('prioodd_B', 20.0)}), 'B')
                  for sd in seeds for i in insts]
        import threading
        th = threading.Thread(target=run_grid, args=(rules, L5 / 'parts_test6'), kwargs=dict(parallel=1))
        th.start()
        run_grid(timed, L5 / 'parts_test6', parallel=3)
        th.join()
        merge(L5 / 'parts_test6', L5 / 'sim2_test6.csv')
    elif cmd == 'merge':
        merge(L / sys.argv[2], L / sys.argv[3])
    else:
        raise SystemExit(cmd)
