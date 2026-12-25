import json, logging, sqlite3, sqlglot
from sqlglot import ErrorLevel, parse_one
logging.disable(logging.CRITICAL)
out = {}
QUERIES = {
 "issue": "SELECT a FROM (SELECT 1 AS x, 2 AS y) AS c(a, b)", "fewer names": "SELECT a FROM (SELECT 1 AS x, 2 AS y) AS c(a)", "more names": "SELECT a FROM (SELECT 1 AS x) AS c(a, b)",
 "union": "SELECT a FROM (SELECT 1 UNION ALL SELECT 2) AS c(a)", "union aliased": "SELECT a FROM (SELECT 1 AS x UNION ALL SELECT 2 AS y) AS c(a)", "nested": "SELECT a FROM (SELECT b FROM (SELECT 1 AS x) AS d(b)) AS c(a)",
 "column": "SELECT a FROM (SELECT t.k FROM t) AS c(a)", "expression": "SELECT a, n FROM (SELECT k, COUNT(*) FROM t GROUP BY k) AS c(a, n)", "inner alias used": "SELECT a FROM (SELECT k AS x FROM t ORDER BY x) AS c(a)",
 "having alias": "SELECT a FROM (SELECT k AS x, COUNT(*) AS n FROM t GROUP BY k HAVING COUNT(*) > 0 ORDER BY n) AS c(a, m)", "star": "SELECT a FROM (SELECT * FROM t) AS c(a, b)", "star qualified": "SELECT a FROM (SELECT t.* FROM t) AS c(a, b)",
 "join": "SELECT c.a, d.b FROM (SELECT 1 AS x) AS c(a) JOIN (SELECT 1 AS y) AS d(b) ON c.a = d.b", "join tree": "SELECT * FROM (t JOIN u ON t.k = u.k) AS c(a, b)", "cte": "WITH c(a) AS (SELECT 1 AS x) SELECT a FROM c",
 "cte and subquery": "WITH c(a) AS (SELECT 1 AS x) SELECT z FROM (SELECT a FROM c) AS d(z)", "values": "SELECT a FROM (VALUES (1, 2)) AS c(a, b)", "quoted": 'SELECT "A b" FROM (SELECT 1 AS x) AS c("A b")', "no alias list": "SELECT x FROM (SELECT 1 AS x) AS c",
 "parenthesized": "SELECT a FROM ((SELECT 1 AS x)) AS c(a)", "in where": "SELECT 1 WHERE EXISTS (SELECT a FROM (SELECT 1 AS x) AS c(a) WHERE a = 1)", "lateral": "SELECT a FROM t, LATERAL (SELECT t.k AS x) AS c(a)", "distinct": "SELECT a FROM (SELECT DISTINCT k FROM t) AS c(a)",
 "window": "SELECT a, r FROM (SELECT k, ROW_NUMBER() OVER (ORDER BY k) FROM t) AS c(a, r)", "literal order": "SELECT a FROM (SELECT k AS x FROM t ORDER BY 1 LIMIT 1) AS c(a)", "table alias": "SELECT a FROM t AS c(a, b)", "union in parens": "SELECT a FROM ((SELECT 1 AS x) UNION ALL (SELECT 2)) AS c(a)",
}
def run(name, f):
    try: out[name] = f()
    except Exception as e: out[name] = f"{type(e).__name__}: {str(e)[:120]}"
def execute(sql):
    con = sqlite3.connect(":memory:"); con.execute("CREATE TABLE t (k, v)"); con.execute("INSERT INTO t VALUES (1, 'a'), (2, 'b')"); con.execute("CREATE TABLE u (k)"); con.execute("INSERT INTO u VALUES (1)")
    return [list(r) for r in con.execute(sql).fetchall()]
for n, q in QUERIES.items():
    for read in ("duckdb", "postgres"):
        for write in ("bigquery", "sqlite", "postgres", "snowflake", "mysql"):
            run(f"{n} {read}>{write}", lambda: sqlglot.transpile(q, read=read, write=write)[0])
    run(f"{n} raises", lambda: sqlglot.transpile(q, read="duckdb", write="sqlite", unsupported_level=ErrorLevel.RAISE)[0])
    run(f"{n} raises bq", lambda: sqlglot.transpile(q, read="duckdb", write="bigquery", unsupported_level=ErrorLevel.RAISE)[0])
    run(f"{n} runs", lambda: execute(sqlglot.transpile(q, read="duckdb", write="sqlite")[0]))
    def twice():
        tree = parse_one(q, read="duckdb"); before = tree.sql("duckdb"); tree.sql("bigquery"); tree.sql("sqlite")
        return tree.sql("duckdb") == before
    run(f"{n} input unchanged", twice)
print("@@PROBE@@" + json.dumps(out))
