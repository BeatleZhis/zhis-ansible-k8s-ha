"""Проверяет .gitlab-ci.yml: элементы script, before_script и after_script —
строки или вложенные списки строк не глубже 10 уровней, как требует GitLab."""
import sys

import yaml


def is_script(value, depth=0):
    return depth <= 10 and (
        isinstance(value, str) or (isinstance(value, list) and all(is_script(v, depth + 1) for v in value))
    )


problems = 0


def check(name, job):
    global problems
    for key in ("script", "before_script", "after_script"):
        if key in job and not is_script(job[key]):
            problems += 1
            print(f"  NOT A STRING: {name}.{key} = {job[key]!r}"[:160])


document = yaml.safe_load(open(sys.argv[1], encoding="utf-8"))
for name, job in document.items():
    if name == "default":
        check("default", job)
    elif name not in ("stages", "variables", "workflow", "include") and isinstance(job, dict):
        check(name, job)
print("  ok" if not problems else f"  {problems} problem(s)")
sys.exit(1 if problems else 0)
