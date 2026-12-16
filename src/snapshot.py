r"""snapshot.py: the immutable snapshot of the records of E3 and E4 (release v1.0 of the repository).

The snapshot holds one file <set>.csv.gz per data set, with the records that the experiments read from src.<set>, in the
same order, under a header with the attribute names. Every value is quoted text and the marker of a missing value is the
string '?'. Two groups of sets differ:

  CODED      the values are replaced by codes v1, v2, ... per attribute, in the order of their first occurrence, since the
             originals hold personal data (ncvoter) or values whose redistribution is restricted or not settled. Equal
             values have equal codes, so the FDs, the losses and the integrity risks are those of the original records.
  GENERATED  TPC-DS has no file, since dsdgen generates the same records again (documented.py --load tpcds).

MANIFEST.csv lists the number of records and attributes, the SHA-256 checksum of the file, the checksum of the
uncompressed and uncoded records, the form, the source and the licence of every set. The files do not depend on the
time or the machine of the export, so an export can be compared with the release byte by byte.

usage: python3 src/snapshot.py --export <directory> [set ...]    write the files from PostgreSQL (pgdb.py)
       python3 src/snapshot.py --check <directory>               compare the files with MANIFEST.csv
       python3 src/snapshot.py --load <directory> [set ...]      load the files into src.<set>
"""
import sys, os, csv, gzip, hashlib, io
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fd_names, meaningful

UCI = "UCI Machine Learning Repository (%s), file of the HPI FD discovery benchmark"
SOURCES = {     # set: (source, licence)
    "abalone": (UCI % "Abalone, doi 10.24432/C55C7W", "CC BY 4.0"),
    "adult": (UCI % "Adult, doi 10.24432/C5XW20", "CC BY 4.0"),
    "breast": (UCI % "Breast Cancer Wisconsin (Original), doi 10.24432/C5HP4Z", "CC BY 4.0"),
    "bridges": (UCI % "Pittsburgh Bridges, doi 10.24432/C5RP5H", "CC BY 4.0"),
    "echo": (UCI % "Echocardiogram, doi 10.24432/C5QW24", "CC BY 4.0"),
    "hepatitis": (UCI % "Hepatitis, doi 10.24432/C5Q59J", "CC BY 4.0"),
    "letter": (UCI % "Letter Recognition, doi 10.24432/C5ZP40", "CC BY 4.0"),
    "ncvoter": ("file ncvoter_1001r_19c.csv of the HPI FD discovery benchmark", "codes only"),
    "weather": ("table china_weather of the experiments of iConf (SIGMOD 2025)", "see the artifact of iConf"),
    "food": ("City of Chicago, Food Inspections (4ijn-s7e5), download of 14 October 2026, cleaned by documented.py", "codes only"),
    "pricepaid": ("HM Land Registry, Price Paid Data of 2024, download of 14 October 2026, cleaned by documented.py",
                  "codes only; contains HM Land Registry data (c) Crown copyright and database right 2024, licensed under the "
                  "Open Government Licence v3.0"),
    "hospital": ("clean hospital data of Raha (github.com/BigDaMa/raha), cleaned by documented.py", "Apache License 2.0"),
    "tpcds": ("dsdgen of tpcds-kit (commit 5a3a817), scale factor 1, joined by documented.py", "not distributed"),
}
CODED = {"ncvoter", "food", "pricepaid"}
GENERATED = {"tpcds"}
MEANINGFUL = {"food": "food+c1", "pricepaid": "uk", "hospital": "hospital", "tpcds": "tpcds"}
BENCHMARK = {"breast": "breast(null)", "bridges": "bridges(null)", "echo": "echo(null)", "hepatitis": "hepatitis(null)",
             "letter": "letter(non-dup)", "ncvoter": "ncvoter(null)"}
FIELDS = ["set", "records", "attributes", "form", "bytes", "sha256", "sha256_records", "source", "licence"]


def header(name, n):
    """the attribute names of src.<name>, which has n columns"""
    names = meaningful.SETS[MEANINGFUL[name]][0] if name in MEANINGFUL else fd_names.names_of(BENCHMARK.get(name, name), n)
    assert len(names) == n == len(set(names)), name
    return names


class Text(io.RawIOBase):
    """the target of the export: hashes the records and writes them, coded or not, to a compressed file (or nowhere)"""
    def __init__(self, path, names, coded):
        self.gz = self.raw = None
        if path:
            self.raw = open(path, "wb")
            self.gz = gzip.GzipFile(filename="", mode="wb", compresslevel=9, fileobj=self.raw, mtime=0)
            self.gz.write(line(names))
        self.codes = [{"?": "?"} for _ in names] if coded else None
        self.sha = hashlib.sha256(line(names))
        self.rest = b""

    def writable(self):
        return True

    def write(self, b):
        b = bytes(b)
        self.sha.update(b)
        if self.codes is None:
            if self.gz:
                self.gz.write(b)
        else:                   # whole records only: a quoted value may contain line ends, so the quotes must be even
            self.rest += b
            cut = self.rest.rfind(b'"\n')
            while cut >= 0 and self.rest.count(b'"', 0, cut + 1) % 2:
                cut = self.rest.rfind(b'"\n', 0, cut)
            if cut >= 0:
                head, self.rest = self.rest[:cut + 2], self.rest[cut + 2:]
                self.encode(head)
        return len(b)

    def encode(self, b):
        out = []
        for r in csv.reader(io.StringIO(b.decode("utf-8"), newline="")):
            out.append(line([c.setdefault(v, "v%d" % len(c)) for c, v in zip(self.codes, r, strict=True)]))
        self.gz.write(b"".join(out))

    def close(self):
        if not self.closed:
            assert not self.rest
            if self.gz:
                self.gz.close()
                self.raw.close()
        super().close()


def line(values):
    out = io.StringIO()
    csv.writer(out, quoting=csv.QUOTE_ALL, lineterminator="\n").writerow(values)
    return out.getvalue().encode("utf-8")


def file_sha(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def manifest(d):
    path = os.path.join(d, "MANIFEST.csv")
    if not os.path.isfile(path):
        return {}
    with open(path, encoding="utf-8", newline="") as f:
        return {r["set"]: r for r in csv.DictReader(f)}


def export(d, sets):
    from pgdb import connect, qi
    os.makedirs(d, exist_ok=True)
    rows = manifest(d)
    con = connect()
    cur = con.cursor()
    cur.execute("SET synchronize_seqscans = off")       # the physical order, also while another session scans the table
    cur.execute("SET max_parallel_workers_per_gather = 0")
    for name in sets:
        cur.execute("SELECT attname FROM pg_attribute WHERE attrelid = %s::regclass AND attnum > 0 AND NOT attisdropped ORDER BY attnum",
                    ("src." + qi(name),))
        cols = [c for c, in cur.fetchall()]
        cur.execute("SELECT %s FROM src.%s" % (", ".join("count(*) FILTER (WHERE %s IS NULL)" % c for c in cols), qi(name)))
        assert not any(cur.fetchone()), "%s has NULLs" % name
        path = None if name in GENERATED else os.path.join(d, name + ".csv.gz")
        out = Text(path, header(name, len(cols)), name in CODED)
        cur.copy_expert("COPY (SELECT %s FROM src.%s) TO STDOUT (FORMAT csv, FORCE_QUOTE *)" % (", ".join(cols), qi(name)), out)
        records, sha = cur.rowcount, out.sha.hexdigest()
        out.close()
        form = "generated" if name in GENERATED else "coded" if name in CODED else "original"
        size, fsha = (os.path.getsize(path), file_sha(path)) if path else ("", "")
        rows[name] = dict(zip(FIELDS, [name, records, len(cols), form, size, fsha, sha, *SOURCES[name]]))
        print("%-10s %9d records, %2d attributes, %s, %.1f MB" % (name, records, len(cols), form, (size or 0) / 1e6), flush=True)
    with open(os.path.join(d, "MANIFEST.csv"), "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, FIELDS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows[s] for s in SOURCES if s in rows)


def check(d):
    ok = True
    for name, r in manifest(d).items():
        if r["form"] == "generated":
            continue
        path = os.path.join(d, name + ".csv.gz")
        same = os.path.isfile(path) and file_sha(path) == r["sha256"]
        print("%-10s %s" % (name, "ok" if same else "DIFFERS"))
        ok &= same
    return ok


def load(d, sets):
    from pgdb import connect, qi
    con = connect()
    cur = con.cursor()
    cur.execute("CREATE SCHEMA IF NOT EXISTS src")
    for name in sets:
        n = int(manifest(d)[name]["attributes"])
        cur.execute("DROP TABLE IF EXISTS src.%s" % qi(name))
        cur.execute("CREATE TABLE src.%s (%s)" % (qi(name), ", ".join("c%d text" % i for i in range(n))))
        with gzip.open(os.path.join(d, name + ".csv.gz"), "rb") as f:
            cur.copy_expert("COPY src.%s FROM STDIN (FORMAT csv, HEADER true)" % qi(name), f)
        print("%-10s %9d records" % (name, cur.rowcount), flush=True)
        cur.execute("ANALYZE src.%s" % qi(name))
        con.commit()


if __name__ == "__main__":
    action, d, sets = sys.argv[1], sys.argv[2], sys.argv[3:] or [s for s in SOURCES if sys.argv[1] == "--export" or s not in GENERATED]
    if action == "--check":
        sys.exit(0 if check(d) else 1)
    {"--export": export, "--load": load}[action](d, sets)
