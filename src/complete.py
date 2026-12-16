r"""complete.py: declares further keys on the schemata of the designs of Repair without changing their loss.

The dependency loss charges a minimal FD of Sigma that a design enforces in weakened form as much as one that it gives
up. Among designs of equal loss, the one that declares more keys enforces more: for every schema S of a design and
every minimal key K of (S, Sigma[S]) that the enforced FDs E do not imply, the key is added when every schema stays in
BCNF for the closure of E and K -> S, so that the result is a BCNF design again. The schemata do not change, and the
loss does not increase.

usage: python src/complete.py [set ...]            results/complete.jsonl with the completed designs
       python src/complete.py --risk [set ...]     the integrity risk of both designs on the updates of e4.py (needs the
                                                   source tables); results/complete_risk.jsonl
"""
import json, os, sys, time
from fdlib import *
from e3 import e1_record, atomic

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SETS = ["abalone", "breast", "bridges", "echo", "food", "pricepaid", "hospital", "tpcds", "ncvoter", "weather"]


def complete(n, Da, design):
    """(completed design, number of added keys, loss before, loss after)"""
    E = key_dependencies(n, design)
    before = loss_of(Da, E)
    added = 0
    wanted = [(S, K) for S, _ in design for K in minimal_keys(Da.restrict(S), S) if not all(E.implies(K, b) for b in bits(S & ~K))]
    for S, K in sorted(wanted, key=lambda x: (popcount(x[1]), x)):
        if E.closure(K) & S == S:
            continue
        new = FDSet(n, E.fds + [(K, b) for b in bits(S & ~K)])
        Ea = atomic_cover(new)
        if all(is_bcnf(Ea, T) for T, _ in design):
            E = new
            added += 1
    Ea = atomic_cover(E)
    out = [(S, minimal_keys(Ea.restrict(S), S)) for S, _ in design]
    return out, added, len(wanted), before, loss_of(Da, key_dependencies(n, out))


def main():
    names = [a for a in sys.argv[1:] if a[0] != "-"] or SETS
    with open(os.path.join(ROOT, "results", "complete.jsonl"), "w", encoding="utf-8", newline="\n") as f:
        for name in names:
            t0 = time.time()
            n, Da = atomic(name)
            design = [(mask(s["attrs"]), [mask(k) for k in s["keys"]]) for s in e1_record(name)["designs"]["repair"]]
            new, added, wanted, before, after = complete(n, Da, design)
            f.write(json.dumps({"set": name, "missing_keys": wanted, "added_keys": added, "loss": before, "loss_completed": after,
                                "design": [{"attrs": list(bits(S)), "keys": [list(bits(K)) for K in ks]} for S, ks in new]}) + "\n")
            f.flush()
            print("%-10s %4d schemata, %4d keys of Sigma missing, %4d added, loss %d -> %d (%.0fs)" % (
                name, len(design), wanted, added, before, after, time.time() - t0), flush=True)


def risk():
    from e4 import load_table, tested_fds, draw_updates, violations, key_dependencies_of
    import experiments
    from e3 import SETS as ALL
    recs = [json.loads(l) for l in open(os.path.join(ROOT, "results", "complete.jsonl"), encoding="utf-8")]
    only = [a for a in sys.argv[1:] if a[0] != "-"]
    with open(os.path.join(ROOT, "results", "complete_risk.jsonl"), "w", encoding="utf-8", newline="\n") as f:
        for r in recs:
            if not r["added_keys"] or only and r["set"] not in only:
                continue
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
            f.write(json.dumps({"set": r["set"], "added_keys": r["added_keys"], "risk": a, "risk_completed": b, "seeds": got}) + "\n")
            f.flush()
            print("%-10s %d keys added: risk %.2f%% -> %.2f%%" % (r["set"], r["added_keys"], a, b), flush=True)


if __name__ == "__main__":
    risk() if "--risk" in sys.argv else main()
