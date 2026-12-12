#!/bin/sh
# Глубокая проверка: прогоняет фазы kubeadm init по отрендеренному конфигу
# и убеждается, что обе подсети дошли до манифестов control plane,
# а kubelet получил systemd в качестве драйвера cgroup.
#
# kube-proxy проверяется исходниками, а не здесь: его манифест kubeadm
# создаёт только через живой API. clusterCIDR kube-proxy равен podSubnet
# (cmd/kubeadm/app/componentconfigs/kubeproxy.go).
#
# Скрипт пишет в /etc/kubernetes и /var/lib/kubelet, поэтому запускать
# только в одноразовом окружении: в контейнере CI или через make kubeadm-check.
set -eu

scenario="${1:-dual-stack}"
cfg="$(pwd)/tests/out/${scenario}/kubeadm-config.yaml"
expect_v6="$(grep -c 'fd00:' "${cfg}" || true)"

if [ "$(id -u)" -ne 0 ]; then
  echo "kubeadm_phases: нужен root" >&2
  exit 1
fi

kubeadm config validate --config "${cfg}"
kubeadm init phase certs all --config "${cfg}" > /dev/null 2>&1
kubeadm init phase kubeconfig all --config "${cfg}" > /dev/null 2>&1
kubeadm init phase control-plane all --config "${cfg}" > /dev/null 2>&1
kubeadm init phase kubelet-start --config "${cfg}" > /dev/null 2>&1

apiserver=/etc/kubernetes/manifests/kube-apiserver.yaml
controller=/etc/kubernetes/manifests/kube-controller-manager.yaml

grep -q -- '--cluster-cidr=10.244.0.0/16' "${controller}"
grep -q -- '--service-cluster-ip-range=10.96.0.0/16' "${apiserver}" "${controller}"
if [ "${expect_v6}" -gt 0 ]; then
  grep -q -- '--cluster-cidr=10.244.0.0/16,fd00:10:244::/56' "${controller}"
  grep -q -- '--service-cluster-ip-range=10.96.0.0/16,fd00:10:96::/108' "${apiserver}"
  grep -q -- '--service-cluster-ip-range=10.96.0.0/16,fd00:10:96::/108' "${controller}"
else
  ! grep -q 'fd00:' "${apiserver}" "${controller}"
fi
grep -q '^cgroupDriver: systemd' /var/lib/kubelet/config.yaml

echo "kubeadm_phases: сценарий ${scenario} — манифесты control plane собраны верно"
