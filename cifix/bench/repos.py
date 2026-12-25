"""The benchmark's source repos: active public Python repos that run pytest in GitHub Actions and need
no secrets. One recipe each: which workflow runs the tests and how to run pytest directly (tox/nox
can't install anything inside the network-less sandbox)."""

from __future__ import annotations

from pydantic import BaseModel, Field

from ..sandbox.docker import GENERIC_INSTALL

PYTEST = ["python", "-m", "pytest", "-q", "-p", "no:cacheprovider"]
# For CI that sets UV_EXCLUDE_NEWER="7 days": move the image's date limit (A's run start) a week earlier.
_WEEK_EARLIER = (
    "UV_EXCLUDE_NEWER=$(python -c \"import datetime as d, os; "
    "t = d.datetime.fromisoformat(os.environ['UV_EXCLUDE_NEWER'].replace('Z', '+00:00')); "
    "print(f'{t - d.timedelta(days=7):%Y-%m-%dT%H:%M:%SZ}')\") "
)


class RepoRecipe(BaseModel):
    repo: str
    workflows: list[str]  # workflow names (as shown in the Actions tab) that run pytest
    test_cmd: list[str] = Field(default_factory=lambda: [*PYTEST, "tests"])
    install: list[str] = Field(default_factory=lambda: list(GENERIC_INSTALL))
    apt_packages: list[str] = Field(default_factory=list)
    python: str = "3.12"  # when the job doesn't say
    max_tasks: int = 8  # keep any one repo from dominating
    test_timeout_s: int | None = None  # override the sandbox's limit (config test_timeout_s) for slow suites
    # job-name substring -> install steps used instead of `install` for pairs from such jobs (CI's dependency matrix)
    install_by_job: dict[str, list[str]] = Field(default_factory=dict)

    def install_for(self, job_name: str) -> list[str]:
        return next((v for k, v in self.install_by_job.items() if k in (job_name or "")), self.install)


# Picked 2026-12-18 from a probe of failed runs in the last 90 days (CI logs expire after 90 days);
# each recipe passed `cifix bench smoke` (full suite green at the default branch head) on 2026-12-19.
RECIPES: list[RepoRecipe] = [
    RepoRecipe(repo="pallets/click", workflows=["Tests"], apt_packages=["less"]),  # pager tests run `less`
    RepoRecipe(repo="Textualize/rich", workflows=["Test Rich module"]),
    RepoRecipe(repo="python-attrs/attrs", workflows=["CI"]),
    RepoRecipe(repo="marshmallow-code/marshmallow", workflows=["build"]),
    RepoRecipe(repo="pypa/packaging", workflows=["Test"]),
    RepoRecipe(repo="hynek/structlog", workflows=["CI"]),
    RepoRecipe(repo="arrow-py/arrow", workflows=["tests"]),
    # three proxy tests fetch example.com: the sandbox has no network
    RepoRecipe(repo="encode/httpx", workflows=["Test Suite"], test_cmd=[
        *PYTEST, "tests", "--deselect", "tests/client/test_proxies.py::test_async_proxy_close",
        "--deselect", "tests/client/test_proxies.py::test_sync_proxy_close"]),
    RepoRecipe(repo="pallets/werkzeug", workflows=["Tests"]),
    # tox.ini: dependency group cov-tests (includes tests) and extras d (blackd) and jupyter; 60 s suite
    RepoRecipe(repo="psf/black", workflows=["test"],
               install=["python /opt/cifix_install.py --groups tests --extras d,jupyter"]),
    # Added 2026-12-19 at the user's request ("Add more repos"), after screening ~80 repos by failed runs
    # of their test workflows in the last 90 days. Recipes use the defaults until `cifix bench smoke`
    # checks them, which happens only for repos whose pairs survive the log stage.
    RepoRecipe(repo="tox-dev/tox", workflows=["🧪 check"]),  # 307 failed runs
    RepoRecipe(repo="pypa/virtualenv", workflows=["🧪 check"]),  # 258 failed runs
    # tests call git; tests/integration/test_projects_using_isort.py clones projects from GitHub (network)
    RepoRecipe(repo="PyCQA/isort", workflows=["CI"], apt_packages=["git"], test_cmd=[
        *PYTEST, "tests", "--ignore", "tests/integration/test_projects_using_isort.py"]),  # 228 failed runs
    RepoRecipe(repo="pygments/pygments", workflows=["Pygments"]),  # 189 failed runs
    RepoRecipe(repo="python-babel/babel", workflows=["CI"]),  # 186 failed runs
    RepoRecipe(repo="simonw/llm", workflows=["Test"]),  # 181 failed runs
    RepoRecipe(repo="celery/kombu", workflows=["Kombu"], test_cmd=[*PYTEST, "t"]),  # 179 failed runs
    RepoRecipe(repo="tqdm/tqdm", workflows=["Check", "Test"]),  # 322 failed runs
    # maintenance branches (0.65.x) are setup.py-only: the installer reads extras from pyproject.toml only
    RepoRecipe(repo="simonw/datasette", workflows=["Test", "Test SQLite versions"],
               install=["python /opt/cifix_install.py --extras test"]),  # 362 failed runs
    RepoRecipe(repo="agronholm/anyio", workflows=["test suite"]),  # 121 failed runs
    RepoRecipe(repo="simonw/sqlite-utils", workflows=["Test", "Test SQLite versions", "Calculate test coverage"]),  # 296 failed runs
    RepoRecipe(repo="Kludex/uvicorn", workflows=["Test Suite"]),  # 95 failed runs
    RepoRecipe(repo="pdm-project/pdm", workflows=["Tests"]),  # 83 failed runs
    RepoRecipe(repo="jpadilla/pyjwt", workflows=["CI"]),  # 84 failed runs
    # tests/test_tox_to_nox.py skips without the tox-to-nox extra (jinja2, tox)
    RepoRecipe(repo="wntrblm/nox", workflows=["CI"], install=["python /opt/cifix_install.py --extras tox-to-nox"]),  # 80 failed runs
    RepoRecipe(repo="fastapi/fastapi", workflows=["Test"], install=["python /opt/cifix_install.py --groups tests --extras all"]),  # 144 failed runs
    RepoRecipe(repo="falconry/falcon", workflows=["tests", "test-other"]),  # 80 failed runs
    RepoRecipe(repo="python-poetry/poetry", workflows=["Tests"]),  # 70 failed runs
    RepoRecipe(repo="python-trio/trio", workflows=["CI"]),  # 90 failed runs
    RepoRecipe(repo="Kludex/starlette", workflows=["Test Suite"]),  # 67 failed runs
    RepoRecipe(repo="pypa/build", workflows=["test"]),  # 64 failed runs
    RepoRecipe(repo="executablebooks/markdown-it-py", workflows=["continuous-integration"]),  # 63 failed runs
    RepoRecipe(repo="python-jsonschema/jsonschema", workflows=["CI"], test_cmd=[*PYTEST, "jsonschema/tests"]),  # 59 failed runs
    RepoRecipe(repo="pydantic/pydantic-settings", workflows=["CI"]),  # 59 failed runs
    RepoRecipe(repo="python-attrs/cattrs", workflows=["CI"]),  # 55 failed runs
    # a test dependency (hypercorn) installs from a git URL
    RepoRecipe(repo="urllib3/urllib3", workflows=["CI"], test_cmd=[*PYTEST, "test"], apt_packages=["git"]),  # 260 failed runs
    RepoRecipe(repo="pylint-dev/pylint", workflows=["Tests"], test_cmd=[*PYTEST, "tests", "--ignore", "tests/testutils/_primer"]),  # 657 failed runs
    RepoRecipe(repo="pytest-dev/pytest", workflows=["test"], test_cmd=[*PYTEST, "testing"],
               install=["SETUPTOOLS_SCM_PRETEND_VERSION=9.0.0 python /opt/cifix_install.py --pip twisted"]),  # 192 failed runs
    RepoRecipe(repo="sphinx-doc/sphinx", workflows=["CI"]),  # 333 failed runs
    RepoRecipe(repo="Python-Markdown/markdown", workflows=["CI"]),  # 49 failed runs
    RepoRecipe(repo="marshmallow-code/webargs", workflows=["build"]),  # 49 failed runs
    RepoRecipe(repo="jupyter-server/jupyter_server", workflows=["Jupyter Server Tests"]),  # 82 failed runs
    RepoRecipe(repo="benoitc/gunicorn", workflows=["tox"]),  # 57 failed runs
    RepoRecipe(repo="joke2k/faker", workflows=["Python Tests"]),  # 40 failed runs
    RepoRecipe(repo="pytest-dev/pytest-xdist", workflows=["test"], test_cmd=[*PYTEST, "testing"]),  # 39 failed runs
    RepoRecipe(repo="pytest-dev/pytest-mock", workflows=["test"]),  # 33 failed runs
    RepoRecipe(repo="pytest-dev/pytest-asyncio", workflows=["CI"]),  # 33 failed runs
    RepoRecipe(repo="pypa/pip-tools", workflows=["CI"]),  # 39 failed runs
    # Slow suites (over 600 s in the sandbox, alone): their own limits (scrapy and pipx 40 minutes), after the user agreed
    # on 2026-12-20 to raising the 600 s limit for slow suites. Full runs slow down when several batches share Docker.
    # scrapy: test deps live in tox.ini [test-requirements] (plus pytest-asyncio for the asyncio mark)
    RepoRecipe(repo="scrapy/scrapy", workflows=["CI"], test_timeout_s=2400,  # full suite ~1500 s alone
               install=["python /opt/cifix_install.py --pip attrs --pip pexpect --pip psutil --pip pyftpdlib --pip pygments --pip pytest --pip pytest-rerunfailures --pip pytest-timeout --pip pytest-xdist --pip sybil --pip pytest-twisted --pip pytest-asyncio"]),
    # pipx: CI fills a local package cache before the tests (tests.yml), done here at build time when there is
    # network; its fixtures need git on PATH
    RepoRecipe(repo="pypa/pipx", workflows=["🧪 tests"], apt_packages=["git"], test_timeout_s=2400, install=[  # full suite ~1750 s
        "python /opt/cifix_install.py",
        "python scripts/update_package_cache.py testdata/tests_packages .pipx_tests/package_cache/"]),
    # Second wave, added 2026-12-20 at the user's request ("Both": more repos, and a longer limit for slow suites).
    # Picked from a second screen of ~75 repos by failed runs of their test workflow in the last 90 days.
    # uv run installs the dev group by default (httpx2 comes from it); CI copies the frontend page in first
    # ~17k tests: over 30 minutes on one process, so use pytest-xdist (in its test group, as CI does) on the 2 CPUs
    RepoRecipe(repo="marimo-team/marimo", workflows=["Test BE"],
               test_cmd=[*PYTEST, "tests", "-k", "not test_cli", "-n", "2"], test_timeout_s=2400,
               # its job matrix (.github/actions/test-python): "core,optional deps" and "Test coverage" run
               # `uv run --group test-optional` (flax, polars, ibis, altair, ...); "minimal deps" runs `--group test`
               # with UV_RESOLUTION=lowest-direct. Jobs that name no Python use .python-version (3.13). On 3.10, the
               # newest sqlglotc (sqlglot[c]) often has no wheel yet.
               # test_be.yaml sets UV_EXCLUDE_NEWER="7 days": CI installs packages at least a week older than the
               # run (added 2026-12-21; the three marimo tasks frozen before keep their env).
               # pyproject's [tool.uv] required-environments makes `uv run` skip releases with no wheel for
               # Linux 3.10-3.14; sqlglotc's source build is broken (metadata version 0.0.0), so CI backtracks
               # past wheel-less releases. `uv pip install` ignores that setting: --only-binary does the same.
               python="3.13", apt_packages=["gcc", "libc6-dev"],
               install_by_job={job: [f"{pre}{_WEEK_EARLIER}python /opt/cifix_install.py --groups dev,{group}"
                                     " --pip --only-binary=sqlglotc",
                                     "mkdir -p marimo/_static/assets && cp frontend/index.html marimo/_static/index.html"
                                     " && (cp frontend/public/favicon.ico marimo/_static/favicon.ico || true)"]
                               for job, pre, group in (("optional", "", "test-optional"),
                                                       ("Test coverage", "", "test-optional"),
                                                       ("minimal", "UV_RESOLUTION=lowest-direct ", "test"))},
               install=[f"{_WEEK_EARLIER}python /opt/cifix_install.py --groups dev,test --pip --only-binary=sqlglotc",
                        "mkdir -p marimo/_static/assets && cp frontend/index.html marimo/_static/index.html"
                        " && (cp frontend/public/favicon.ico marimo/_static/favicon.ico || true)"]),  # 1463 failed runs
    # its version comes from git tags (uv-dynamic-versioning), and the sandbox tree has no .git
    # on new Pythons (3.15) some deps (brotli) have no wheel yet and compile from source
    RepoRecipe(repo="reflex-dev/reflex", workflows=["unit-tests"], test_cmd=[*PYTEST, "tests/units"], test_timeout_s=1200,
               apt_packages=["gcc", "libc6-dev"],
               install=["UV_DYNAMIC_VERSIONING_BYPASS=0.12.2 python /opt/cifix_install.py"]),  # 1039 failed runs
    # CI runs `uv sync --all-extras --group dev`; a test dependency (pynput) builds evdev from source, which needs a
    # compiler and the kernel input headers
    RepoRecipe(repo="openai/openai-agents-python", workflows=["Tests"], apt_packages=["gcc", "libc6-dev", "linux-libc-dev"],
               install=["python /opt/cifix_install.py --groups dev --extras a2a,voice,viz,litellm,any-llm,realtime,sqlalchemy,encrypt,redis,dapr,mongodb,docker,blaxel,daytona,cloudflare,e2b,modal,vercel,s3,temporal"]),  # 1729 failed runs
    # version from git (no .git in the sandbox): 0.0.0 conflicts with panel-material-ui's panel>=1.10, and the build
    # requires it to equal panel.js's version, so take that from panel/package.json (hatch_build.clean_js_version)
    # building panel compiles its bokeh models with node.js; CI's pixi env has pandas etc., fastapi/httpx and django,
    # which on PyPI are the `recommended`, `fastapi` and `django` extras
    # its unit suite runs under xdist in CI (pixi test-unit: -n logical --dist loadgroup); over 600 s here
    RepoRecipe(repo="holoviz/panel", workflows=["tests"], apt_packages=["nodejs", "npm"], test_timeout_s=1800,
               test_cmd=[*PYTEST, "panel/tests", "--ignore", "panel/tests/ui", "-n", "2", "--dist", "loadgroup"],
               install=["SETUPTOOLS_SCM_PRETEND_VERSION=$(python -c \"import json, re; v = json.load(open('panel/package.json'))['version']"
                        ".replace('-', ''); print(re.sub(r'(a|b|rc)[.]', r'\\1', v))\") python /opt/cifix_install.py"
                        " --extras recommended,tests,fastapi,django"]),  # 845 failed runs
    # its pytest addopts include --failed-first, which needs the cache plugin (harmless here: each run starts clean)
    # and conftest runs tools/install-reqs.sh (Ansible Galaxy downloads): run it at build time, when there is network
    RepoRecipe(repo="ansible/ansible-lint", workflows=["tox"], test_cmd=["python", "-m", "pytest", "-q", "test"], apt_packages=["git"],
               install=["python /opt/cifix_install.py", "./tools/install-reqs.sh"]),  # 320 failed runs
    RepoRecipe(repo="tox-dev/filelock", workflows=["🧪 check"]),  # 212 failed runs
    RepoRecipe(repo="beeware/briefcase", workflows=["CI"]),  # 122 failed runs
    RepoRecipe(repo="copier-org/copier", workflows=["CI"]),  # 148 failed runs
    # optional test deps (parameterized, ...) are a setup.py extra; a large suite
    RepoRecipe(repo="Pyomo/pyomo", workflows=["GitHub CI"], test_cmd=[*PYTEST, "pyomo"], test_timeout_s=1800,
               install=["python /opt/cifix_install.py --extras tests"]),  # 169 failed runs
    RepoRecipe(repo="modelcontextprotocol/python-sdk", workflows=["CI"]),  # 143 failed runs
    # CI syncs all groups and the driver extras (make deps); the tests import contrib (pydantic, ...) and the drivers
    RepoRecipe(repo="tortoise/tortoise-orm", workflows=["ci"], install=["python /opt/cifix_install.py --groups test,contrib --extras asyncpg,psycopg,aiomysql,accel"]),  # 144 failed runs
    RepoRecipe(repo="treeverse/dvc", workflows=["Tests"]),  # 140 failed runs
    RepoRecipe(repo="jupyter/nbconvert", workflows=["Tests"]),  # 107 failed runs
    RepoRecipe(repo="pytest-dev/pytest-html", workflows=["Tests", "Scheduled Tests"], test_cmd=[*PYTEST, "testing"]),  # 97 failed runs
    RepoRecipe(repo="pydata/pydata-sphinx-theme", workflows=["continuous-integration"]),  # 40 failed runs
    RepoRecipe(repo="kedro-org/kedro", workflows=["Run all checks on Kedro"]),  # 76 failed runs
    RepoRecipe(repo="pypa/pipenv", workflows=["CI"]),  # 81 failed runs
    RepoRecipe(repo="urwid/urwid", workflows=["Python package"]),  # 79 failed runs
    RepoRecipe(repo="tox-dev/platformdirs", workflows=["🧪 check"]),  # 72 failed runs
    RepoRecipe(repo="pypa/cibuildwheel", workflows=["Test"], test_cmd=[*PYTEST, "unit_test"]),  # 71 failed runs
    RepoRecipe(repo="ipython/ipykernel", workflows=["ipykernel tests"]),  # 65 failed runs
    RepoRecipe(repo="executablebooks/MyST-Parser", workflows=["continuous-integration"]),  # 64 failed runs
    RepoRecipe(repo="jupyter/jupyter_client", workflows=["CI"]),  # 32 failed runs
    RepoRecipe(repo="django-commons/django-debug-toolbar", workflows=["Test"]),  # 57 failed runs
    RepoRecipe(repo="scikit-build/scikit-build-core", workflows=["CI"]),  # 58 failed runs
    RepoRecipe(repo="tox-dev/sphinx-autodoc-typehints", workflows=["🧪 check"]),  # 53 failed runs
    RepoRecipe(repo="getsentry/responses", workflows=["CI"], test_cmd=[*PYTEST, "responses"]),  # 47 failed runs
    RepoRecipe(repo="python-jsonschema/referencing", workflows=["CI"], test_cmd=[*PYTEST, "referencing"]),  # 46 failed runs
    RepoRecipe(repo="python-jsonschema/jsonschema-specifications", workflows=["CI"]),  # 41 failed runs
    RepoRecipe(repo="pytest-dev/pytest-bdd", workflows=["Main testing workflow"]),  # 40 failed runs
    RepoRecipe(repo="commitizen-tools/commitizen", workflows=["Python package"]),  # 39 failed runs
    RepoRecipe(repo="pytest-dev/pytest-cov", workflows=["Tests"]),  # 35 failed runs
    RepoRecipe(repo="python-jsonschema/check-jsonschema", workflows=["build"]),  # 32 failed runs
    RepoRecipe(repo="django/asgiref", workflows=["Tests"]),  # 29 failed runs
    RepoRecipe(repo="google/yapf", workflows=["Test with pytest"], test_cmd=[*PYTEST, "yapftests"]),  # 29 failed runs
    RepoRecipe(repo="python-websockets/websockets", workflows=["Run tests"]),  # 28 failed runs
    RepoRecipe(repo="prompt-toolkit/python-prompt-toolkit", workflows=["test"]),  # 28 failed runs
    RepoRecipe(repo="pytest-dev/pytest-rerunfailures", workflows=["Test"]),  # 21 failed runs
    RepoRecipe(repo="pypa/wheel", workflows=["Run the test suite"]),  # 21 failed runs
    RepoRecipe(repo="pypa/distlib", workflows=["Tests"]),  # 19 failed runs
    RepoRecipe(repo="python-semantic-release/python-semantic-release", workflows=["CI"]),  # 17 failed runs
    RepoRecipe(repo="davidhalter/jedi", workflows=["ci"], test_cmd=[*PYTEST, "test"]),  # 16 failed runs
    RepoRecipe(repo="pypa/flit", workflows=["Test"]),  # 15 failed runs
    RepoRecipe(repo="aws/chalice", workflows=["Run PR Checks"]),  # 12 failed runs
    RepoRecipe(repo="Kludex/python-multipart", workflows=["CI"]),  # 9 failed runs
]
# Added only if fewer than 40 tasks reproduce (the design: add repos rather than loosen the rules).
RESERVE: list[RepoRecipe] = [
    RepoRecipe(repo="pallets/jinja", workflows=["Tests"]),  # recipe passes; no test runs since 2026-09-17
]
# Tried and dropped, by `cifix bench smoke` on 2026-12-18:
#   fastapi/typer: full suite took 463 s in the sandbox (every attempt reruns it) and 11 tests failed at
#   the default branch head (they check file permissions and fail as root, or depend on terminal width).
#   pydantic/pydantic: pydantic-core now lives in the repo and is built from Rust source on install; the
#   sandbox image has no Rust toolchain, and building it per commit would take minutes per image.
#   pypa/hatch (2026-12-19): a PyPI hatch shadows the editable install (conftest imports hatch.venv);
#   its one usable pair changed only docs.
#   sqlfluff/sqlfluff: full suite still running after 7 minutes on one CPU (CI splits it across jobs).


def recipe_for(repo: str) -> RepoRecipe:
    for r in RECIPES + RESERVE:
        if r.repo.lower() == repo.lower():
            return r
    raise KeyError(f"no recipe for {repo}; add one to cifix/bench/repos.py")
