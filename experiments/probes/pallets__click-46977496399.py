import json, click
from click.testing import CliRunner
out = {}
NORM = {"lower": lambda x: x.lower(), "dash": lambda x: x.replace("_", "-"), "under": lambda x: x.replace("-", "_"), "none": None,
        "strip1": lambda x: x.rstrip("0123456789")}
def cli_for(fn):
    ctx = dict(token_normalize_func=fn) if fn else {}
    @click.group(context_settings=ctx)
    @click.option("--debug-mode")
    def cli(debug_mode): pass
    @cli.command(context_settings=ctx)
    @click.option("--name")
    @click.option("--foo-bar")
    @click.option("-x", "--exact", is_flag=True)
    def hello(**kw): click.echo(sorted(kw.items()))
    @cli.command("sync-all")
    def s(): click.echo("sync")
    @cli.command("status")
    def st(): click.echo("status")
    return cli
for n, fn in NORM.items():
    cli = cli_for(fn)
    for a in [["HELO"], ["helo"], ["hello", "--NAM", "x"], ["hello", "--nam"], ["hello", "--FOO_BAZ"], ["hello", "--foo_baz=1"], ["Sync_Al"], ["sync_al"],
              ["--DEBUG-MOD", "1", "hello"], ["--debug_mod", "1"], ["hello", "-Z"], ["hello", "--NAME", "A"], ["STATUS"], ["zzz"], ["hello", "--ZZZ"], ["hello", "--exact9"], ["-q"], ["--"]]:
        r = CliRunner().invoke(cli, a)
        out[f"{n} {' '.join(a)}"] = [r.exit_code, r.output[-300:]]
for n, fn in NORM.items():
    cli = cli_for(fn)
    try: cli.main(["hello", "--NAM", "x"], standalone_mode=False)
    except click.UsageError as e: out[f"exc option {n}"] = [e.message, sorted(e.possibilities or [])]
    try: cli.main(["HELO"], standalone_mode=False)
    except click.UsageError as e: out[f"exc command {n}"] = [e.message, sorted(getattr(e, "possibilities", None) or [])]
print("@@PROBE@@" + json.dumps(out))
