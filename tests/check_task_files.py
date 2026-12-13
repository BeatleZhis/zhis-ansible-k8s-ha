#!/usr/bin/env python3
"""Проверяет, что файлы, на которые ссылаются задачи роли, существуют
с точным совпадением регистра.

На macOS регистр в именах не различается, а на нодах и в CI — Linux,
поэтому опечатка в регистре видна только там. Использование:
    check_task_files.py [каталог роли]
"""
import os
import sys

import yaml

ROLE = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else ".")
TASKS = os.path.join(ROLE, "tasks")
TEMPLATES = os.path.join(ROLE, "templates")
SUPPORTED_FAMILIES = ("Debian",)
FAMILY_TOKENS = ("{{ ansible_facts['os_family'] }}", '{{ ansible_facts["os_family"] }}', "{{ ansible_os_family }}")
problems = []


def note(source, kind, path):
    directory = os.path.dirname(path)
    listing = sorted(os.listdir(directory)) if os.path.isdir(directory) else "каталога нет"
    problems.append(f"{source}: {kind} ссылается на {path}, в каталоге {listing}")


def resolve(ref):
    """Возвращает список путей без шаблонов или None, если шаблон не разобран."""
    ref = str(ref).replace("{{ role_path }}", ROLE)
    if "{{" not in ref:
        return [ref]
    paths = []
    for family in SUPPORTED_FAMILIES:
        candidate = ref
        for token in FAMILY_TOKENS:
            candidate = candidate.replace(token, family)
        if "{{" not in candidate:
            paths.append(candidate)
    return paths or None


def walk(items, source):
    for item in items or []:
        if not isinstance(item, dict):
            continue
        for kind in ("import_tasks", "include_tasks", "ansible.builtin.import_tasks", "ansible.builtin.include_tasks"):
            if kind in item:
                for ref in resolve(item[kind]) or []:
                    path = ref if ref.startswith(ROLE) else os.path.join(TASKS, ref)
                    directory, name = os.path.split(path)
                    if not os.path.isdir(directory) or name not in os.listdir(directory):
                        note(source, kind, path)
        for module in ("ansible.builtin.template", "template"):
            if isinstance(item.get(module), dict) and "src" in item[module]:
                for ref in resolve(item[module]["src"]) or []:
                    path = ref if ref.startswith(ROLE) else os.path.join(TEMPLATES, ref)
                    directory, name = os.path.split(path)
                    if not os.path.isdir(directory) or name not in os.listdir(directory):
                        note(source, module, path)
        for section in ("block", "rescue", "always"):
            walk(item.get(section), source)


if not os.path.isdir(TASKS):
    print(f"В {ROLE} нет каталога tasks/, это не роль")
    sys.exit(2)

for name in sorted(os.listdir(TASKS)):
    if name.endswith((".yml", ".yaml")):
        source = os.path.relpath(os.path.join(TASKS, name), ROLE)
        try:
            documents = list(yaml.safe_load_all(open(os.path.join(TASKS, name), encoding="utf-8")))
        except yaml.YAMLError as error:
            problems.append(f"{source}: не разбирается как YAML: {error}")
            continue
        for document in documents:
            walk(document, source)

if problems:
    print("\n".join(problems))
    print(f"{len(problems)} проблем(ы) с регистром или отсутствием файлов")
    sys.exit(1)
print(f"файлы задач и шаблонов роли {os.path.basename(ROLE)} существуют с точным регистром")
