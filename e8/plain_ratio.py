"""The price of plainness against the size of a cover: the minimum loss of the plain designs (unit weights) is compared
with the size of a non-redundant cover times the minimum loss, on random schemata with positive loss, five or six
attributes and covers of at most eight FDs. A schema is skipped if it has more than 16 minimal FDs or if a search exceeds
2,000 closure tables. The first lines are the schemata of the paper: the one with ratio four, and the family with
polynomial covers (B -> A, P_i -> Q_i, Q_i -> P_i, BP -> E, APE -> B) for m = 1, 2, 3, whose plain loss is min(2^m, m + 2).

usage: python e8/plain_ratio.py e8 <schemata> [processes]
"""
import sys, random; sys.path.insert(0, sys.argv[1])
from minloss import *
from multiprocessing import Pool


def cover(N, F):
    """a left-reduced, non-redundant cover of F"""
    cl = table(N, F)
    G = []
    for X, a in F:
        for b in range(N):
            if (X >> b) & 1 and (cl[X & ~(1 << b)] >> a) & 1:
                X &= ~(1 << b)
        if (X, a) not in G:
            G.append((X, a))
    for f in list(G):
        H = [g for g in G if g != f]
        if (table(N, H)[f[0]] >> f[1]) & 1:
            G = H
    return G


def losses(N, F):
    G = cover(N, F)
    if len(G) > 8 or len(minimal_fds(N, table(N, G))) > 16:
        return None
    try:
        full = solve(N, G, limit=2000)[0]
        return (len(G), full, solve(N, G, mode="plain")[0]) if full else None
    except RuntimeError:
        return None


def inst(seed):
    rng = random.Random(seed)
    N, F = rng.randint(5, 6), []
    for _ in range(rng.randint(3, 9)):
        X = 0
        for a in rng.sample(range(N), rng.choice([1, 2, 2, 3])):
            X |= 1 << a
        a = rng.randrange(N)
        if not (X >> a) & 1:
            F.append((X, a))
    r = losses(N, F)
    return (seed,) + r if r else None


def family(m):
    """(m, number of minimal FDs, loss, plain loss) of the schema with the attributes A, B, E, P_1, Q_1, ..., P_m, Q_m"""
    N, P = 3 + 2 * m, sum(1 << (3 + 2 * i) for i in range(m))
    F = [(2, 0), (2 | P, 2), (1 | 4 | P, 1)]
    for i in range(m):
        F += [(1 << (3 + 2 * i), 4 + 2 * i), (1 << (4 + 2 * i), 3 + 2 * i)]
    full, _, Sa = solve(N, F, maxk=1)
    return m, len(Sa), full, solve(N, F, mode="plain", maxk=5)[0]


if __name__ == "__main__":
    f = parse("ABCDEF", ["DE->A", "F->E", "BCD->F", "A->B", "F->C"])
    print("DE->A, F->E, BCD->F, A->B, F->C: cover %d, loss %d, plain loss %d" % losses(*f), flush=True)
    with Pool(3) as pool:
        for r in pool.imap(family, (1, 2, 3)):
            print("family with m = %d: %d minimal FDs, loss %d, plain loss %d" % r, flush=True)
    goal, out, seeds, step = int(sys.argv[2]), [], 0, 2000
    with Pool(int(sys.argv[3]) if len(sys.argv) > 3 else 12) as pool:
        while len(out) < goal:
            out += [r for r in pool.map(inst, range(seeds, seeds + step), chunksize=10) if r]
            seeds += step
            print("seeds %d, schemata %d" % (seeds, len(out)), file=sys.stderr, flush=True)
    out = out[:goal]
    print("schemata %d, plain loss above the loss in %d, largest ratio %.2f, largest plain loss / (cover * loss) %.3f"
          % (len(out), sum(1 for r in out if r[3] > r[2]), max(r[3] / r[2] for r in out), max(r[3] / (r[1] * r[2]) for r in out)))
