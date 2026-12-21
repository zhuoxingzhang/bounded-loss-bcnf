# Boyce-Codd Normal Form with Bounded Dependency Loss

> **Full paper: [k-loss-BCNF(full).pdf](k-loss-BCNF(full).pdf)**, the paper with its Supplementary Material: Supp. A (further results) and Supp. B (all proofs).

Code, FD sets and experiment records of the paper "Boyce-Codd Normal Form with Bounded Dependency Loss".

## Requirements

Python 3.14. The algorithms use the standard library only, except `hit.py`, which solves its integer programs with SciPy.
`fdlib.py` compiles the closures of `src/closure.c` with gcc at its first import and otherwise runs them in Python (also
on Windows, above 64 attributes, or with `FDLIB_PYTHON=1`). The database experiments need PostgreSQL 18 with `btree_gist` and `pg_prewarm`, psycopg2 and
NumPy. `pgdb.py` reads `PGHOST`, `PGPORT` and `PGDATABASE`. The source tables come from the data snapshot below; MySQL 8
with pymysql is needed only to rebuild them from the original files (`e3load.py`). The experiment with assertions needs
Oracle AI Database 26ai Free and its `sqlplus` (`ORA` and `ORA_WORK`, see `e3ora.py`).

## Layout

| path | content |
|---|---|
| `src/` | algorithms, experiment drivers, checks, and the scripts that write the tables and figures |
| `data/fds/` | the FD sets of the experiments |
| `results/` | the record of every run (`<experiment>_<set>.jsonl`) and the tables (`table_*.tex`) and figures (`fig_*.tex`) of the paper |
| `logs/` | the validation runs |
| `search/` | the random and exhaustive searches behind the counterexamples of the paper, with their logs |
| `e8/` | the machine checks of the theory (`e8/run_validation.sh`), with their logs in `results/e8/` |
| `iconf/` | Java drivers that run the original iConf and DecompAlg4 for the cross-checks (`iconf/README.md`) |

Every script states its purpose and options in its docstring and runs from the repository root. The main ones:

| scripts in `src/` | purpose |
|---|---|
| `fdlib.py`, `closure.c` | closures, minimal keys, atomic cover Σ_a, enforceability test, BCNF designs, dependency loss, classical BCNF decomposition |
| `drop.py`, `ascend.py`, `repair.py`, `hit.py` | the algorithms Drop, Ascend, Repair and Hit |
| `iconf.py`, `gbcnf.py`, `hybrid.py` | competitors: iConf and the classical 3NF synthesis DecompAlg4, the greedy BCNF decomposition, Opt and Hybrid of Wei and Link |
| `experiments.py`, `meaningful.py` | E1 and E2 on the discovered and on the meaningful FD sets |
| `classical_min.py` | the minimum loss over all lossless decompositions into BCNF, with an exhaustive check on small schemata (`--check`) |
| `complete.py` | the final pass of Repair: further keys that cost no FD, their effect on the integrity risk and on the insertion time |
| `snapshot.py` | the data snapshot: export, check, load |
| `documented.py` | the data of the meaningful FD sets for E3 and E4 |
| `e3load.py`, `pgload.py`, `e3pg.py`, `e3_report.py` | E3: source tables in MySQL and PostgreSQL, insertion times, summary |
| `e3ora.py` | insertion times in Oracle with the assertions of 3NF synthesis enabled and disabled |
| `e4.py`, `weighted.py`, `drift.py` | E4: integrity risk, violation weights, drift |
| `stored_risk.py`, `independence.py` | the risk on the stored tables, the independence of the designs, the parts of the FD sets |
| `queries.py` | the queries that reconstruct records from the tables of a design |
| `workload.py` | the query workload on TPC-DS |
| `teaser_pg.py`, `teaser_risk.py` | the running example of the introduction |
| `test_examples.py`, `validate_fdlib.py`, `minloss_bruteforce.py` | the examples of the paper, and random instances against brute force |
| `closure_check.py`, `iconf_check.py`, `decomp4_check.py` | C against Python closures, the ports against the Java originals |
| `hardness_check.py`, `obstruction_stats.py` | the reduction of the hardness theorem for atomic covers, the bounds on every FD set |
| `paper_tables.py`, `paper_figures.py`, `embedded_loss.py`, `ablation.py` | the tables and figures |
| `run_v2.sh` | the experiments E1 to E4 and the machine checks, in the order of their dependencies; `classical_min.py`, `complete.py`, `workload.py` and `e3ora.py` run on their own |

The remaining scripts are diagnostics, prototypes, and earlier MySQL variants of E3 that the paper does not report
(`e3.py`, `triggers.py`).

## Tables and figures of the paper

The experiments E1 to E4 of the records answer the research questions RQ1 to RQ4 of the paper.

| paper | records of | written by | in `results/` |
|---|---|---|---|
| Fig. 1 | `teaser_pg.py`, `teaser_risk.py` | `paper_tables.py` | `fig_teaser.tex` |
| Tab. 4 | `experiments.py`, `meaningful.py`, `gbcnf.py`, `classical_min.py`, `hybrid.py`, `hit.py` | `paper_tables.py` | `table_e12.tex` |
| Fig. 2 | `e3pg.py`, `e4.py` | `paper_figures.py` | `fig_results.tex` |
| Tab. 5 | `e3ora.py`, `workload.py` | `paper_tables.py` | `table_oracle.tex`, `table_workload.tex` |
| Tab. 6 | `e3pg.py --fks`, `queries.py`, `e4.py`, `complete.py` | `paper_tables.py` | `table_summary.tex` |
| Tab. 8 | `experiments.py` | `ablation.py --tex` | `table_ablation.tex` |
| Tab. 9 | `experiments.py`, `independence.py` | `embedded_loss.py --tex` | `table_embedded.tex` |
| Tab. 10 | `e3pg.py`, `e4.py` | `paper_tables.py` | `table_e3.tex` |
| Tab. 11 | `weighted.py`, `drift.py` | `paper_tables.py` | `table_weighted.tex` |
| Tab. 12 | `meaningful.py`, `documented.py` | `meaningful.py --tex` | `table_documented.tex` |
| Tab. 13 | `e3pg.py`, `e3pg.py --fks`, `queries.py` | `paper_tables.py` | `table_ops.tex` |
| Tab. 14 | `stored_risk.py` | `paper_tables.py` | `table_stored.tex` |
| Tab. 15 | `complete.py` | `paper_tables.py` | `table_further.tex` |
| Fig. 3 | `experiments.py`, `e3pg.py` | `paper_figures.py` | `fig_tradeoff.tex` |

## Reproducing

```bash
python src/test_examples.py                          # the examples of the paper
python src/validate_fdlib.py 5 14400 32 300322       # logs/validate_n5f.log
python src/validate_fdlib.py 6 14400 31 73730        # logs/validate_n6e.log
python src/experiments.py                            # E1 and E2 (--one <set>, --table)
python src/meaningful.py                             # E1 on the meaningful FD sets
python src/gbcnf.py && python src/hybrid.py          # greedy BCNF decomposition, Opt and Hybrid
python src/e3pg.py --modes orig-x,3nf-x,3nfc-x,3nf,3nfc,keys,bcnf,gbcnf,repair,drop abalone   # E3
python src/e4.py abalone                             # E4
python src/weighted.py --budgets 1000000 abalone     # violation weights
python src/drift.py abalone                          # drift
python src/hit.py --core --time 3600 abalone         # Hit (--weights: violation weights)
python src/stored_risk.py abalone                    # the risk on the stored tables
python src/independence.py                           # independence and parts
python src/e3pg.py --modes keys,3nf,bcnf,gbcnf,repair,drop --fks abalone   # foreign keys
python src/queries.py abalone                        # queries
python src/e3ora.py abalone                          # insertions in Oracle
python src/workload.py                               # query workload on TPC-DS
python src/classical_min.py                          # minimum loss of the classical BCNF decompositions
python src/classical_min.py --check 5 2 400          # against an enumeration, logs/classical_min.log
python src/complete.py && python src/complete.py --risk && python src/complete.py --cost   # further keys
bash e8/run_validation.sh                            # machine checks
python src/paper_tables.py && python src/paper_figures.py
```

Both validation runs pass: 300,322 random instances with five attributes and 73,730 with six.

## Protocol

### Platform

Every run is single-threaded on an AMD Ryzen 7 9700X with 64 GB of main memory under Ubuntu 26.04 (Python 3.14,
`closure.c` with gcc 15.2, `-O3`), and the timings of the databases run alone on the machine. PostgreSQL 18.4 is built from source and initialised with
`initdb -E UTF8 --locale=C`; its configuration differs from the defaults in `shared_buffers = 16GB`,
`work_mem = 64MB`, `maintenance_work_mem = 2GB`, `max_locks_per_transaction = 4096`, `max_wal_size = 64GB`,
`checkpoint_timeout = 30min`, `autovacuum = off`, `jit = off` and `max_connections = 50`. The sessions of E3 set
`enable_seqscan = off` and `enable_bitmapscan = off`, so that the cached plans of the constraint checks do not depend
on the order of the measurements; `queries.py` fixes the join methods of its queries.

### Data

`data/fds/complete` and `data/fds/null-equality` hold the minimal FDs that HyFD discovers on the data sets of the
HPI repeatability benchmark (https://hpi.de/naumann/projects/repeatability/data-profiling/fds.html), under the null
equality interpretation for incomplete data; `data/fds/tpch` holds those of the eight TPC-H tables at scale factor
0.1. Attributes are column indices, which `src/fd_names.py` maps to names. The discovered sets are their own atomic
covers. `drop_constants.py` removes the constant attributes of echo, ncvoter, uniprot and TPC-H orders, since the
paper assumes that no attribute is constant; the discovered files remain in `data/fds/discovered/`.

The paper reports ten benchmark sets and TPC-H lineitem; `results/e1_*.jsonl` holds the records of all 22 FD sets that
we computed. The paper leaves out the benchmark lineitem (the same picture as TPC-H lineitem), pdbx (3NF synthesis is in BCNF
already), diabetic and fd-red (3NF synthesis exceeds the budget), and the other TPC-H tables (loss zero for 3NF
synthesis). The source tables hold the distinct rows of the files: adult 32,537 of 32,561, breast 691 of 699,
letter 18,668 of 20,000, the others all. weather is the table `china_weather` of the iConf experiments (262,920 rows).

### Data snapshot

The release `v1.0` of this repository holds an immutable snapshot of the records that the experiments read, one file
`<set>.csv.gz` per data set, and `MANIFEST.csv` with the number of records, SHA-256 checksums, the source and the licence
of every set. In ncvoter, food and price paid, every value is replaced by a code, since the originals hold personal data
or values that we may not redistribute; equal values have equal codes, so the FDs, the losses and the integrity risks are
those of the original records. TPC-DS is not included, since `dsdgen` generates the same records again; the manifest holds
their checksum. `python src/snapshot.py --check <directory>` compares the files with the manifest, and
`python src/snapshot.py --load <directory>` loads them into PostgreSQL.

### E1 and E2

Every FD set has four hours for all algorithms together. A search that hits a budget or a cap reports its design as
unproved. Budgets are checked between the steps of a search, so running times exceed them on the largest sets.

| step | budget |
|---|---|
| `Drop`: exact search, budget b = 60 min on the whole schema | b, or b/2 if \|Σ_a\| > 200 |
| `Drop`: greedy, if the exact search does not finish | until 1.5 b |
| `Drop`: `Ascend` from the obstruction design and from the greedy design | 15 min each |
| `Repair`: `Drop` on a critical schema, without `Ascend` | b = 5 min each |
| `Repair`: ascents after the assembly | 15 min each |
| `Repair` fallback: greedy on Γ⁺, then `Drop` | 30 min, b = 30 min |
| `Repair` fallback: ascents from the obstruction designs of (R, Γ⁺) and (R, Σ) | 15 min each |

- `Drop` enumerates at most four weakened FDs per candidate, and on schemata with more than twelve attributes only
  those that add at most three attributes to a left-hand side. On FD sets with thousands of minimal FDs its greedy
  exceeds the budget, and the ascent starts from the obstruction design alone, with 30 min.
- `Ascend` examines candidates with at most 14 attributes in their schema. A climb accepts at most 50 exchanges of
  equal loss in a row, a kick makes a random exchange or removes up to four random elements, and a run ends after 20
  kicks without improvement. The deterministic run is followed by up to 60 runs in random order.
- Ties between designs of least loss go to fewer equivalence classes of left-hand sides (`Ascend`) and to fewer
  schemata (`Repair`, `Drop`); a tie-break never trades loss for schemata.
- Hybrid takes the level of X as the largest number of records of the source table that agree on X (1 for a
  superkey). Without data, the level is 1 for a superkey and unbounded otherwise; the paper marks these runs.

### Meaningful FD sets

`meaningful.py` lists the FDs by attribute name with their sources and writes them to `data/fds/meaningful/`.

- **food** (17 attributes): the FDs of the Chicago food inspections in HoloClean (Rekatsinas et al., PVLDB 2017,
  Fig. 1 and Sec. 6.1) and the key InspectionID.
- **price paid** (16): the UK Price Paid Data with the address rules of the Royal Mail PAF Programmers' Guide
  (Edition 7, Version 6, pp. 14 and 17) and the key TransactionID.
- **hospital** (19): the nine denial constraints of HoloClean on its hospital data as FDs, ProviderNumber → the
  hospital attributes, ProviderNumber, MeasureCode → Score, Sample, and the address rule of food.
- **TPC-DS** (95): store_sales joined with item, store and date_dim without their validity columns, with the keys,
  the rule of historical dimensions (Clause 1.3.3 of v4.0.0) and ss_ticket_number → d_date_sk, s_store_sk.

In the E1 records these sets are `food+c1`, `uk`, `hospital` and `tpcds`; the other entries are variants that add or
remove FDs of doubtful status. E3 and E4 run on them as `food`, `pricepaid`, `hospital` and `tpcds`.

`documented.py` prepares the data from downloads of 14 October 2026, which are not in the repository: the Food
Inspections of the City of Chicago (data set 4ijn-s7e5), the Price Paid Data of 2024 (contains HM Land Registry data
© Crown copyright and database right 2024, licensed under the Open Government Licence v3.0), the clean hospital data
of Raha (github.com/BigDaMa/raha), and TPC-DS at scale factor 1 from `dsdgen` of tpcds-kit (commit 5a3a817, built
with `make OS=LINUX CC="gcc -fcommon"`). It normalises the values, removes duplicates and, until every FD holds, the records that
disagree with the most frequent right-hand side of their group. It keeps 276,716 records of food (87.3%), 926,485
of price paid (99.5%), all 1,000 of hospital and the 2,685,687 sales of TPC-DS that have an item, a store and a date.

### E3: insertion times

Every design gets one table per schema with the distinct projection of the data, a `UNIQUE` constraint per declared
key, and, on the original relation and on the critical schemata of 3NF synthesis, an exclusion constraint
`EXCLUDE USING gist (X WITH =, A WITH <>)` per non-key FD X → A of a minimal cover. Values are stored as text, so a
missing value is a value of its own, as under the null equality interpretation.

A synthetic record copies a random stored record on a closed set of attributes and has fresh values elsewhere, so it
satisfies Σ while the exclusion constraints still meet the copied group. The 10,000, 20,000 and 30,000 records are
generated before the clock starts and inserted in one transaction with one `INSERT ... ON CONFLICT DO NOTHING` per
table and batch of 1,000; the commit is timed. Times are means of five repetitions, each on rebuilt tables (weather
and TPC-DS from file copies of prewarmed templates, `--copy`), with a watchdog after two hours of insertion time.
The coefficient of variation of the five repetitions is at most 8.1%; the records `e3pg_<set>.jsonl` hold every
repetition.

`teaser_pg.py` measures the running example on an address book of 100,000 customers in 200 towns with ten zip codes
each, where half of the inserted customers move to an existing address. `concurrency_check.py` confirms that an
exclusion constraint rejects the second of two concurrent conflicting insertions under every isolation level, while
a trigger admits both under `READ COMMITTED` and `REPEATABLE READ`. `conc.py` (`run_conc.sh`) measures throughput
with up to 32 concurrent clients; the paper does not report it.

### Insertions in Oracle

`e3ora.py` runs on Oracle AI Database 26ai Free (23.26.4, which uses at most two CPU threads and 2 GB of memory, without
archiving and with three redo logs of 4 GB) with the designs, the data and the synthetic records of E3, in one session
without parallel execution. The 3NF synthesis has one assertion per non-key FD,

```sql
CREATE ASSERTION ... CHECK (NOT EXISTS (SELECT 'v' FROM t a, t b WHERE a.X = b.X AND a.A <> b.A))
```

once enabled and once disabled; both runs have the same tables, data and unique constraints, and an index on the
left-hand side of every assertion. Columns are `NOT NULL`, as the joins of an assertion require, so missing values are
stored as a marker. The 10,000 records are inserted in ten transactions of 1,000 records, commits included, after a
warm-up batch that is rolled back, a log switch and a checkpoint; the modes alternate over five repetitions on rebuilt
tables. The modes `3nf-a1` and `3nf-d1` insert all records in one transaction (two repetitions): every statement checks an
assertion against all changes of its transaction so far, so the cost per record can grow with the transaction. The records
`e3ora_<set>.jsonl` also hold the CPU times and the result of a violating insertion, which the enabled assertions must
reject. On adult and letter, iConf has no critical schemata and thus no assertion to measure. On weather, the 407 tables
of iConf outgrow the 12 GB of user data that the Free edition allows (ORA-12954).

The 94 tables of iConf on TPC-DS hold 55 million rows, more than the memory of the instance. TPC-DS therefore runs with
`--warmups 20`: the warm-up batch runs in 20 transactions, so that the instance extends its undo segments before the
measurement, and a checkpoint follows. The records hold the remaining waits of every run (`waits`), mostly for free
buffers.

### Query workload

`workload.py` writes eleven queries over the universal relation of TPC-DS: two selective lookups, eight templates of
TPC-DS that read only store_sales and its dimensions item, store and date_dim, and an export of a month. For every
design, it replaces the universal relation by the join of the fewest tables that hold the attributes of the query, where
every table is joined on a declared key, and it compares the results of all designs. The designs are the universal
relation, iConf (94 schemata) and Repair (8), each with the unique constraints of its keys and no other index. PostgreSQL
runs without parallel workers and searches all join orders (`join_collapse_limit = from_collapse_limit = 20`, `geqo = off`),
since its default limit of eight tables misses the good plans of the larger joins of iConf. The queries are prepared
statements, so the times exclude planning. Times are means of five repetitions after a warm-up, for the lookups of 1,000
random parameters each. `results/workload_tpcds.jsonl` also holds the planning times and one run under the default settings
(`default`, null after 60 seconds), and `results/workload_tpcds_plans.json` the rewritten queries with their execution plans.

### E4: integrity risk, violation weights and drift

- An update replaces the value of a random attribute in a random record by its value in another random record, and
  is evaluated on its own against the stored relation. It is harmful if it violates an FD of Σ, and a design catches
  it if it violates a declared key. The integrity risk is the share of harmful updates missed, averaged over
  seeds 1 to 5 with 10,000 updates each. 3NF synthesis enters with its non-key FDs left to the application, and the
  original relation with every FD enforced has risk zero.
- The violation weight of a minimal FD is one plus the number of updates of seeds 6 to 10 that violate it.
  `Repair` and `Drop` run with the budgets of E1, and `--budgets 1000000` lets the iterative deepening of `Drop` use
  every subset sum of the weights. All designs are evaluated on the updates of seeds 1 to 5.
- The final pass of Repair (`complete.py`) visits the minimal keys K of (S, Σ[S]) that a finished design does not enforce,
  shortest first, and declares K if every schema stays in BCNF for the closure of the enforced FDs and K → S. The designs of
  E1 to E4 do without it. `--risk` evaluates the designs with and without the further keys on the updates of seeds 1 to 5,
  and `--cost` inserts the synthetic records of E3 into both, by turns, five times (weather and TPC-DS with `--copy`).
- Under drift, the attribute of an update follows (1 − α)·uniform + α·Zipf(s) over a random permutation of the
  non-constant attributes, for s ∈ {1, 2} and α ∈ {0.25, 0.5, 0.75, 1}, with ten permutations of 10,000 updates each.

### Hit, independence and the stored tables

- `hit.py --core` runs one hour per FD set, under unit weights and under the violation weights of E4, and solves its
  master problems with HiGHS (`scipy.optimize.milp`). A run ends early when its bound reaches the loss of the best
  design of E1, which proves that design optimal.
- `independence.py` tests every design of E1 and E4 and recomputes its loss.
- `stored_risk.py` replays the updates of E4 on the stored tables of every design: an update becomes one SQL `UPDATE`
  per table that contains its attribute, and it is caught iff some `UPDATE` violates a unique constraint. An update
  anomaly is an accepted update that changes other records as well, since a rejected transaction changes nothing.
  `teaser_risk.py` does the same for the running example on 100,000 customers and counts the accepted harmful updates
  after which the join of the tables violates an FD.

### Foreign keys and queries

- `e3pg.py --fks` declares, in every table, a foreign key to every other table whose declared key lies in its schema,
  checked at the commit (`DEFERRABLE INITIALLY DEFERRED`), and times the insertions as in E3.
- `queries.py` times Q_full, the count of the natural join of all tables, and Q_point, the reconstruction of one
  record from its values on a minimal key of R, as a chain of subqueries with fixed join methods (its docstring says
  why). Times are means of five repetitions, for Q_point of 1,000 random records each.

### Machine checks

- `e8/run_validation.sh` runs the checks of the theory. Two of them search longer than its limits allow:
  `conp_check.py`, the realizability of the 20 small formulas, and `q2ctx.py`, the local weakenings of the 64
  variants of the schema.
- `e8/conp_fast.py` and `e8/q2ctx_fast.py` run the same searches faster. They visit the same states in the same order,
  count them against the same limit, and agree with the originals wherever both finish. `conp_fast.py --digest` keeps
  a visited closure table as its 128-bit digest, which fits 50,000,000 tables into a few GB.
- `src/hit_check.py` compares Hit with the exact minimum loss on random schemata with five and six attributes.
- `results/e8/` holds the logs of `run_validation.sh`, `fast/` those of `conp_fast.py` with its limit of 200,000
  tables, `end/` those of the fast searches with 2,000,000 tables and of `hit_check.py`, and `digest/` those with
  50,000,000 tables.
