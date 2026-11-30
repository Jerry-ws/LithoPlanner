"""Final-test analysis (amendment 4). Run only after the test grid has finished.

    python lithoplanner/analyze_test4.py results_v3/sim2_test4.csv --md results_v3/test4_summary.md

Reports, for the primary candidate (from results_v3/final_selection.json) and for hyb5:
 1. amendment-4 final criterion: 4 core KPIs vs every opponent, strict (0 %) and 1 % margin,
    pair-level exact sign test (21 snapshot x seed pairs) and snapshot-level sign test on
    seed means (7 independent units; smallest possible two-sided p = 0.0156);
 2. guard KPIs (wafer-weighted tardiness, overdue-unfinished) vs ATCS;
 3. amendment-3 interval-reward score = lots - tardy - (5 x transfers + transfer-wait minutes)
    / mean lot minutes, per pair, with snapshot-level sign tests;
 4. POST-TEST sensitivity (all combinations listed): transfer cost c in {1,3,5,10} min x
    tardiness weight w in {0.5,1,2} x setup time counted or not:
        score = lots - w * tardy - (c * transfers + wait_min [+ setup_min]) / mean lot minutes
 5. POST-HOC EXPLORATORY: per-snapshot results ordered by initial WIP size (not a
    conclusion and not used for any selection).
"""
import argparse
import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
from scipy import stats

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from lithoplanner.core import SCALE, load  # noqa: E402
from lithoplanner.paper import min_proc  # noqa: E402

DATA = ROOT / 'external/lithography_instances/10_real_world_instances'
CACHE = ROOT / 'lithoplanner/.cache'
CORE = [('lots', 1), ('tardy_lots', -1), ('transfers', -1), ('transfer_wait_h', -1)]
GUARD = ['wtard_wafer_h', 'overdue_unfinished']
LABEL = {'hyb5': 'resched-RT:hyb5', 'F3_gp': 'resched-RT:F3_gp', 'F1_B20': 'resched-RT:F1_B20',
         'hyb6_e1': 'resched-RT:hyb6_e1'}


def sign_p(g, b):
    return stats.binomtest(int(g), int(g + b), 0.5).pvalue if g + b else 1.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('csv')
    ap.add_argument('--md')
    ap.add_argument('--focals', nargs='+', help='policy labels to analyse (default: amendment-4 selection + hyb5)')
    a = ap.parse_args()
    rows = list(csv.DictReader((ROOT / 'lithoplanner' / a.csv).open(encoding='utf-8')))
    cell = defaultdict(dict)
    for r in rows:
        cell[(r['instance'], r['seed'])][r['policy']] = r
    pols = sorted({r['policy'] for r in rows})
    if a.focals:
        focals = a.focals
    else:
        sel = json.loads((ROOT / 'lithoplanner/results_v3/final_selection.json').read_text(encoding='utf-8'))
        focals = [LABEL[sel['primary']]] + ([LABEL[sel['secondary']]] if sel.get('secondary') else [])
        if LABEL['hyb5'] not in focals:
            focals.append(LABEL['hyb5'])
    opps = [p for p in pols if p not in focals]
    insts = sorted({k[0] for k in cell})
    lot_min, wip0, waf = {}, {}, {}
    for n in insts:
        inst = load(DATA / f'{n}.xlsx', CACHE)
        lot_min[n] = np.mean([min_proc(inst, j) for j in inst.jobs]) / SCALE / 60
        waf[n] = np.mean([inst.jobs[j][1] for j in inst.jobs])
        wip0[n] = len(inst.jobs)
    out = [f'# Final test (amendment 4): {a.csv}', '',
           f'{len(cell)} snapshot x seed pairs over {len(insts)} test snapshots. Primary candidate: '
           f'**{focals[0]}**; also reported: {", ".join(focals[1:])}. Opponents: {", ".join(opps)}.', '']

    def pairvals(pol, k):
        return {q: float(cell[q][pol][k]) for q in cell if pol in cell[q]}

    out += ['## Means per policy', '',
            '| policy | lots | tardy lots | transfers | transfer wait (h) | wafer-weighted tardiness | overdue unfinished | setup (h) |',
            '|---|---|---|---|---|---|---|---|']
    for p in pols:
        m = lambda k: np.mean(list(pairvals(p, k).values()))
        out.append(f"| {p} | {m('lots'):.1f} | {m('tardy_lots'):.1f} | {m('transfers'):.0f} | {m('transfer_wait_h'):.2f} | "
                   f"{m('wtard_wafer_h'):.0f} | {m('overdue_unfinished'):.1f} | {m('setup_h'):.1f} |")
    verdicts = {}
    for f in focals:
        out += ['', f'## {f}: final criterion vs every opponent', '',
                '| opponent | ' + ' | '.join(f'{k}: change, pairs b/t/w, sign p, snapshots b/t/w, p' for k, _ in CORE) +
                ' | strict (0 %) | 1 % margin |', '|' + '---|' * (len(CORE) + 3)]
        win0 = win1 = True
        for o in opps:
            cells, nw0, nw1, sig = [], True, True, False
            for k, sg in CORE:
                x, y = pairvals(f, k), pairvals(o, k)
                qs = sorted(set(x) & set(y))
                d = np.array([x[q] - y[q] for q in qs])
                good = int((d * sg > 0).sum())
                bad = int((d * sg < 0).sum())
                rel = 100 * np.mean([(x[q] - y[q]) / max(abs(y[q]), 1e-9) for q in qs])
                by = defaultdict(list)
                for q, dd in zip(qs, d):
                    by[q[0]].append(dd)
                ds = np.array([np.mean(v) for v in by.values()])
                gs, bs = int((ds * sg > 0).sum()), int((ds * sg < 0).sum())
                ps = sign_p(good, bad)
                worse = -rel * sg
                nw0 &= worse <= 0
                nw1 &= worse <= 1.0
                sig |= ps < 0.05 and good > bad
                cells.append(f'{rel:+.1f}%, {good}/{len(d) - good - bad}/{bad}, p={ps:.2g}, {gs}/{len(ds) - gs - bs}/{bs}, '
                             f'p={sign_p(gs, bs):.2g}')
            w0, w1 = nw0 and sig, nw1 and sig
            win0 &= w0
            win1 &= w1
            out.append(f'| {o} | ' + ' | '.join(cells) + f" | {'win' if w0 else 'no'} | {'win' if w1 else 'no'} |")
        g_ok = []
        for k in GUARD:
            x, y = pairvals(f, k), pairvals('atcs', k)
            qs = sorted(set(x) & set(y))
            rel = 100 * (np.mean([x[q] for q in qs]) - np.mean([y[q] for q in qs])) / max(np.mean([y[q] for q in qs]), 1e-9)
            g_ok.append((k, rel))
        out.append('')
        out.append('Guard KPIs vs ATCS (mean relative difference; must be <= +1 %): ' +
                   ', '.join(f'{k} {v:+.1f}%' for k, v in g_ok))
        guard_pass = all(v <= 1.0 for _, v in g_ok)
        verdicts[f] = dict(strict=bool(win0 and guard_pass), margin1=bool(win1 and guard_pass))
        out.append(f"\n**Verdict {f}: strict = {'WIN' if verdicts[f]['strict'] else 'NOT A WIN'}, "
                   f"1 % margin = {'WIN' if verdicts[f]['margin1'] else 'NOT A WIN'}** (guards {'pass' if guard_pass else 'FAIL'})")

    # fab-style tiered KPI view (POST-TEST presentation, requested after the test started)
    for r in rows:
        r['ontime_share'] = (float(r['lots']) - float(r['late_done'])) / max(1.0, float(r['lots']))
    tiers = [('Tier 1 delivery', [('ontime_share', 1), ('tardy_lots', -1), ('wtard_wafer_h', -1)]),
             ('Tier 2 output & cycle time', [('wafers', 1), ('mean_wait_h', -1), ('wip_end', -1)]),
             ('Tier 3 resource cost', [('setup_h', -1), ('transfers', -1), ('transfer_wait_h', -1)])]
    out += ['', '## Fab-style tiered KPIs (POST-TEST presentation)', '',
            'On-time share = completed lots that finished by their due date / completed lots (the simulator has no '
            'separate OTD over due lots). Reading rule: compare Tier 1 first; a tier is a tie when every KPI in it is '
            'within 2 %; only then look at the next tier. "mixed" = some KPI more than 2 % better and another more than '
            '2 % worse in the same tier (a trade-off; the reading stops there).', '',
            '| policy | ' + ' | '.join(k for _, ks in tiers for k, _ in ks) + ' |', '|' + '---|' * (1 + sum(len(ks) for _, ks in tiers))]
    for p in pols:
        vals = []
        for _, ks in tiers:
            for k, _ in ks:
                v = np.mean([float(cell[q][p][k]) for q in cell if p in cell[q]])
                vals.append(f'{v:.3f}' if k == 'ontime_share' else (f'{v:.2f}' if abs(v) < 100 else f'{v:.0f}'))
        out.append(f'| {p} | ' + ' | '.join(vals) + ' |')
    out += ['', '| focal vs opponent | Tier 1 | Tier 2 | Tier 3 | lexicographic reading |', '|---|---|---|---|---|']
    for f in focals:
        for o in [p_ for p_ in pols if p_ != f]:
            verdict, cells = None, []
            for name, ks in tiers:
                better = worse = False
                parts = []
                for k, sg in ks:
                    mf = np.mean([float(cell[q][f][k]) for q in cell if f in cell[q] and o in cell[q]])
                    mo = np.mean([float(cell[q][o][k]) for q in cell if f in cell[q] and o in cell[q]])
                    rel = 100 * (mf - mo) / max(abs(mo), 1e-9) * sg
                    better |= rel > 2.0
                    worse |= rel < -2.0
                    parts.append(f'{k} {rel:+.1f}%')
                state = 'mixed' if better and worse else ('better' if better else ('worse' if worse else 'tie'))
                cells.append(f"{state} ({', '.join(parts)})")
                if verdict is None and state != 'tie':
                    verdict = f'{state} at {name}'
            out.append(f'| {f} vs {o} | ' + ' | '.join(cells) + f" | {verdict or 'tie on all tiers'} |")

    # amendment-3 interval-reward score and post-test sensitivity
    def score(r, inst, c=5.0, w=1.0, setup=False):
        cost = c * float(r['transfers']) + float(r['transfer_wait_h']) * 60 + (float(r['setup_h']) * 60 if setup else 0)
        return float(r['lots']) - w * float(r['tardy_lots']) - cost / lot_min[inst]
    out += ['', '## Amendment-3 composite score (interval reward, c = 5 min, w = 1), snapshot-level sign test', '',
            '| focal vs | mean score diff | pairs b/t/w | snapshots b/t/w | snapshot p |', '|---|---|---|---|---|']
    for f in focals:
        for o in opps:
            qs = [q for q in cell if f in cell[q] and o in cell[q]]
            d = [score(cell[q][f], q[0]) - score(cell[q][o], q[0]) for q in qs]
            by = defaultdict(list)
            for q, dd in zip(qs, d):
                by[q[0]].append(dd)
            ds = [np.mean(v) for v in by.values()]
            g, b = sum(x > 0 for x in d), sum(x < 0 for x in d)
            gs, bs = sum(x > 0 for x in ds), sum(x < 0 for x in ds)
            out.append(f'| {f} vs {o} | {np.mean(d):+.1f} | {g}/{len(d) - g - b}/{b} | {gs}/{len(ds) - gs - bs}/{bs} | '
                       f'{sign_p(gs, bs):.3g} |')
    out += ['', '## POST-TEST sensitivity (all combinations): is the primary candidate ranked first on the mean score?', '',
            '| transfer cost (min) | tardiness weight | setup counted | rank of primary | best policy | primary - best other |',
            '|---|---|---|---|---|---|']
    for c in (0, 1, 3, 5, 10):
        for w in (0.5, 1.0, 2.0, 3.0):
            for su in (False, True):
                ms = {p: np.mean([score(cell[q][p], q[0], c, w, su) for q in cell if p in cell[q]]) for p in pols}
                order = sorted(ms, key=lambda p: -ms[p])
                f = focals[0]
                other = max(ms[p] for p in pols if p != f)
                out.append(f"| {c} | {w} | {'yes' if su else 'no'} | {order.index(f) + 1} | {order[0]} | {ms[f] - other:+.1f} |")
    named = [('practical weighting (POST-TEST): tardy x2, transfer 1 min, setup counted', 1.0, 2.0, True),
             ('tardiness first (POST-TEST, extreme): tardy x3, transfer 0 min, no setup', 0.0, 3.0, False),
             ('pre-registered (amendment 3): tardy x1, transfer 5 min, no setup', 5.0, 1.0, False)]
    for title, c, w, su in named:
        out += ['', f'## {title}', '',
                'score = lots - w x tardy - (c x transfers + transfer-wait min' + (' + setup min' if su else '') +
                ') / mean lot minutes (lot equivalents). Score differences and pair wins only (no percentages: '
                'opponent scores can be near zero or negative).', '',
                '| focal vs opponent | mean score diff (lots) | pairs win/tie/loss | snapshots win/tie/loss | snapshot sign p |',
                '|---|---|---|---|---|']
        for f in focals:
            for o in [p_ for p_ in pols if p_ != f]:
                qs = [q for q in cell if f in cell[q] and o in cell[q]]
                d = [score(cell[q][f], q[0], c, w, su) - score(cell[q][o], q[0], c, w, su) for q in qs]
                by = defaultdict(list)
                for q, dd in zip(qs, d):
                    by[q[0]].append(dd)
                ds = [np.mean(v) for v in by.values()]
                g, b = sum(x > 0 for x in d), sum(x < 0 for x in d)
                gs, bs = sum(x > 0 for x in ds), sum(x < 0 for x in ds)
                out.append(f'| {f} vs {o} | {np.mean(d):+.1f} | {g}/{len(d) - g - b}/{b} | {gs}/{len(ds) - gs - bs}/{bs} | '
                           f'{sign_p(gs, bs):.3g} |')
    def full_practical(r, n):
        return (float(r['lots']) - 2 * float(r['tardy_lots']) - float(r['overdue_unfinished'])
                - 0.5 * float(r['wtard_wafer_h']) / waf[n] / 24
                - (float(r['transfers']) + float(r['transfer_wait_h']) * 60 + float(r['setup_h']) * 60) / lot_min[n])
    out += ['', '## Full practical weighting (POST-TEST, defined after the results were seen)', '',
            'score = lots - 2 tardy - 1 overdue-unfinished - 0.5 (wafer-weighted tardiness / mean wafers per lot / 24) '
            '- (1 min x transfers + transfer-wait min + setup min) / mean lot minutes (lot equivalents)', '',
            '| focal vs opponent | mean score diff (lots) | pairs win/tie/loss | snapshots win/tie/loss | snapshot sign p |',
            '|---|---|---|---|---|']
    for f in focals:
        for o in [p_ for p_ in pols if p_ != f]:
            qs = [q for q in cell if f in cell[q] and o in cell[q]]
            d = [full_practical(cell[q][f], q[0]) - full_practical(cell[q][o], q[0]) for q in qs]
            by = defaultdict(list)
            for q, dd in zip(qs, d):
                by[q[0]].append(dd)
            ds = [np.mean(v) for v in by.values()]
            g, b = sum(x > 0 for x in d), sum(x < 0 for x in d)
            gs, bs = sum(x > 0 for x in ds), sum(x < 0 for x in ds)
            out.append(f'| {f} vs {o} | {np.mean(d):+.1f} | {g}/{len(d) - g - b}/{b} | {gs}/{len(ds) - gs - bs}/{bs} | '
                       f'{sign_p(gs, bs):.3g} |')
    out += ['', '## POST-HOC EXPLORATORY: per snapshot by initial WIP size (not a conclusion, not used for selection)', '',
            '| snapshot | initial WIP | ' + ' | '.join(f'{focals[0]} - best opponent: {k}' for k, _ in CORE) + ' |',
            '|' + '---|' * (len(CORE) + 2)]
    for n in sorted(insts, key=lambda n: wip0[n]):
        qs = [q for q in cell if q[0] == n]
        cells = []
        for k, sg in CORE:
            mf = np.mean([float(cell[q][focals[0]][k]) for q in qs])
            mo = [np.mean([float(cell[q][o][k]) for q in qs if o in cell[q]]) for o in opps
                  if any(o in cell[q] for q in qs)]
            best = max(mo) if sg > 0 else min(mo)
            cells.append(f'{100 * (mf - best) / max(abs(best), 1e-9):+.1f}%')
        out.append(f'| {n} | {wip0[n]} | ' + ' | '.join(cells) + ' |')
    text = '\n'.join(out) + '\n'
    if a.md:
        (ROOT / 'lithoplanner' / a.md).write_text(text, encoding='utf-8')
    sys.stdout.reconfigure(encoding='utf-8')
    print(text)
    print(json.dumps(verdicts))


if __name__ == '__main__':
    main()
