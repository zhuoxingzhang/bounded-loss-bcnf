r"""e3ora.py: the cost of enforcing non-key FDs by the assertions of Oracle AI Database 26ai (Free Edition).

The designs are those of e3pg.py (results/e1_<name>.jsonl), in three modes:

  3nf-a    the 3NF synthesis (iCONF) with one assertion per non-key FD X -> A of a schema,
             CREATE ASSERTION ... CHECK (NOT EXISTS (SELECT 'v' FROM t a, t b WHERE a.X = b.X AND a.A <> b.A));
  3nf-d    the same tables, data, keys and indexes, with every assertion disabled (ALTER ASSERTION ... DISABLE);
  repair   the BCNF design of Repair, which declares keys only.

These modes commit after every batch of 1,000 records. The modes 3nf-a1 and 3nf-d1 insert all records in one
transaction, where every statement checks an assertion against all changes of the transaction so far.

Every declared key is a UNIQUE constraint, and every left-hand side X of an assertion has an index, in 3nf-a and in
3nf-d alike. All columns are NOT NULL, which the equijoins of an assertion need (ORA-08673). The source
tables come from the PostgreSQL database of e3pg.py (schema src), and the synthetic records are those of its Harness,
so all modes and both systems insert the same records. Oracle reads both through external tables;
the empty string, which Oracle treats as NULL, is encoded as ~e and a null marker as ~n, and a value of more than 4,000
bytes, the length of a VARCHAR2, is cut and ends in its MD5 digest, so that equal values stay equal and others distinct.

A repetition builds the tables afresh, inserts a batch of 1,000 other records and rolls it back, so that the statements
and the checks of the assertions are parsed, and then measures the insertion of `size` records in batches of 1,000, the
commits included: INSERT INTO t SELECT DISTINCT ... FROM rec r WHERE r.batch = b AND NOT EXISTS (the
row with the same key). The modes alternate within a repetition, and every measurement starts after a log switch and a
checkpoint. With --warmups N, the rolled-back batch runs N times, each time in a transaction of its own, so that the
instance extends its undo segments before the measurement and not within it, and another checkpoint writes the blocks
that these batches have changed (N = 20 on TPC-DS). The results also
record the CPU time, the hard parses and the waits (seconds per event) of the measured block. After the measurement,
3nf-a must reject a row that violates one of the FDs (ORA-08601), and 3nf-a and 3nf-d must hold the same number of rows.

The environment variable ORA names the command that runs a program next to the database (sqlplus / as sysdba connects to
the instance), and ORA_WORK the directory that both sides see, as <host directory>:<directory of the database>.

usage: python src/e3ora.py [--size 10000] [--reps 5] [--modes 3nf-a,3nf-d,repair,3nf-a1,3nf-d1] [--budget 7200]
                             [--warmups 1] [set ...]
       results/e3ora_<set>.jsonl
"""
import hashlib, json, os, re, shlex, statistics, subprocess, sys, time
from fdlib import *
from pgdb import connect
from e3 import e1_record, atomic
from e3pg import Harness, ROOT, BATCH

MODES = ["3nf-a", "3nf-d", "repair", "3nf-a1", "3nf-d1"]
REPS_ONE = 2            # repetitions of the modes with one transaction
ORA = shlex.split(os.environ.get("ORA", ""))
HOST_DIR, _, DB_DIR = os.environ.get("ORA_WORK", "/tmp/ora:/tmp/ora").partition(":")
MAX_BYTES = 4000        # the length of a VARCHAR2
HEAD = """whenever sqlerror exit failure
set echo off feedback off heading off pagesize 0 linesize 400 termout on
alter session set container=BENCH;
alter session set current_schema=bench;
set serveroutput on size unlimited
"""


def sql(name, text, timeout=None, check=True):
    """runs a SQL*Plus script next to the database and returns its output"""
    with open(os.path.join(HOST_DIR, name + ".sql"), "w", encoding="utf-8", newline="\n") as f:
        f.write(HEAD + text + "\nexit\n")
    r = subprocess.run(ORA + ["sqlplus", "-s", "/ as sysdba", "@%s/%s.sql" % (DB_DIR, name)], stdin=subprocess.DEVNULL,
                       capture_output=True, text=True, timeout=timeout)
    if check and (r.returncode or "ORA-" in r.stdout or "SP2-" in r.stdout):
        raise RuntimeError("%s: %s" % (name, r.stdout[-1500:] + r.stderr[-500:]))
    return r.stdout


def encode(v):
    if v is None:
        return "~n"
    v = re.sub(r"[\x00-\x1f]", lambda m: "~%02x" % ord(m.group()), str(v)) or "~e"
    b = v.encode()
    return v if len(b) <= MAX_BYTES else b[:MAX_BYTES - 33].decode(errors="ignore") + "~" + hashlib.md5(b).hexdigest()


def load(table, cols, rows, batch=False):
    """a table with the rows, through an external table"""
    width = [8] * len(cols)
    with open(os.path.join(HOST_DIR, table + ".dat"), "w", encoding="utf-8", newline="\n") as f:
        for i, r in enumerate(rows):
            if r is None:       # padding of the last measured batch
                continue
            r = [encode(v) for v in r]
            for j, v in enumerate(r):
                width[j] = max(width[j], len(v.encode()))
            f.write("\x01".join(r + ([str(i // BATCH + 1)] if batch else [])) + "\n")
    width = [max(w, 32) for w in width]
    extra = [("batch", "number")] if batch else []
    spec = ", ".join(["%s varchar2(%d)" % (c, w) for c, w in zip(cols, width)] + ["%s %s" % e for e in extra])
    fields = ", ".join(["%s char(%d)" % (c, w) for c, w in zip(cols, width)] + ["%s char(12)" % c for c, _ in extra])
    sql("load", """
create or replace directory bench_dir as '%s';
begin execute immediate 'drop table %s purge'; exception when others then null; end;
/
begin execute immediate 'drop table x_%s'; exception when others then null; end;
/
create table x_%s (%s) organization external (type oracle_loader default directory bench_dir access parameters
 (records delimited by newline characterset AL32UTF8 readsize 8388608 nologfile nobadfile nodiscardfile
  fields terminated by X'01' notrim missing field values are null (%s)) location ('%s.dat')) reject limit 0;
create table %s nologging as select * from x_%s;
drop table x_%s;
%s
""" % (DB_DIR, table, table, table, spec, fields, table, table, table, table,
       "create index %s_b on %s (batch);" % (table, table) if batch else ""))
    os.remove(os.path.join(HOST_DIR, table + ".dat"))


def tables_of(design, cols, how):
    """[(table, columns, keys, [(X, A)])] of a design"""
    out = []
    for i, s in enumerate(design):
        fds = [([cols[a] for a in X], cols[A]) for X, A in (s.get("fds") or [])] if how else []
        out.append(("t%d" % i, [cols[a] for a in s["attrs"]], [[cols[a] for a in K] for K in s["keys"]], fds))
    return out


DROP = """begin
 for a in (select assertion_name n from dba_assertions where owner = 'BENCH') loop
  execute immediate 'drop assertion bench.' || a.n; end loop;
 for t in (select table_name n from dba_tables where owner = 'BENCH' and regexp_like(table_name, '^T[0-9]+$')) loop
  execute immediate 'drop table bench.' || t.n || ' purge'; end loop;
end;
/"""


def build_script(tabs, enabled):
    q = [DROP]
    for t, cs, keys, fds in tabs:
        q.append("create table %s (%s) as select distinct %s from src;" % (t, ", ".join(c + " not null" for c in cs), ", ".join(cs)))
        for j, K in enumerate(keys):
            q.append("alter table %s add constraint %s_k%d unique (%s);" % (t, t, j, ", ".join(K)))
        for j, X in enumerate(dict.fromkeys(tuple(X) for X, _ in fds)):
            if not any(K[:len(X)] == list(X) for K in keys):
                q.append("create index %s_i%d on %s (%s);" % (t, j, t, ", ".join(X)))
        q.append("exec dbms_stats.gather_table_stats('BENCH', '%s');" % t.upper())
    q.append("select 'BUILT ' || to_char(systimestamp, 'SSSSS.FF3') from dual;")
    for t, cs, keys, fds in tabs:
        for j, (X, A) in enumerate(fds):
            q.append("create assertion %s_a%d check (not exists (select 'v' from %s a, %s b where %s and a.%s <> b.%s));" % (
                t, j, t, t, " and ".join("a.%s = b.%s" % (x, x) for x in X), A, A))
            if not enabled:
                q.append("alter assertion %s_a%d disable;" % (t, j))
    q.append("select 'CHECKED ' || to_char(systimestamp, 'SSSSS.FF3') from dual;")
    # the measurement starts with an empty redo log, whose size (4 GB) holds the insertion of all but the largest designs
    q.append("alter session set container=CDB$ROOT;\nalter system switch logfile;\nalter system checkpoint;")
    return "\n".join(q)


def insert_block(tabs, lo, hi, end, each="null"):
    """inserts the batches lo .. hi, with the statement `each` after a batch and the statement `end` after the last one"""
    body = []
    for t, cs, keys, _ in tabs:
        body.append("  insert into %s (%s) select distinct %s from rec r where r.batch = b and not exists "
                    "(select 1 from %s t where %s);" % (t, ", ".join(cs), ", ".join("r." + c for c in cs), t,
                                                        " and ".join("t.%s = r.%s" % (k, k) for k in keys[0])))
    parts = [body[i:i + 200] for i in range(0, len(body), 200)]      # a PL/SQL unit per 200 tables
    procs = "\n".join(" procedure p%d(b number) is begin\n%s\n end;" % (i, "\n".join(p)) for i, p in enumerate(parts))
    return """declare
 t0 timestamp; d interval day to second;
%s
begin
 t0 := systimestamp;
 for b in %d .. %d loop
%s
  %s;
 end loop;
 %s;
 d := systimestamp - t0;
 dbms_output.put_line('SECONDS ' || to_char(extract(hour from d) * 3600 + extract(minute from d) * 60 + extract(second from d), 'FM99990.000000'));
end;
/
""" % (procs, lo, hi, "\n".join("  p%d(b);" % i for i in range(len(parts))), each, end)


STATS = """select 'STAT {0} ' || n.name || ' = ' || s.value from v$mystat s join v$statname n using (statistic#)
 where n.name in ('CPU used by this session', 'parse count (hard)');
select 'WAIT {0} ' || event || ' = ' || time_waited_micro from v$session_event
 where sid = sys_context('userenv', 'sid') and wait_class <> 'Idle';
"""


def clock(out, word):
    return float(re.search(word + r" ([\d.]+)", out).group(1))


def run(name, size, reps, modes, budget, warmups=1):
    rec = e1_record(name)
    n, Da = atomic(name)
    con = connect()
    h = Harness(name, con, rec, n, Da, [size], reps, verbose=False, out=os.devnull)
    h.cur.execute("SELECT %s FROM %s" % (", ".join(h.cols), h.src))
    sql("drop", DROP)            # an aborted run may have left its tables
    load("src", h.cols, h.cur.fetchall())
    con.commit()
    designs = {m: tables_of(rec["designs"][m.partition("-")[0]], h.cols, m.startswith("3nf-")) for m in modes}
    out = open(os.path.join(ROOT, "results", "e3ora_%s.jsonl" % name), "a", encoding="utf-8", newline="\n")
    seconds, extra, info, spent = {m: [] for m in modes}, {m: [] for m in modes}, {}, {m: 0 for m in modes}
    for rep in range(reps):
        warmup = (size + BATCH - 1) // BATCH + 1        # the batch after the measured ones
        load("rec", h.cols, h.records(size, rep) + [None] * (-size % BATCH) + h.records(BATCH, rep), batch=True)
        for m in modes:
            if spent[m] > budget or m[-1] == "1" and rep >= REPS_ONE:
                continue
            tabs = designs[m]
            b = sql("build", build_script(tabs, m.startswith("3nf-a")), timeout=4 * budget)
            o = sql("insert", insert_block(tabs, warmup, warmup, "rollback") * warmups + ("alter system checkpoint;\n" if warmups > 1 else "") + STATS.format("a")
                    + insert_block(tabs, 1, warmup - 1, "commit", "null" if m[-1] == "1" else "commit")
                    + STATS.format("b") + "".join("select 'ROWS ' || count(*) from %s;\n" % t for t, _, _, _ in tabs), timeout=2 * budget)
            *warm, s = [float(x) for x in re.findall(r"SECONDS ([\d.]+)", o)]
            stat = {(k, a): int(v) for k, a, v in re.findall(r"STAT (\w) (.*?) = (\d+)", o)}
            cpu, hard = [stat["b", a] - stat["a", a] for a in ("CPU used by this session", "parse count (hard)")]
            w = {(k, e): int(v) for k, e, v in re.findall(r"WAIT (\w) (.*?) = (\d+)", o)}
            waits = {e: round((v - w.get(("a", e), 0)) / 1e6, 3) for (k, e), v in w.items() if k == "b"}
            waits = {e: v for e, v in sorted(waits.items(), key=lambda x: -x[1]) if v >= 0.01}
            seconds[m].append(s)
            extra[m].append((round(cpu / 100, 2), hard, waits))
            spent[m] += s
            info[m] = {"rows": sum(map(int, re.findall(r"ROWS (\d+)", o))),
                       "validate_seconds": round(clock(b, "CHECKED") - clock(b, "BUILT"), 3)}
            print("%s %s rep %d: %.3f s (cpu %.2f s, %d hard parses; warm-up %.3f s), validation %.1f s, %d rows, waits %s" % (
                time.strftime("%H:%M:%S"), m, rep, s, cpu / 100, hard, warm[-1], info[m]["validate_seconds"], info[m]["rows"], waits), flush=True)
            if m == "3nf-a" and rep == 0:
                info[m]["rejects"] = violation_rejected(tabs)
    for m in modes:
        tabs = designs[m]
        r = {"set": name, "mode": m, "size": size, "records": h.rows, "tables": len(tabs),
             "keys": sum(len(t[2]) for t in tabs), "assertions": sum(len(t[3]) for t in tabs), "seconds": seconds[m],
             "cpu_seconds": [x[0] for x in extra[m]], "hard_parses": [x[1] for x in extra[m]],
             "waits": [x[2] for x in extra[m]], "warmups": warmups,
             "mean": statistics.mean(seconds[m]), "sd": statistics.pstdev(seconds[m])}
        r.update(info[m])
        out.write(json.dumps(r) + "\n")
        print("%-10s %-7s %4d tables %4d assertions  %.3f s (sd %.3f)" % (name, m, r["tables"], r["assertions"], r["mean"], r["sd"]), flush=True)
    if "3nf-a" in info and "3nf-d" in info:
        assert info["3nf-a"]["rows"] == info["3nf-d"]["rows"], info
    out.close()
    con.close()


def violation_rejected(tabs):
    """inserts a row that agrees with a stored row on X and differs on A, with fresh values elsewhere"""
    t, cs, keys, fds = next(x for x in tabs if x[3])
    X, A = fds[0]
    o = sql("violate", "insert into %s (%s) select %s from %s where rownum = 1;\nrollback;" % (
        t, ", ".join(cs), ", ".join(c if c in X else "'~fresh_%d'" % i for i, c in enumerate(cs)), t), check=False)
    assert "ORA-08601" in o, o
    return True


def main():
    args, names = sys.argv[1:], []
    size, reps, modes, budget, warmups = 10000, 5, MODES, 7200, 1
    i = 0
    while i < len(args):
        if args[i] == "--size":
            size = int(args[i + 1]); i += 2
        elif args[i] == "--reps":
            reps = int(args[i + 1]); i += 2
        elif args[i] == "--modes":
            modes = args[i + 1].split(","); i += 2
        elif args[i] == "--budget":
            budget = int(args[i + 1]); i += 2
        elif args[i] == "--warmups":
            warmups = int(args[i + 1]); i += 2
        else:
            names.append(args[i]); i += 1
    for name in names:
        run(name, size, reps, modes, budget, warmups)


if __name__ == "__main__":
    main()
