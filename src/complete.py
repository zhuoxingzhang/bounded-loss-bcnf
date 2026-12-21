r"""complete.py: declares further keys on the schemata of the designs of Repair without raising their loss.

The dependency loss charges a minimal FD of Sigma that a design enforces in weakened form as much as one that it gives
up. Among designs of equal loss, the one that declares more keys enforces more: for every schema S of a design and
every minimal key K of (S, Sigma[S]) that the enforced FDs E do not imply, the key is added when every schema stays in
BCNF for the closure of E and K -> S, so that the result is a BCNF design again. The schemata do not change, and the
loss does not increase.

usage: python src/complete.py [set ...]            results/complete.jsonl with the completed designs
       python src/complete.py --risk [set ...]     the integrity risk of both designs on the updates of e4.py (needs the
                                                   source tables); results/complete_risk.jsonl
       python src/complete.py --cost [set ...]     the time for inserting the 10,000 synthetic records of e3pg.py into both
                                                   designs, by turns, five times on fresh tables (needs the source tables);
                                                   with --copy into file copies of the tables, as in e3pg.py;
                                                   results/complete_cost.jsonl, one record per set
The records of other sets in a results file are kept when sets are given.
"""
import json, os, statistics, sys, time
import numpy as np
from fdlib import *
from e3 import e1_record, atomic

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SETS = ["abalone", "breast", "bridges", "echo", "food", "pricepaid", "hospital", "tpcds", "ncvoter", "weather", "hepatitis"]


def records(name):
    """the records of a results file by set, in the order of SETS"""
    f = os.path.join(ROOT, "results", name)
    rows = [json.loads(l) for l in open(f, encoding="utf-8")] if os.path.isfile(f) else []
    return {r["set"]: r for r in sorted(rows, key=lambda r: SETS.index(r["set"]))}


def write(name, new):
    """replaces the records of the given sets in a results file"""
    recs = {**records(name), **new}
    with open(os.path.join(ROOT, "results", name), "w", encoding="utf-8", newline="\n") as f:
        f.writelines(json.dumps(recs[s]) + "\n" for s in SETS if s in recs)


def covers(x, y):
    """for every set in x, whether it contains some set in y"""
    out = np.zeros(len(x), dtype=bool)
    if len(y):
        step = max(1, 4000000 // len(y))
        for i in range(0, len(x), step):
            c = x[i:i + step, None]
            out[i:i + step] = ((y[None, :] | c) == c).any(axis=1)
    return out


class Cover:
    """The minimal FDs X -> a of a closed FD set, as an array of the sets X for every a. When FDs are added, only pairs
    with a new FD are resolved, since the known minimal FDs are closed under resolution."""

    def __init__(self, n, fds):
        self.n, self.type = n, np.uint64 if n <= 64 else object
        self.lhs = [self.sets(l for l, r in fds if r == a) for a in range(n)]

    def sets(self, xs):
        return np.array(list(xs), dtype=self.type)

    def closure(self, X):
        return X | sum(1 << a for a in range(self.n) if not X >> a & 1 and ((self.lhs[a] | X) == X).any())

    def insert(self, found):
        """keeps the minimal ones among the known and the found FDs, and returns the found ones that are kept"""
        new = []
        for a in range(self.n):
            x = np.unique(np.concatenate(found[a])) if found[a] else self.sets([])
            size = np.bitwise_count(x) if self.type is np.uint64 else np.array([popcount(v) for v in x], dtype=int)
            keep = self.sets([])
            for s in np.unique(size):
                keep = np.concatenate([keep, x[size == s][~covers(x[size == s], keep)]])
            keep = keep[~covers(keep, self.lhs[a])]
            if len(keep):
                self.lhs[a] = np.concatenate([self.lhs[a][~covers(self.lhs[a], keep)], keep])
            new.append(keep)
        return new

    def add(self, fds):
        new = self.insert([[self.sets(l for l, r in fds if r == a)] for a in range(self.n)])
        while any(len(x) for x in new):
            found = [[] for _ in range(self.n)]
            for a, X in enumerate(new):
                for b in range(self.n):
                    if a == b or not len(X):
                        continue
                    has, inside = (X >> b) & 1 == 1, (self.lhs[b] >> a) & 1 == 1
                    Y, Z = self.lhs[b][inside] ^ (1 << a), self.lhs[b][~inside]
                    if len(Y) and not has.all():     # X -> a and Ya -> b give XY -> b
                        found[b].append(np.unique(X[~has][:, None] | Y[None, :]))
                    if len(Z) and has.any():         # Z -> b and Xb -> a give XZ -> a
                        found[a].append(np.unique((X[has] ^ (1 << b))[:, None] | Z[None, :]))
            new = self.insert(found)


def complete(n, Da, design):
    """(completed design, numbers of missing keys, of added keys and of missing keys that the completed design declares,
    loss before, loss after); a missing key may be implied by the added ones, and then it is declared, too"""
    E = key_dependencies(n, design)
    wanted = [(S, K) for S, _ in design for K in minimal_keys(Da.restrict(S), S) if not all(E.implies(K, b) for b in bits(S & ~K))]
    cover, fds, added = Cover(n, atomic_cover(E).fds), list(E.fds), 0
    schemata = cover.sets(S for S, _ in design)
    for S, K in sorted(wanted, key=lambda x: (popcount(x[1]), x)):
        if cover.closure(K) & S == S:
            continue
        old, key = list(cover.lhs), [(K, b) for b in bits(S & ~K)]
        cover.add(key)
        # a schema leaves BCNF only through a minimal FD that is new
        new = [(int(Y), int(Y) | 1 << a) for a in range(n) for Y in cover.lhs[a][~np.isin(cover.lhs[a], old[a])]]
        if all(T & ~cover.closure(Y) == 0 for Y, X in new for T in map(int, schemata[(schemata & X) == X])):
            fds += key
            added += 1
        else:
            cover.lhs = old
    Ea = atomic_cover(FDSet(n, fds))
    assert set(Ea.fds) == {(int(X), a) for a in range(n) for X in cover.lhs[a]} and all(is_bcnf(Ea, S) for S, _ in design)
    out = [(S, minimal_keys(Ea.restrict(S), S)) for S, _ in design]
    declared = sum(K in keys for S, keys in out for T, K in wanted if S == T)
    return out, len(wanted), added, declared, loss_of(Da, E), loss_of(Da, key_dependencies(n, out))


def main():
    for name in [a for a in sys.argv[1:] if a[0] != "-"] or SETS:
        t0 = time.time()
        n, Da = atomic(name)
        design = [(mask(s["attrs"]), [mask(k) for k in s["keys"]]) for s in e1_record(name)["designs"]["repair"]]
        new, wanted, added, declared, before, after = complete(n, Da, design)
        write("complete.jsonl", {name: {"set": name, "missing_keys": wanted, "added_keys": added, "declared_keys": declared,
                                        "loss": before, "loss_completed": after,
                                        "design": [{"attrs": list(bits(S)), "keys": [list(bits(K)) for K in ks]} for S, ks in new]}})
        print("%-10s %4d schemata, %4d keys of Sigma missing, %4d added, %4d declared, loss %d -> %d (%.0fs)" % (
            name, len(design), wanted, added, declared, before, after, time.time() - t0), flush=True)


def risk():
    from e4 import load_table, tested_fds, draw_updates, violations, key_dependencies_of
    import experiments
    from e3 import SETS as ALL
    for r in wanted_records():
        n, F, _ = load_any(experiments.fd_path(ALL[r["set"]]))
        codes = load_table(r["set"])
        sigma, _ = tested_fds(n, F)
        old, new = key_dependencies_of(e1_record(r["set"])["designs"]["repair"]), key_dependencies_of(r["design"])
        got = []
        for seed in (1, 2, 3, 4, 5):
            row, attr, val, mult = draw_updates(codes, n, 10000, seed)
            harmful = violations(codes, mult, sigma, row, attr, val).any(axis=1)
            got.append([1 - violations(codes, mult, d, row, attr, val)[harmful].any(axis=1).mean() for d in (old, new)])
        a, b = [100 * sum(g[i] for g in got) / len(got) for i in (0, 1)]
        write("complete_risk.jsonl", {r["set"]: {"set": r["set"], "added_keys": r["added_keys"], "risk": a, "risk_completed": b, "seeds": got}})
        print("%-10s %d keys added: risk %.2f%% -> %.2f%%" % (r["set"], r["added_keys"], a, b), flush=True)


def wanted_records():
    """the records of complete.jsonl with added keys, of the given sets if any"""
    only = [a for a in sys.argv[1:] if a[0] != "-"]
    return [r for r in records("complete.jsonl").values() if r["added_keys"] and (not only or r["set"] in only)]


def cost(size=10000, reps=5):
    from e3pg import Harness
    from pgdb import connect
    copy = "--copy" in sys.argv
    for r in wanted_records():
        name = r["set"]
        n, Da = atomic(name)
        designs = {m: [dict(attrs=s["attrs"], keys=s["keys"], fds=[]) for s in d]
                   for m, d in (("without", e1_record(name)["designs"]["repair"]), ("with", r["design"]))}
        h = Harness(name, connect(), None, n, Da, [size], reps, copy=copy, out=os.devnull)
        secs, info = {m: [] for m in designs}, {}
        for i in range(reps):
            recs = h.records(size, i)
            for m, d in designs.items():
                if copy:
                    template, info[m] = h.template(m, d, None)
                    h.fresh_copy(template)
                else:
                    info[m] = h.build(m, d, None)
                secs[m].append(round(h.insert(recs)[0], 4))
                h.release()
        mean = {m: statistics.mean(s) for m, s in secs.items()}
        write("complete_cost.jsonl", {name: {"set": name, "size": size, "added_keys": r["added_keys"], "copy": copy,
                                             "unique": {m: i["unique"] + i["unique_md5"] for m, i in info.items()},
                                             "seconds": secs, "mean": mean, "ratio": mean["with"] / mean["without"]}})
        print("%-10s %d keys added: %.3f s -> %.3f s, factor %.3f" % (name, r["added_keys"], mean["without"], mean["with"],
                                                                      mean["with"] / mean["without"]), flush=True)


if __name__ == "__main__":
    risk() if "--risk" in sys.argv else cost() if "--cost" in sys.argv else main()
