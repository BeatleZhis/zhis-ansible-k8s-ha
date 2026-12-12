#!/usr/bin/env bash
# Полная проверка роли без железа: рендер шаблонов для двух сценариев,
# проверка содержимого и, если доступен kubeadm, валидация его конфига.
# Для глубокой проверки фаз kubeadm нужен одноразовый контейнер: make kubeadm-check.
set -euo pipefail
cd "$(dirname "$0")/.."

rm -rf tests/out
for scenario in ipv4 dual-stack; do
  ansible-playbook -i tests/inventory.ini tests/render.yml \
    -e "@tests/scenarios/${scenario}.yaml" -e "kubernetes_render_scenario=${scenario}" > /dev/null
done
python3 tests/check_rendered.py

if command -v kubeadm > /dev/null 2>&1; then
  for scenario in ipv4 dual-stack; do
    kubeadm config validate --config "tests/out/${scenario}/kubeadm-config.yaml"
  done
else
  echo "kubeadm не найден: проверка конфига kubeadm пропущена" >&2
fi
