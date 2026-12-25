import json, os, tempfile
from pathlib import Path
from ansiblelint.file_utils import Lintable
from ansiblelint.rules.jinja import JinjaRule
out = {}
DUP = "a_users: \"{{ users | list | list }}\"\n"
FILES = {"group_vars/all.yml": DUP, "host_vars/h.yml": DUP, "vars/main.yml": DUP, "playbooks/x.yml": DUP, "foo.yml": DUP, "roles/r/defaults/main.yml": DUP, "vars.json": '{\n  "a": 1,\n  "a_users": "{{ users | list | list }}"\n}\n',
         "group_vars/all.json": '{\n  "g": {\n    "a_users": "{{ users | list | list }}"\n  }\n}\n', "molecule/default/molecule.yml": DUP, ".github/workflows/ci.yml": "on: push\nx: \"{{ a | list | list }}\"\n", "galaxy.yml": DUP, "docker-compose.yml": "a: \"{{ b | list | list }}\"\n",
         "spacing.yml": "a: \"{{b}}\"\n", "group_vars/spacing.yml": "a: \"{{b}}\"\n", "meta/main.yml": DUP}
for name, text in FILES.items():
    for kind in (None, "vars", "yaml", "playbook", "tasks", "jinja2"):
        d = Path(tempfile.mkdtemp()); os.chdir(d)
        p = d / name; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(text)
        try:
            l = Lintable(p, kind=kind) if kind else Lintable(str(p.relative_to(d)))
            out[f"{name} {kind}"] = [str(l.kind), [(m.tag, m.lineno) for m in JinjaRule().matchyaml(l)]]
        except Exception as e:
            out[f"{name} {kind}"] = f"{type(e).__name__}: {str(e)[:100]}"
print("@@PROBE@@" + json.dumps(out))
