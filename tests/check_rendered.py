#!/usr/bin/env python3
"""Проверяет отрендеренные tests/out/<сценарий>/ на ожидаемое содержимое."""
import json
import pathlib
import os
import sys

import yaml

ROOT = pathlib.Path(__file__).resolve().parent / "out"
POD_V4, SVC_V4 = "10.244.0.0/16", "10.96.0.0/16"
POD_V6, SVC_V6 = "fd00:10:244::/56", "fd00:10:96::/108"
failures = []


def documents(path):
    return [doc for doc in yaml.safe_load_all(path.read_text()) if doc is not None]


def by_kind(docs, kind):
    return next(doc for doc in docs if doc.get("kind") == kind)


def check(label, actual, expected):
    if actual != expected:
        failures.append(f"{label}: ожидалось {expected!r}, получено {actual!r}")


def net_conf(path):
    cm = by_kind(documents(path), "ConfigMap")
    return json.loads(cm["data"]["net-conf.json"])


for scenario in ("ipv4", "dual-stack"):
    out = ROOT / scenario
    dual = scenario == "dual-stack"

    kubeadm = documents(out / "kubeadm-config.yaml")
    kinds = [doc["kind"] for doc in kubeadm]
    check(f"{scenario}: документы конфига kubeadm", kinds,
          ["InitConfiguration", "ClusterConfiguration", "KubeletConfiguration"])
    check(f"{scenario}: apiVersion ClusterConfiguration", kubeadm[1]["apiVersion"],
          "kubeadm.k8s.io/v1beta4")
    cluster = kubeadm[1]
    check(f"{scenario}: имя ноды", kubeadm[0]["nodeRegistration"]["name"], "localhost")
    check(f"{scenario}: advertiseAddress", kubeadm[0]["localAPIEndpoint"]["advertiseAddress"], "192.168.1.101")
    check(f"{scenario}: постоянный конфиг без ключа сертификатов", "certificateKey" in kubeadm[0], False)
    kubeadm_init = documents(out / "kubeadm-init.yaml")
    check(f"{scenario}: init-конфиг с ключом сертификатов", len(kubeadm_init[0]["certificateKey"]), 64)
    check(f"{scenario}: clusterName", cluster["clusterName"], "homelab" if dual else "kubernetes")
    check(f"{scenario}: controlPlaneEndpoint", cluster["controlPlaneEndpoint"], "192.168.1.100:6443")
    check(f"{scenario}: podSubnet", cluster["networking"]["podSubnet"],
          f"{POD_V4},{POD_V6}" if dual else POD_V4)
    check(f"{scenario}: serviceSubnet", cluster["networking"]["serviceSubnet"],
          f"{SVC_V4},{SVC_V6}" if dual else SVC_V4)
    check(f"{scenario}: kubernetesVersion", cluster.get("kubernetesVersion"),
          "v" + os.environ.get("KUBERNETES_VERSION_KUBEADM", "1.33.7") if dual else None)
    check(f"{scenario}: cgroupDriver kubelet", kubeadm[2]["cgroupDriver"], "systemd")

    flannel = documents(out / "flannel.yaml")
    conf = net_conf(out / "flannel.yaml")
    check(f"{scenario}: flannel Network", conf["Network"], POD_V4)
    check(f"{scenario}: flannel EnableIPv6", conf.get("EnableIPv6"), True if dual else None)
    check(f"{scenario}: flannel IPv6Network", conf.get("IPv6Network"), POD_V6 if dual else None)
    ds = by_kind(flannel, "DaemonSet")
    spec = ds["spec"]["template"]["spec"]
    images = sorted({c["image"] for c in spec["initContainers"] + spec["containers"]})
    check(f"{scenario}: образы flannel", images,
          ["docker.io/flannel/flannel-cni-plugin:v1.6.0-flannel1", "docker.io/flannel/flannel:v0.26.2"])

    calico = documents(out / "calico-installation.yaml")
    pools = by_kind(calico, "Installation")["spec"]["calicoNetwork"]["ipPools"]
    check(f"{scenario}: пулы calico", [(p["name"], p["cidr"]) for p in pools],
          [("default-ipv4-ippool", POD_V4), ("default-ipv6-ippool", POD_V6)] if dual
          else [("default-ipv4-ippool", POD_V4)])

    containerd = (out / "containerd-config.toml").read_text()
    check(f"{scenario}: pause в containerd",
          [line for line in containerd.splitlines() if line.startswith("    sandbox_image")],
          ['    sandbox_image = "registry.k8s.io/pause:3.10"'])

    keepalived = (out / "keepalived.conf").read_text()
    check(f"{scenario}: keepalived VIP",
          [line.strip() for line in keepalived.splitlines() if "192.168.1.100" in line],
          ["192.168.1.100/24"])
    check(f"{scenario}: интерфейс keepalived",
          [line.strip() for line in keepalived.splitlines() if line.strip().startswith("interface ")],
          ["interface eth0"])

    metrics = documents(out / "metrics-server.yaml")
    check(f"{scenario}: образ metrics-server", by_kind(metrics, "Deployment")["spec"]["template"]["spec"]
          ["containers"][0]["image"], "registry.k8s.io/metrics-server/metrics-server:v0.7.2")

if failures:
    print("\n".join(failures))
    sys.exit(1)
print("render: оба сценария содержат ожидаемые значения")
