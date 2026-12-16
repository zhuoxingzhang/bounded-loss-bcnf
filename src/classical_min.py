r"""classical_min.py: the minimum dependency loss over all classical lossless BCNF decompositions (Theorem "Obstruction
bound and classical optimum"): every schema S is in BCNF for the projection of Sigma and declares its minimal keys, and
the decomposition is lossless for Sigma. The minimum is the weight of the obstructions O = Sigma_a - U^+, and the best
classical design, the schemata XA of the uncritical minimal FDs together with a minimal key of (R, U^+), attains it.

usage: python src/classical_min.py                        the value for every FD set of the paper, next to the loss of
                                                          the classical algorithm, of the greedy one and of Repair
       python src/classical_min.py --check N SEED COUNT   compares the theorem with an enumeration of all antichains of
                                                          BCNF subschemata on COUNT random FD sets over N attributes
"""
import json, os, random, re, sys
from fdlib import *

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAPER = ["abalone", "breast(null)", "bridges(null)", "echo(null)", "adult", "letter(non-dup)", "ncvoter(null)",
         "china_weather(null)", "tpch-lineitem", "uniprot(null)", "hepatitis(null)",
         "doc-food+c1", "doc-uk", "doc-hospital", "doc-tpcds"]


def classical_min(Da, w=None):
    """(w(O), the schemata of the best classical design)"""
    unc, _ = split_critical(Da)
    U = FDSet(Da.n, unc)
    R = (1 << Da.n) - 1
    return loss_of(Da, U, w), {X | (1 << A) for X, A in unc} | {minimize_key(U, R, R)}


def antichains(sets):
    """every antichain of the given sets, each once"""
    def rec(i, chosen):
        if i == len(sets):
            yield chosen
            return
        yield from rec(i + 1, chosen)
        S = sets[i]
        if all(S & ~T and T & ~S for T in chosen):
            yield from rec(i + 1, chosen + [S])
    yield from rec(0, [])


def check(n, seed, count):
    rng = random.Random(seed)
    R = (1 << n) - 1
    done = families = positive = 0
    while done < count:
        fds = []
        for _ in range(rng.randint(2, n + 2)):
            X = mask(rng.sample(range(n), rng.randint(1, n - 1)))
            fds.append((X, rng.choice([a for a in range(n) if not (X >> a) & 1])))
        Da = atomic_cover(FDSet(n, fds))
        if is_bcnf(Da, R):
            continue
        done += 1
        value, design = classical_min(Da)
        assert all(is_bcnf(Da, S) for S in design), "a schema of the best classical design violates BCNF"
        assert chase_lossless(n, sorted(design), FDSet(n, split_critical(Da)[0])), "the best classical design is unsound"
        keys = {S: minimal_keys(Da.restrict(S), S) for S in range(1, R + 1) if is_bcnf(Da, S)}
        best = None
        for D in antichains(sorted(keys)):
            union = 0
            for S in D:
                union |= S
            if union != R:
                continue
            if chase_lossless(n, D, Da):
                families += 1
                loss = loss_of(Da, key_dependencies(n, [(S, keys[S]) for S in D]))
                best = loss if best is None else min(best, loss)
        assert best == value, (Da.fds, best, value)
        positive += value > 0
    print("n = %d: %d random FD sets outside BCNF (%d with a positive minimum), %d lossless decompositions, all minima equal w(O)"
          % (n, done, positive, families))


def last(prefix, name):
    f = os.path.join(ROOT, "results", "%s_%s.jsonl" % (prefix, re.sub(r"[^\w-]", "_", name)))
    if not os.path.exists(f):
        return {}
    rec = {}
    for line in open(f, encoding="utf-8"):
        rec.update({k: v for k, v in json.loads(line).items() if v is not None})
    return rec


def table():
    from experiments import SETS
    import meaningful
    out = []
    for name in PAPER:
        if name.startswith("doc-"):
            got = meaningful.fdset(name[4:])
            Da = got if isinstance(got, FDSet) else next(x for x in got if isinstance(x, FDSet))
            Da = atomic_cover(Da)
        else:
            n, F, _ = load_any(SETS[name] if isinstance(SETS, dict) else dict(SETS)[name])
            Da = FDSet(n, sorted(set(F.fds)))
        value, design = classical_min(Da)
        rec = last("e1", name)
        out.append({"set": name, "n": Da.n, "minimal_fds": len(Da), "classical_min": value, "schemata": len(design),
                    "bcnf": rec.get("bcnf_loss"), "greedy": rec.get("gbcnf_loss") or last("gbcnf", name).get("gbcnf_loss"),
                    "repair": rec.get("repair_loss")})
        print("%-22s |Sigma_a| %5d  classical minimum %5d  classical algorithm %s  greedy %s  Repair %s" % (
            name, len(Da), value, out[-1]["bcnf"], out[-1]["greedy"], out[-1]["repair"]), flush=True)
    with open(os.path.join(ROOT, "results", "classical_min.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(out, f, indent=1)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--check"]:
        check(*map(int, sys.argv[2:5]))
    else:
        table()
