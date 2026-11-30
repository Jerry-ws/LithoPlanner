"""GP tree operations (no simulation).  python -m pytest lithoplanner/test_gp.py -q"""
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lithoplanner import gp  # noqa: E402


def test_seeds_compile_and_evaluate():
    for t in gp.SEEDS:
        f = gp.compile_rule(t)
        v = f(P=0.5, EFF=0.8, SLACK=-1.0, SETUP=0.1, MOVES=1, HAND=0.05, WAIT=3.0, CONG=4)
        assert isinstance(v, float) or isinstance(v, int)


def test_protected_division():
    f = gp.compile_rule(['pdiv', '1', ['sub', 'P', 'P']])
    assert f(P=1, EFF=1, SLACK=0, SETUP=0, MOVES=0, HAND=0, WAIT=0, CONG=0) == 1.0


def test_variation_respects_depth_limit():
    rng = random.Random(3)
    pop = [gp.rand_tree(rng, rng.randint(2, gp.MAX_DEPTH), full=True) for _ in range(50)]
    for _ in range(300):
        a, b = rng.sample(pop, 2)
        c = gp.mutate(gp.crossover(a, b, rng), rng)
        assert gp.depth(c) <= gp.MAX_DEPTH
        gp.compile_rule(c)(P=1, EFF=1, SLACK=1, SETUP=0, MOVES=0, HAND=0, WAIT=1, CONG=1)


def test_no_foreign_names_in_expressions():
    rng = random.Random(5)
    allowed = set(gp.TERMS) | set(gp.FUNCS)
    for _ in range(100):
        t = gp.rand_tree(rng, gp.MAX_DEPTH)
        names = {n for _, n in gp.nodes(t) if isinstance(n, str)}
        funcs = {n[0] for _, n in gp.nodes(t) if not isinstance(n, str)}
        assert names | funcs <= allowed
