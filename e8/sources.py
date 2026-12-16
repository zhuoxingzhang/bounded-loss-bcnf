"""Thm. Decomposition by sources beyond the part-respecting designs: random schemata with one or two sources and two
groups of two or three further attributes, where every FD has its right-hand side in a group and its left-hand side in
the group and the sources. The parts are computed as in the paper, from the minimal FDs.

  weighted   the minimum loss against the sum over the parts under random weights from 1 to 5, on schemata with positive
             loss whose sources determine attributes of at least two parts
  minimum    uncrossing for every enforceable FD set of minimum loss (unit weights): the uncritical minimal FDs X -> A
             with XA in the schema of the part of A generate an enforceable FD set with the same minimal FDs of Sigma
  random     uncrossing for random enforceable FD sets that are not of minimum loss and have minimal FDs across parts

A schema is skipped if it has more than 14 minimal FDs or if a search exceeds 2,000 closure tables.

usage: python e8/sources.py e8 weighted|minimum|random <schemata or FD sets> [processes]
"""
import sys, random; sys.path.insert(0, sys.argv[1])
from minloss import *
from multiprocessing import Pool

LIMIT, SIZE = 2000, 14


def bits(X):
    return [a for a in range(X.bit_length()) if (X >> a) & 1]


def schema(rng):
    """the number of attributes, the generating FDs"""
    ns = rng.randint(1, 2)
    sizes = [rng.randint(2, 3), rng.randint(2, 3)]
    F, k = [], ns
    for size in sizes:
        P = list(range(k, k + size))
        k += size
        for _ in range(rng.randint(2, 5)):
            L = 0
            for _ in range(rng.choice([1, 2, 2, 3])):
                L |= 1 << rng.choice(P + list(range(ns)))
            a = rng.choice(P)
            if not (L >> a) & 1:
                F.append((L, a))
    return k, F


def parts(N, mins):
    """the sources, and for every part its attributes and those of its schema (bit masks)"""
    non = 0
    for X, a in mins:
        non |= 1 << a
    comp = {a: 1 << a for a in bits(non)}
    for X, a in mins:
        m = comp[a]
        for b in bits(X & non):
            m |= comp[b]
        for b in bits(m):
            comp[b] = m
    src = ((1 << N) - 1) & ~non
    out = []
    for P in sorted(set(comp.values())):
        S = P
        for X, a in mins:
            if (P >> a) & 1:
                S |= X
        out.append((P, S))
    return src, out


def within(F, PS):
    """per FD X -> A: does XA lie in the schema of the part of A?"""
    return [next((X | 1 << a) & ~S == 0 for P, S in PS if (P >> a) & 1) for X, a in F]


def uncrosses(N, cl, mins, unc, Sa, PS):
    """None if the closed FD set has no minimal FD across parts, and otherwise whether it uncrosses"""
    if all(within(mins, PS)):
        return None
    gens = [f for f, ok in zip(unc, within(unc, PS)) if ok]
    c = table(N, gens)
    return analyse(N, c)[0] and all(((c[X] ^ cl[X]) >> a) & 1 == 0 for X, a in Sa)


def weighted(seed):
    rng = random.Random(seed)
    N, F = schema(rng)
    Sa = minimal_fds(N, table(N, F))
    src, PS = parts(N, Sa)
    cl = table(N, F)
    if len(Sa) > SIZE or sum(1 for P, S in PS if cl[src] & P) < 2:
        return None
    w = {f: rng.randint(1, 5) for f in Sa}
    try:
        whole = solve(N, F, w=lambda f: w[f], limit=LIMIT)[0]
        if whole == 0:
            return None
        total = 0
        for P, S in PS:
            keep = bits(S)
            pos = {a: i for i, a in enumerate(keep)}
            back = lambda f: (sum(1 << keep[i] for i in bits(f[0])), keep[f[1]])
            FP = [(sum(1 << pos[b] for b in bits(X)), pos[a]) for X, a in Sa if (P >> a) & 1]
            total += solve(len(keep), FP, w=lambda f: w[back(f)], limit=LIMIT)[0]
    except RuntimeError:
        return None
    return seed, whole, total


def minimum(seed):
    rng = random.Random(seed)
    N, F = schema(rng)
    Sa = minimal_fds(N, table(N, F))
    src, PS = parts(N, Sa)
    if len(Sa) > SIZE or len(PS) < 2 or analyse(N, table(N, F))[0]:
        return None
    sets = cross = bad = seen_total = 0
    for k in range(1, len(Sa) + 1):
        for D in itertools.combinations(Sa, k):
            Delta, Psi = list(D), [f for f in Sa if f not in D]
            start = table(N, Psi)
            if hits(start, Delta):
                continue
            seen, stack = {tuple(start)}, [(Psi, start)]
            while stack:
                gens, cl = stack.pop()
                ok, mins, unc, _ = analyse(N, cl)
                if ok:
                    sets += 1
                    u = uncrosses(N, cl, mins, unc, Sa, PS)
                    if u is not None:
                        cross += 1
                        bad += not u
                for X, a in Delta:
                    for Xp in weakenings(N, X, a, (1 << N) - 1):
                        if (cl[Xp] >> a) & 1:
                            continue
                        c = table(N, gens + [(Xp, a)])
                        key = tuple(c)
                        if key in seen or hits(c, Delta):
                            continue
                        seen.add(key)
                        if len(seen) > LIMIT:
                            return None
                        stack.append((gens + [(Xp, a)], c))
        if sets:
            return seed, k, sets, cross, bad
    raise AssertionError("no enforceable FD set")


def rand(seed):
    rng = random.Random(seed)
    N, F = schema(rng)
    Sa = minimal_fds(N, table(N, F))
    src, PS = parts(N, Sa)
    if len(Sa) > SIZE or len(PS) < 2 or analyse(N, table(N, F))[0]:
        return None
    try:
        least = solve(N, F, limit=LIMIT)[0]
    except RuntimeError:
        return None
    for _ in range(200):
        Delta = rng.sample(Sa, rng.randint(min(least + 1, len(Sa)), len(Sa)))
        gens = [f for f in Sa if f not in Delta]
        pool = [(Xp, a) for X, a in Delta for Xp in weakenings(N, X, a, (1 << N) - 1)]
        gens += rng.sample(pool, min(len(pool), rng.randint(1, 5)))
        cl = table(N, gens)
        if hits(cl, Delta):
            continue
        ok, mins, unc, _ = analyse(N, cl)
        if ok:
            u = uncrosses(N, cl, mins, unc, Sa, PS)
            if u is not None:
                return seed, least, len(Delta), u
    return None


if __name__ == "__main__":
    mode, goal = sys.argv[2], int(sys.argv[3])
    run = {"weighted": weighted, "minimum": minimum, "random": rand}[mode]
    out, seeds = [], 0
    with Pool(int(sys.argv[4]) if len(sys.argv) > 4 else 12) as pool:
        step = 2000
        while len(out) < goal:
            out += [r for r in pool.map(run, range(seeds, seeds + step), chunksize=10) if r]
            seeds += step
            print("seeds %d, instances %d" % (seeds, len(out)), file=sys.stderr, flush=True)
    out = out[:goal]
    if mode == "weighted":
        bad = [r for r in out if r[1] != r[2]]
        print("weighted: schemata", len(out), "mismatches", len(bad), bad[:5])
    elif mode == "minimum":
        sets, cross, bad = (sum(r[i] for r in out) for i in (2, 3, 4))
        print("minimum: schemata %d, enforceable FD sets of minimum loss %d, with minimal FDs across parts %d (%.1f%%) in %d "
              "schemata, not uncrossed %d" % (len(out), sets, cross, 100 * cross / sets, sum(1 for r in out if r[3]), bad))
    else:
        print("random: enforceable FD sets %d, not uncrossed %d" % (len(out), sum(1 for r in out if not r[3])))
