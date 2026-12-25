import json, logging
from sqlglot import parse_one, exp
logging.disable(logging.CRITICAL)
out = {}
SQL = ["INTERVAL -'6' /* c */ DAY", "INTERVAL - /* a */ '6' DAY", "INTERVAL /* z */ -'6' DAY", "INTERVAL - /* a */ '6' /* b */ DAY", "INTERVAL -'6' DAY /* after */", "INTERVAL -'-6' /* c */ DAY", "INTERVAL -'+6' /* c */ DAY",
       "INTERVAL -'6.5' /* c */ HOUR", "INTERVAL -'6' DAY", "INTERVAL '6' /* c */ DAY", "INTERVAL -'NaN' /* c */ DAY", "INTERVAL -' 6' /* c */ DAY", "INTERVAL -'1-2' /* c */ YEAR TO MONTH", "INTERVAL -'6' /* sqlglot.meta audited */ DAY",
       "INTERVAL -'6' /* a */ /* b */ DAY", "SELECT x + INTERVAL -'6' /* c */ DAY FROM t", "INTERVAL -x /* c */ DAY", "INTERVAL - -'6' /* c */ DAY", "INTERVAL -'6' -- line\n DAY", "SELECT /* q */ INTERVAL -'6' /* c */ DAY /* d */, 1", "INTERVAL -('6' /* c */) DAY", "INTERVAL +'6' /* c */ DAY"]
for s in SQL:
    for read in ("trino", "presto", "athena", "mysql", "duckdb"):
        for write in (("trino", "duckdb", "spark") if read != "mysql" else ("mysql",)):
            try:
                tree = parse_one(s, read=read)
                node = tree.find(exp.Interval)
                out[f"{s} {read}>{write}"] = [tree.sql(write), [list(n.comments) for n in tree.walk() if n.comments], node and node.this.meta.get("audited"), repr(node and node.this)[:80]]
            except Exception as e: out[f"{s} {read}>{write}"] = f"{type(e).__name__}: {str(e)[:100]}"
print("@@PROBE@@" + json.dumps(out))
