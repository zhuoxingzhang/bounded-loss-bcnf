r"""workload.py: a query workload on TPC-DS over the designs of 3NF synthesis and of Repair in PostgreSQL.

The data are the 2,685,687 sales of the set tpcds (store_sales joined with item, store and date_dim, scale factor 1),
here with typed columns (integers, numeric(7,2), dates and text; a missing value is NULL, and no
declared key of a design has an attribute with missing values). The designs:

  orig      the universal relation with its minimal keys
  3nf       the 3NF synthesis (iCONF)
  repair    the BCNF design of Repair

Every design has a table per schema with the distinct projection of the data and a UNIQUE constraint per declared key,
and no other index.

The workload has two selective lookups that use a few attributes, all templates of TPC-DS that read these four tables
only and no other fact table, up to the choice between near duplicates (Q3, Q42, Q43, Q53, Q65, Q89, Q98 and the
single-table Q28, with the qualification parameters of the specification), and the export of the sales of a month
with attributes of all four tables. Every query is written once, over the universal relation u. For each design, the
reference u(a1, ..., ak) becomes the join of the fewest tables that reach the attributes a1, ..., ak from a table with
a key of the required grain, where every further table is joined on one of its declared keys. Each step keeps exactly
one row per row, so the rewritten queries are equivalent on every instance that satisfies the FDs; the driver compares
the results of all designs as well.

PostgreSQL searches all join orders (join_collapse_limit = from_collapse_limit = 20, geqo = off), since its default limit
of eight tables misses the good plans of the larger joins, and runs without parallel workers and with work_mem = 64MB.
Every query is a prepared statement with a generic plan, so that the times exclude planning, which the results report
apart. A query runs once unmeasured and then `reps` times; a lookup runs for 1,000 random parameters per repetition,
with the mean as its time. The results also hold the time of the first run with the default settings of the planner
(`default`, null after 60 seconds).

usage: python src/workload.py [--reps 5] [--keep]
       results/workload_tpcds.jsonl and results/workload_tpcds_plans.json (EXPLAIN ANALYZE of every query)
"""
import hashlib, json, os, random, re, statistics, sys, time
import psycopg2, psycopg2.errors
from fdlib import *
from pgdb import connect, qi
from e3 import e1_record, atomic
import meaningful

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NAMES = meaningful.SETS["tpcds"][0]
ID = {a: i for i, a in enumerate(NAMES)}
LOOKUPS = 1000
SETTINGS = ["SET max_parallel_workers_per_gather = 0", "SET work_mem = '64MB'", "SET jit = off", "SET plan_cache_mode = force_generic_plan"]
SEARCH = ["SET join_collapse_limit = 20", "SET from_collapse_limit = 20", "SET geqo = off"]
DEFAULT = ["RESET join_collapse_limit", "RESET from_collapse_limit", "RESET geqo"]

TEXT = {"i_item_id", "i_item_desc", "i_brand", "i_class", "i_category", "i_manufact", "i_size", "i_formulation",
        "i_color", "i_units", "i_container", "i_product_name", "s_store_id", "s_store_name", "s_hours", "s_manager",
        "s_geography_class", "s_market_desc", "s_market_manager", "s_division_name", "s_company_name",
        "s_street_number", "s_street_name", "s_street_type", "s_suite_number", "s_city", "s_county", "s_state", "s_zip",
        "s_country", "d_date_id", "d_day_name", "d_quarter_name", "d_holiday", "d_weekend", "d_following_holiday",
        "d_current_day", "d_current_week", "d_current_month", "d_current_quarter", "d_current_year"}
MONEY = {a for a in NAMES if re.match(r"ss_(wholesale_cost|list_price|sales_price|ext_|coupon|net_)", a)} | {
    "i_current_price", "i_wholesale_cost", "s_gmt_offset", "s_tax_precentage"}


def sqltype(a):
    return "text" if a in TEXT else "numeric(7,2)" if a in MONEY else "date" if a == "d_date" else "integer"


# every {u: a1 a2 ...} is the projection of the universal relation on the attributes, one row per sale; {i: ...} is the
# distinct projection, whose attributes before the bar are a key of it
QUERIES = {
    "Receipt": ("the items, quantities and prices of a ticket",
                """SELECT i_item_sk, i_item_desc, ss_quantity, ss_sales_price
                   FROM {u: ss_ticket_number i_item_sk i_item_desc ss_quantity ss_sales_price} WHERE ss_ticket_number = $1"""),
    "Revision": ("the revision and the price of an item that was valid on a date",
                 """SELECT i_item_sk, i_current_price FROM {i: i_item_id d_date | i_item_sk i_current_price}
                    WHERE i_item_id = $1 AND d_date = $2"""),
    "Q3": ("brands of a manufacturer in November",
           """SELECT d_year, i_brand_id, i_brand, sum(ss_ext_sales_price) sum_agg
              FROM {u: d_year d_moy i_brand_id i_brand i_manufact_id ss_ext_sales_price}
              WHERE i_manufact_id = 128 AND d_moy = 11 GROUP BY d_year, i_brand, i_brand_id
              ORDER BY d_year, sum_agg DESC, i_brand_id LIMIT 100"""),
    "Q42": ("categories of a manager in a month",
            """SELECT d_year, i_category_id, i_category, sum(ss_ext_sales_price) s
               FROM {u: d_year d_moy i_category_id i_category i_manager_id ss_ext_sales_price}
               WHERE i_manager_id = 1 AND d_moy = 11 AND d_year = 2000 GROUP BY d_year, i_category_id, i_category
               ORDER BY s DESC, d_year, i_category_id, i_category LIMIT 100"""),
    "Q43": ("sales of the stores by the day of the week",
            """SELECT s_store_name, s_store_id, %s FROM {u: s_store_name s_store_id s_gmt_offset d_year d_day_name ss_sales_price}
               WHERE s_gmt_offset = -5 AND d_year = 2000 GROUP BY s_store_name, s_store_id
               ORDER BY s_store_name, s_store_id LIMIT 100""" % ", ".join(
                "sum(CASE WHEN d_day_name = '%s' THEN ss_sales_price END)" % d for d in
                ("Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"))),
    "Q53": ("quarterly sales of manufacturers against their average",
            """SELECT * FROM (SELECT i_manufact_id, sum(ss_sales_price) sum_sales,
                 avg(sum(ss_sales_price)) OVER (PARTITION BY i_manufact_id) avg_quarterly_sales
               FROM {u: i_manufact_id i_category i_class i_brand d_qoy d_month_seq ss_sales_price}
               WHERE d_month_seq BETWEEN 1200 AND 1211
                 AND ((i_category IN ('Books', 'Children', 'Electronics')
                       AND i_class IN ('personal', 'portable', 'reference', 'self-help')
                       AND i_brand IN ('scholaramalgamalg #14', 'scholaramalgamalg #7', 'exportiunivamalg #9', 'scholaramalgamalg #9'))
                   OR (i_category IN ('Women', 'Music', 'Men')
                       AND i_class IN ('accessories', 'classical', 'fragrances', 'pants')
                       AND i_brand IN ('amalgimporto #1', 'edu packscholar #1', 'exportiimporto #1', 'importoamalg #1')))
               GROUP BY i_manufact_id, d_qoy) t
               WHERE CASE WHEN avg_quarterly_sales > 0 THEN abs(sum_sales - avg_quarterly_sales) / avg_quarterly_sales END > 0.1
               ORDER BY avg_quarterly_sales, sum_sales, i_manufact_id LIMIT 100"""),
    "Q65": ("items that sell below a tenth of the average revenue of their store",
            """WITH sa AS (SELECT s_store_sk, s_store_name, i_item_sk, i_item_desc, i_current_price, i_wholesale_cost, i_brand,
                 sum(ss_sales_price) revenue
               FROM {u: s_store_sk s_store_name i_item_sk i_item_desc i_current_price i_wholesale_cost i_brand d_month_seq ss_sales_price}
               WHERE d_month_seq BETWEEN 1176 AND 1187
               GROUP BY s_store_sk, s_store_name, i_item_sk, i_item_desc, i_current_price, i_wholesale_cost, i_brand)
               SELECT s_store_name, i_item_desc, revenue, i_current_price, i_wholesale_cost, i_brand
               FROM sa JOIN (SELECT s_store_sk, avg(revenue) ave FROM sa GROUP BY s_store_sk) sb USING (s_store_sk)
               WHERE revenue <= 0.1 * ave
               ORDER BY s_store_name, i_item_desc, revenue, i_current_price, i_wholesale_cost, i_brand LIMIT 100"""),
    "Q89": ("monthly sales of classes against their average",
            """SELECT * FROM (SELECT i_category, i_class, i_brand, s_store_name, s_company_name, d_moy, sum(ss_sales_price) sum_sales,
                 avg(sum(ss_sales_price)) OVER (PARTITION BY i_category, i_brand, s_store_name, s_company_name) avg_monthly_sales
               FROM {u: i_category i_class i_brand s_store_name s_company_name d_moy d_year ss_sales_price}
               WHERE d_year = 1999 AND ((i_category IN ('Books', 'Electronics', 'Sports') AND i_class IN ('computers', 'stereo', 'football'))
                 OR (i_category IN ('Men', 'Jewelry', 'Women') AND i_class IN ('shirts', 'birdal', 'dresses')))
               GROUP BY i_category, i_class, i_brand, s_store_name, s_company_name, d_moy) t
               WHERE CASE WHEN avg_monthly_sales <> 0 THEN abs(sum_sales - avg_monthly_sales) / avg_monthly_sales END > 0.1
               ORDER BY sum_sales - avg_monthly_sales, s_store_name, i_category, i_class, i_brand, d_moy, sum_sales LIMIT 100"""),
    "Q98": ("revenue of the items of three categories within a month",
            """SELECT i_item_id, i_item_desc, i_category, i_class, i_current_price, sum(ss_ext_sales_price) itemrevenue,
                 sum(ss_ext_sales_price) * 100 / sum(sum(ss_ext_sales_price)) OVER (PARTITION BY i_class) revenueratio
               FROM {u: i_item_id i_item_desc i_category i_class i_current_price d_date ss_ext_sales_price}
               WHERE i_category IN ('Sports', 'Books', 'Home') AND d_date BETWEEN date '1999-02-22' AND date '1999-03-24'
               GROUP BY i_item_id, i_item_desc, i_category, i_class, i_current_price
               ORDER BY i_category, i_class, i_item_id, i_item_desc, revenueratio"""),
    "Q28": ("average and distinct list prices in six ranges of quantities",
            """WITH s AS MATERIALIZED (SELECT * FROM {u: ss_quantity ss_list_price ss_coupon_amt ss_wholesale_cost})
               SELECT %s""" % ", ".join(
                "(SELECT (avg(ss_list_price), count(ss_list_price), count(DISTINCT ss_list_price)) FROM s WHERE ss_quantity BETWEEN %d AND %d "
                "AND (ss_list_price BETWEEN %d AND %d OR ss_coupon_amt BETWEEN %d AND %d OR ss_wholesale_cost BETWEEN %d AND %d)) b%d"
                % (q, q + (5 if q == 0 else 4), l, l + 10, c, c + 1000, w, w + 20, i) for i, (q, l, c, w) in enumerate(
                    [(0, 8, 459, 57), (6, 90, 2323, 31), (11, 142, 12214, 79), (16, 135, 6071, 38), (21, 122, 836, 17), (26, 154, 7326, 7)]))),
    "Export": ("all sales of a month with attributes of the item, the store and the date",
               """SELECT * FROM {u: ss_ticket_number i_item_sk d_date s_store_name i_item_desc i_brand i_category ss_quantity
                                    ss_sales_price ss_net_paid ss_net_profit d_year d_moy} WHERE d_year = 2001 AND d_moy = 12"""),
}

# the cleaned data hold their text in upper case
QUERIES = {q: (what, re.sub(r"'[^']*'", lambda m: m.group().upper(), text)) for q, (what, text) in QUERIES.items()}


def designs():
    rec = e1_record("tpcds")
    n, Da = atomic("tpcds")
    plain = lambda d: [(mask(s["attrs"]), [mask(k) for k in s["keys"]]) for s in d]
    return n, Da, {d: plain(rec["designs"][d]) for d in ("orig", "3nf", "repair")}


def cover(design, pages, needed, grain, seed=1, tries=60):
    """[(table, join attributes)]: the fewest tables (with the fewest pages) whose join by declared keys reaches the
    attributes `needed` from a first table that has a key of the grain"""
    def chain(first, allowed):
        order, reached, rest = [(first, 0)], design[first][0], set(allowed) - {first}
        while needed & ~reached and rest:
            step = [(i, K) for i in rest for K in design[i][1] if K & ~reached == 0]
            if not step:
                return None
            for i in sorted({i for i, _ in step}):
                order.append((i, design[i][0] & reached))
                reached |= design[i][0]
                rest.discard(i)
        return order if needed & ~reached == 0 else None
    rng = random.Random(seed)
    best = None
    for first in range(len(design)):
        if not grain(design[first]):
            continue
        if chain(first, range(len(design))) is None:
            continue
        for _ in range(tries):
            keep = list(range(len(design)))
            rng.shuffle(keep)
            keep.sort(key=lambda i: popcount(design[i][0] & needed) > 0)      # tables without needed attributes first
            for i in list(keep):
                if i != first and chain(first, [j for j in keep if j != i]) is not None:
                    keep.remove(i)
            c = (len(keep), sum(pages[i] for i in keep), sorted(keep))
            if best is None or c < best[0]:
                best = (c, chain(first, keep))
    return best[1]


def rewrite(Da, design, pages, prefix, text):
    """the query over the tables of the design, and the number of its tables"""
    R = (1 << Da.n) - 1
    used = []

    def item(m):
        kind, attrs = m.group(1), m.group(2).replace("|", " ").split()
        need = mask(ID[a] for a in attrs)
        if kind == "u":       # one row per sale: every key of the first table is a key of R
            grain = lambda s: Da.closure(s[0]) == R
        else:                 # one row per value of the key before the bar
            key = mask(ID[a] for a in m.group(2).split("|")[0].split())
            grain = lambda s: any(Da.closure(K) == Da.closure(key) for K in s[1]) or len(design) == 1
        order = cover(design, pages, need, grain)
        used.append(len(order))
        where, sql = {}, []
        for i, common in order:
            on = " AND ".join("t%d.%s = %s.%s" % (i, NAMES[a], where[a], NAMES[a]) for a in bits(common))
            sql.append("w.%s t%d%s" % (qi("%s_%d" % (prefix, i)), i, " ON " + on if sql else ""))
            for a in bits(design[i][0]):
                where.setdefault(a, "t%d" % i)
        distinct = "DISTINCT " if kind == "i" and len(design) == 1 else ""
        return "(SELECT %s%s FROM %s) u" % (distinct, ", ".join("%s.%s" % (where[ID[a]], a) for a in attrs), " JOIN ".join(sql))
    return re.sub(r"\{([ui]):([^}]*)\}", item, text), used[0]


def digest(rows):
    return hashlib.md5("\n".join(sorted(map(repr, rows))).encode()).hexdigest()


def main(reps=5, keep=False):
    n, Da, ds = designs()
    con = connect()
    cur = con.cursor()
    for s in SETTINGS + SEARCH:
        cur.execute(s)
    src = e1_source(cur)
    cur.execute("DROP TABLE IF EXISTS w.tpcds_typed")
    cur.execute("CREATE TABLE w.tpcds_typed AS SELECT %s FROM src.tpcds" % ", ".join(
        "nullif(%s, '?')::%s AS %s" % (c, sqltype(a), a) for a, c in zip(NAMES, src)))
    con.commit()
    out = open(os.path.join(ROOT, "results", "workload_tpcds.jsonl"), "w", encoding="utf-8", newline="\n")
    plans, results = {}, {}
    rng = random.Random(1)
    cur.execute("SELECT ss_ticket_number, i_item_id, d_date FROM w.tpcds_typed ORDER BY ss_ticket_number, i_item_sk")
    sales = cur.fetchall()
    params = {"Receipt": [[(s[0],) for s in rng.choices(sales, k=LOOKUPS)] for _ in range(reps + 1)],
              "Revision": [[s[1:] for s in rng.choices(sales, k=LOOKUPS)] for _ in range(reps + 1)]}
    del sales
    for name, design in ds.items():
        pages = []
        for i, (S, keys) in enumerate(design):
            t = "w." + qi("%s_%d" % (name, i))
            cols = ", ".join(NAMES[a] for a in bits(S))
            cur.execute("DROP TABLE IF EXISTS %s" % t)
            cur.execute("CREATE TABLE %s AS SELECT DISTINCT %s FROM w.tpcds_typed" % (t, cols))
            for j, K in enumerate(keys):
                cur.execute("ALTER TABLE %s ADD UNIQUE (%s)" % (t, ", ".join(NAMES[a] for a in bits(K))))
            con.commit()
            con.autocommit = True
            cur.execute("VACUUM ANALYZE %s" % t)
            cur.execute("SELECT pg_relation_size(%s) / 8192, pg_total_relation_size(%s)", (t, t))
            pages.append(cur.fetchone())
            con.autocommit = False
        size = sum(p[1] for p in pages)
        pages = [p[0] for p in pages]
        print("%s %s: %d tables, %.2f GB" % (time.strftime("%H:%M:%S"), name, len(design), size / 1e9), flush=True)
        for q, (what, text) in QUERIES.items():
            sql, tables = rewrite(Da, design, pages, name, text)
            times, rows = [], None
            con.commit()
            lookup = q in params
            head = "PREPARE q%s AS " % ("" if not lookup else "(integer)" if q == "Receipt" else "(text, date)")
            call = "EXECUTE q(%s)" % ", ".join(["%s"] * len(params[q][0][0])) if lookup else "EXECUTE q"
            default = None
            if not lookup:          # one run with the default settings of the planner, planning included
                for c in DEFAULT + ["SET statement_timeout = '60s'"]:
                    cur.execute(c)
                con.commit()
                t0 = time.perf_counter()
                try:
                    cur.execute(sql)
                    cur.fetchall()
                    default = time.perf_counter() - t0
                except psycopg2.errors.QueryCanceled:
                    con.rollback()
                for c in SEARCH + ["RESET statement_timeout"]:
                    cur.execute(c)
                con.commit()
            cur.execute("DEALLOCATE ALL")
            cur.execute(head + sql)
            for rep in range(reps + 1):
                got = []
                t0 = time.perf_counter()
                for p in params[q][rep] if lookup else [None]:
                    cur.execute(call, p)
                    got += cur.fetchall()
                times.append((time.perf_counter() - t0) / (LOOKUPS if lookup else 1))
                if rep == 1:
                    rows = got
            explain = cur.mogrify("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + call, params[q][1][0] if lookup else None)
            cur.execute("EXPLAIN (SUMMARY, FORMAT JSON) " + re.sub(r"\$\d", "%s", sql), params[q][1][0] if lookup else None)
            planning = cur.fetchone()[0][0]["Planning Time"] / 1000
            cur.execute(explain)
            plans["%s %s" % (q, name)] = {"sql": re.sub(r"\s+", " ", sql), "plan": cur.fetchone()[0][0]}
            con.commit()
            assert rows and all(any(r[i] is not None for r in rows) for i in range(len(rows[0]))), "%s returns nothing" % q
            d = digest(rows)
            assert results.setdefault(q, d) == d, "the results of %s differ on %s" % (q, name)
            r = {"query": q, "what": what, "design": name, "tables": tables, "rows": len(rows), "seconds": times[1:], "default": default, "planning": planning,
                 "mean": statistics.mean(times[1:]), "sd": statistics.pstdev(times[1:]), "design_tables": len(design), "design_bytes": size}
            out.write(json.dumps(r) + "\n")
            out.flush()
            print("  %-9s %3d tables  %10.3f ms (sd %.3f)  %d rows, planning %.1f ms, default settings %s" % (
                q, tables, 1000 * r["mean"], 1000 * r["sd"], len(rows), 1000 * planning, default and "%.0f ms" % (1000 * default)), flush=True)
        if not keep:
            for i in range(len(design)):
                cur.execute("DROP TABLE w." + qi("%s_%d" % (name, i)))
            con.commit()
    cur.execute("DROP TABLE w.tpcds_typed")
    con.commit()
    out.close()
    with open(os.path.join(ROOT, "results", "workload_tpcds_plans.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(plans, f, indent=1)


def e1_source(cur):
    cur.execute("SELECT count(*) FROM information_schema.columns WHERE table_schema = 'src' AND table_name = 'tpcds'")
    assert cur.fetchone()[0] == len(NAMES)
    return ["c%d" % i for i in range(len(NAMES))]


if __name__ == "__main__":
    a = sys.argv[1:]
    main(int(a[a.index("--reps") + 1]) if "--reps" in a else 5, "--keep" in a)
