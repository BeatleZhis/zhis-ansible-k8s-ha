# zhis_k8s_ha

Устанавливает HA-кластер Kubernetes на kubeadm, обновляет его версию и держит VIP контрольной плоскости на keepalived.

Обзор, инвентарь и порядок работы — в [README репозитория](../../README.md).

## Точки входа

| Файл задач    | Чем вызывается                        | Что делает                                                       |
| ------------- | ------------------------------------- | ---------------------------------------------------------------- |
| `main.yml`    | `site.yml`                            | ОС, репозиторий, пакеты, containerd, keepalived, кластер, CNI   |
| `upgrade.yml` | `upgrade.yml`, три плейбука      | `kubeadm upgrade`, drain, kubelet и kubectl, uncordon на одной ноде |
| `render.yml`  | `tests/render.yml`                    | Рендерит шаблоны в `kubernetes_render_dir`, ничего не меняя      |

Теги установки: `os`, `repo`, `packages`, `hosts`, `containerd`, `keepalived`, `control_plane`, `kubectl`, `cni`, `workers`, `wait`. Проверка переменных выполняется всегда.

## Переменные

### Версии и пакеты

| Переменная                        | По умолчанию                                        | Описание                                                                    |
| --------------------------------- | --------------------------------------------------- | --------------------------------------------------------------------------- |
| `kubernetes_version`              | `"1.33"`                                            | Минорная версия. Из неё собирается адрес apt-репозитория.                   |
| `kubernetes_package_version`      | `""`                                                | Патч kubelet, kubeadm и kubectl, например `"1.33.7"`. Пусто — последний.    |
| `kubernetes_version_kubeadm`      | `""`                                                | `kubernetesVersion` в ClusterConfiguration. Пусто — версия kubeadm.         |
| `kubernetes_cluster_name`         | `"kubernetes"`                                      | Имя кластера. Для `homelab` контекст kubeconfig — `kubernetes-admin@homelab`. |
| `kubernetes_apt_repository`       | `pkgs.k8s.io/core:/stable:/v…/deb`                  | Зеркало apt-репозитория.                                                    |
| `kubernetes_pause_image`          | `registry.k8s.io/pause:3.10`                        | Образ pause в containerd.                                                   |
| `kubernetes_apt_hold`             | `true`                                              | Запретить apt обновлять kubelet, kubeadm и kubectl без роли.               |

### Control plane endpoint

| Переменная                                 | По умолчанию | Описание                                                     |
| ------------------------------------------ | ------------ | ------------------------------------------------------------ |
| `vip_ip_masters`                           | `""`         | VIP keepalived с маской, `"192.168.1.100/24"`. Пусто — адрес первого мастера. |
| `kubernetes_control_plane_port`            | `6443`       | Порт endpoint.                                               |
| `kubernetes_keepalived_virtual_router_id`  | `60`         | VRRP ID. Разный у кластеров в одном L2-сегменте.             |
| `kubernetes_keepalived_interface`          | интерфейс IPv4-маршрута по умолчанию | Интерфейс, на котором держится VIP. |

### Сеть

| Переменная                            | По умолчанию              | Описание                                                         |
| ------------------------------------- | ------------------------- | ---------------------------------------------------------------- |
| `kubernetes_cni`                      | `"flannel"`               | `flannel` или `calico`. Прежнее `flanel` принимается.           |
| `kubernetes_pod_subnet`               | `10.244.0.0/16`           | Подсеть подов IPv4.                                              |
| `kubernetes_service_subnet`           | `10.96.0.0/16`            | Подсеть сервисов IPv4.                                           |
| `kubernetes_ipv6_enabled`             | `false`                   | Включить dual-stack.                                            |
| `kubernetes_pod_subnet_ipv6`          | `fd00:10:244::/56`        | Подсеть подов IPv6, нода получает `/64`.                        |
| `kubernetes_service_subnet_ipv6`      | `fd00:10:96::/108`        | Подсеть сервисов IPv6, префикс не длиннее `/108`.               |
| `kubernetes_calico_ipv6_allow_untested` | `false`                 | Разрешить Calico с IPv6, хотя это не проверялось вживую.        |
| `kubernetes_flannel_version`          | `v0.26.2`                 | Версия образа и манифеста Flannel.                              |
| `kubernetes_flannel_cni_plugin_version` | `v1.6.0-flannel1`       | Версия CNI-плагина Flannel.                                     |
| `kubernetes_calico_manifest_url`      | URL оператора Tigera v3.30.3 | Манифест оператора Calico.                                  |
| `kubernetes_calico_encapsulation`     | `VXLANCrossSubnet`        | Инкапсуляция пулов Calico.                                      |
| `kubernetes_calico_ip_pools`          | IPv4-пул и IPv6-пул при IPv6 | Список пулов Calico. Можно задать свой.                      |
| `kubernetes_metrics_server_version`   | `v0.7.2`                  | Версия metrics-server.                                          |

### kubeadm

| Переменная                            | По умолчанию                         | Описание                                                              |
| ------------------------------------- | ------------------------------------ | --------------------------------------------------------------------- |
| `kubernetes_kubeadm_config_path`      | `/etc/kubernetes/kubeadm-config.yaml`| Куда сохраняется конфиг kubeadm на первом мастере.                    |
| `kubernetes_kubeadm_init_extra_opts`  | `""`                                 | Флаги `kubeadm init`, допустимые вместе с `--config`.                 |
| `kubernetes_apiserver_advertise_address` | `""`                              | Адрес локального endpoint. Пусто — интерфейс по умолчанию.            |
| `kubernetes_config_init_configuration` | `localAPIEndpoint.advertiseAddress` | InitConfiguration.                                                  |
| `kubernetes_config_cluster_configuration` | имя, endpoint, подсети            | ClusterConfiguration.                                                |
| `kubernetes_config_kubelet_configuration` | `cgroupDriver: systemd`           | KubeletConfiguration.                                                 |
| `kubernetes_config_kube_proxy_configuration` | `{}`                          | KubeProxyConfiguration. Пусто — kubeadm соберёт сам.                  |

### Прочее

| Переменная                       | По умолчанию               | Описание                                             |
| -------------------------------- | -------------------------- | ---------------------------------------------------- |
| `kubernetes_kubectl_user_dir`    | домашний каталог `ansible_user` | Куда копируется `admin.conf` и настраивается `.bashrc`. |
| `kubernetes_print_kubeconfig`    | `true`                     | Печатать `admin.conf` в конце установки.             |
| `kubernetes_kubectl_env`         | `KUBECONFIG=/etc/kubernetes/admin.conf` | Окружение для `kubectl` на мастерах.     |
| `kubernetes_upgrade_version`     | `""`                       | Патч-версия обновления. Обязательна для `upgrade.yaml`. |
| `kubernetes_upgrade_drain_options` | `""`                     | Дополнительные флаги `kubectl drain`.                |
