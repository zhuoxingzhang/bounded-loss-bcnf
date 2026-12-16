r"""repair.py: the algorithm Repair(R, Sigma, w) of the paper (Algorithm "Repair"), on top of fdlib and drop.

Repair computes a lossless, dependency-preserving 3NF decomposition that is in BCNF whenever possible
(iCONF of iconf.py, or the schemata that the caller passes as dec0),
collects the key dependencies of the BCNF schemata and of a minimum-loss design of every critical
schema (computed by Drop on the small schema), checks with one enforceability test whether the
collected key dependencies Gamma are enforceable, and falls back to Drop on the whole schema otherwise.

When the collected key dependencies are enforceable, Repair returns the lightest of the assembled design,
the obstruction design (Theorem "Obstruction bound") and, with ascend_time > 0, the ascents (Algorithm
"Ascend") from the uncritical minimal FDs of Gamma^+ and of Sigma, each within half of ascend_time.

The fallback never fails: it returns the lightest of (0) the uncritical fixpoints of Gamma^+ and Sigma^+,
(1) an enforceable subset of Gamma^+ found by the greedy on the atomic cover of Gamma^+ within half of the
budget, (2) the result of the global Drop within the remaining budget (exact, or its heuristic with the
ascents within ascend_time), (3) the key-only design of R (every minimal key declared on the single schema R,
loss nu), and (4) the ascents from the fixpoints of Gamma^+ and of Sigma^+ within half of ascend_time each,
after the others so that they do not consume the budget of the fallback (the latter is skipped when the heuristic
of the global Drop has already ascended from it). The certified lower bound of the global Drop is reported as
`lower_bound`.
"""
import time
from fdlib import *
from drop import drop, DropResult, _weight, greedy_restarts, uncritical_fixpoint
from ascend import ascend
from iconf import iconf_decomposition

class RepairResult:
    def __init__(self, **kw):
        self.design = None
        self.loss = None
        self.mode = None          # 'bcnf' (no critical schema), 'repair', 'fallback'
        self.dec0 = None          # the 3NF decomposition
        self.critical = []        # (S, DropResult) per critical schema of dec0
        self.gamma = None         # FDSet of the assembled key dependencies
        self.exact = None         # whether the loss is proved minimal
        self.lower_bound = None   # certified lower bound on lambda (fallback only)
        self.stats = {}
        self.__dict__.update(kw)

    def __repr__(self):
        return "RepairResult(mode=%s, loss=%s, exact=%s, lb=%s, |dec0|=%s, critical=%s, %s)" % (
            self.mode, self.loss, self.exact, self.lower_bound, None if self.dec0 is None else len(self.dec0),
            [(popcount(S), r.loss, r.exact) for S, r in self.critical], self.stats)

def key_only_design(n, Da, R, w=None):
    """the trivial BCNF design: the single schema R with all its minimal keys declared (loss nu)"""
    design = [(R, minimal_keys(Da, R))]
    return design, loss_of(Da, key_dependencies(n, design), w)

def repair(n, F, Da=None, w=None, time_limit=None, local_time_limit=None, max_w=4, max_extra=None, fallback=True, verbose=False, ascend_time=None, dec0=None):
    t0 = time.time()
    Da = atomic_cover(F) if Da is None else Da
    R = (1 << n) - 1
    if dec0 is None:
        dec0 = iconf_decomposition(n, Da)
    res = RepairResult(dec0=dec0, stats={})
    gamma = []
    crit_schemata = []
    for S in dec0:
        DaS = Da.restrict(S)
        if is_bcnf(Da, S):
            for K in minimal_keys(DaS, S):
                for b in bits(S & ~K):
                    gamma.append((K, b))
        else:
            crit_schemata.append(S)
    for S in crit_schemata:
        DaS = Da.restrict(S)
        r = drop(n, DaS, w, R=S, time_limit=local_time_limit, max_w=max_w, max_extra=max_extra, verbose=verbose)
        res.critical.append((S, r))
        if r.design is None:
            # Drop ran out of time on this schema: declare only its minimal keys (never fails)
            for K in minimal_keys(DaS, S):
                for b in bits(S & ~K):
                    gamma.append((K, b))
        else:
            gamma += key_dependencies(n, r.design).fds
    G = FDSet(n, gamma)
    res.gamma = G
    Ga = atomic_cover(G)
    ok, U = enforceable(Ga)
    res.stats["gamma_minimal_fds"] = len(Ga)
    res.stats["time_local"] = time.time() - t0
    if ok:
        res.design = design_from_cover(Ga, U, R)
        res.loss = loss_of(Da, G, w)
        res.mode = "bcnf" if not crit_schemata else "repair"
        # the sum of the local optima is neither a lower nor an upper bound in general (see the paper), so
        # exactness is only claimed for loss zero, or when 3NF synthesis returns R itself and the local search
        # on R (which is then the global one) was exact
        whole = len(dec0) == 1 and dec0[0] == R
        res.exact = (not crit_schemata) or res.loss == 0 or (whole and all(r.exact for _, r in res.critical))
        if crit_schemata and res.loss > 0:
            # the obstruction design (Theorem "Obstruction bound": the closure of the uncritical minimal FDs of
            # Sigma is enforceable, loss = weight of the obstructions) is a polynomial baseline that the
            # assembled design must not fall below, and the ascent (Algorithm "Ascend") climbs from the
            # uncritical minimal FDs of Gamma^+ and of Sigma; Repair returns the lightest of these designs
            candidates = [("assembled", res.loss, res.design)]
            t3 = time.time()
            fx = uncritical_fixpoint(n, Da, None, R, None, res.stats)
            res.stats["time_obstruction"] = time.time() - t3
            if fx is not None:
                d0 = design_from_cover(fx[2], fx[3], R)
                loss0 = loss_of(Da, key_dependencies(n, d0), w)
                res.stats["obstruction_loss"] = loss0
                candidates.append(("obstruction", loss0, d0))
            if ascend_time:
                t4 = time.time()
                for label, start in (("ascend-gamma", list(U.fds)), ("ascend-sigma", None)):
                    astats = {}
                    a = ascend(n, Da, w, R, time.time() + ascend_time / 2, astats, start=start)
                    if a is None:
                        continue
                    candidates.append((label, a[1], a[0]))
                    res.stats[label] = astats
                res.stats["time_ascend"] = time.time() - t4
            stage, loss, design = min(candidates, key=lambda c: (c[1], len(c[2])))   # fewer schemata on ties
            res.stats["success_candidates"] = [(c[0], c[1]) for c in candidates]
            res.stats["success_stage"] = stage
            if stage != "assembled":
                res.design, res.loss = design, loss
                res.exact = loss == 0
    elif fallback:
        res.mode = "fallback"
        t1 = time.time()
        deadline = None if time_limit is None else t1 + time_limit
        candidates = []
        gamma_fix = sigma_fix = None
        # (0) the uncritical fixpoints of Gamma^+ and of Sigma^+ (cheap: a few atomic covers each)
        for label, Xa in (("gamma-fix", Ga), ("sigma-fix", Da)):
            t3 = time.time()
            fx = uncritical_fixpoint(n, Xa, None, R, deadline, res.stats)
            res.stats["time_" + label] = time.time() - t3
            if fx is not None:
                d0 = design_from_cover(fx[2], fx[3], R)
                candidates.append((label, loss_of(Da, key_dependencies(n, d0), w), d0, None))
                if label == "gamma-fix":
                    gamma_fix = fx
                else:
                    sigma_fix = fx
        # (1) an enforceable subset of Gamma^+ by the greedy (unit weights in the search, loss measured on Sigma_a)
        g = greedy_restarts(n, Ga, None, R, None if time_limit is None else t1 + time_limit / 2, res.stats)
        if g is not None:
            Delta1, Psi1, Pa1, U1 = g
            d1 = design_from_cover(Pa1, U1, R)
            candidates.append(("gamma", loss_of(Da, key_dependencies(n, d1), w), d1, None))
        res.stats["time_gamma_drop"] = time.time() - t1
        # (2) the global Drop with the remaining budget
        t2 = time.time()
        r2 = drop(n, Da, w, R=R, time_limit=None if deadline is None else max(10.0, deadline - t2), max_w=max_w, max_extra=max_extra, verbose=verbose, ascend_time=ascend_time)
        res.stats["fallback"] = r2.stats
        res.lower_bound = r2.lower_bound
        if r2.design is not None:
            candidates.append(("drop", r2.loss, r2.design, r2))
        res.stats["time_global_drop"] = time.time() - t2
        # (3) the key-only design
        d3, loss3 = key_only_design(n, Da, R, w)
        candidates.append(("keys", loss3, d3, None))
        # (4) the ascents from the fixpoints of Gamma^+ and of Sigma^+ within their own budget, after the others so
        # that they do not consume the budget of the fallback; the ascent from Sigma's fixpoint is skipped when the
        # heuristic of the global Drop has already ascended from it
        if ascend_time:
            t4 = time.time()
            starts = [("ascend-gamma", gamma_fix)]
            drop_ascended = any(c[0] == "ascend-fixpoint" for c in (r2.stats.get("ascend_candidates") or []))
            if not drop_ascended:
                starts.append(("ascend-sigma", sigma_fix))
            for label, fx in starts:
                if fx is None:
                    continue
                astats = {}
                a = ascend(n, Da, w, R, time.time() + ascend_time / 2, astats, start=list(fx[3].fds))
                if a is not None:
                    candidates.append((label, a[1], a[0], None))
                    res.stats[label] = astats
            res.stats["time_ascend"] = time.time() - t4
        stage, loss, design, r = min(candidates, key=lambda c: (c[1], len(c[2])))   # fewer schemata on ties
        res.design, res.loss = design, loss
        res.exact = (stage == "drop" and r2.exact and not r2.heuristic) or (res.lower_bound is not None and loss <= res.lower_bound)
        res.stats["fallback_stage"] = stage
        res.stats["fallback_lower_bound"] = r2.lower_bound
        res.stats["fallback_heuristic"] = not res.exact
        res.stats["fallback_candidates"] = [(c[0], c[1]) for c in candidates]
    else:
        res.mode = "fallback-needed"
    res.stats["time"] = time.time() - t0
    return res

if __name__ == "__main__":
    C, S, T, Z = 0, 1, 2, 3
    F = FDSet(4, [(1 << C, S), (1 << C, T), ((1 << S) | (1 << T), Z), (1 << Z, T)])
    names = "CSTZ"
    r = repair(4, F)
    print(r)
    print("design:", [(fmt_set(S_, names), [fmt_set(K, names) for K in keys]) for S_, keys in r.design])
