# zhis_k8s_ha

Роль Ansible: HA-кластер Kubernetes на kubeadm с VIP от keepalived, containerd, Flannel или Calico, dual-stack IPv6 и обновлением версии.

![Схема раскатки](image.png)

Без haproxy: endpoint контрольной плоскости — это VIP, который держится на мастерах.

Роль лежит в корне репозитория, как требует ansible-galaxy, поэтому подключается зависимостью.

## Подключение как зависимости

В своём проекте:

```yaml
# requirements.yml
collections:
  - name: ansible.posix
    version: ">=1.5.0"
  - name: community.general
    version: ">=7.0.0"

roles:
  - name: zhis_k8s_ha
    src: https://github.com/BeatleZhis/zhis-ansible-k8s-ha.git
    scm: git
    version: main
```

```shell
ansible-galaxy role install -r requirements.yml
ansible-galaxy collection install -r requirements.yml
```

Для Ansible нужен ansible-core не ниже 2.15. `requirements.yml` с коллекциями лежит в корне репозитория.

## Инвентарь

Нужны две группы: `kube_control_plane` и `kube_node`.

```ini
[kube_control_plane]
master1 ansible_host=192.168.1.101
master2 ansible_host=192.168.1.102
master3 ansible_host=192.168.1.103

[kube_node]
worker1 ansible_host=192.168.1.201
worker2 ansible_host=192.168.1.202
```

Первый мастер из списка инициализирует кластер и становится MASTER в keepalived. Имена хостов должны совпадать с `hostname` на машинах.

## Точки входа

| Файл задач    | Чем вызывается                              | Что делает                                                            |
| ------------- | ------------------------------------------- | --------------------------------------------------------------------- |
| `main.yml`    | плейбук с `hosts: all`                      | ОС, репозиторий, пакеты, containerd, keepalived, кластер, CNI        |
| `upgrade.yml` | три плейбука с `serial: 1`, см. ниже        | `kubeadm upgrade`, drain, kubelet и kubectl, uncordon на одной ноде   |
| `render.yml`  | `tests/render.yml`                          | Рендерит шаблоны в `kubernetes_render_dir`, ничего не меняя на хосте  |

`tasks_from` в блоке `roles:` Ansible игнорирует, поэтому роль подключается задачей `ansible.builtin.import_role` с `tasks_from`.

### Установка

```yaml
- name: Развернуть HA-кластер Kubernetes
  hosts: all
  become: true
  roles:
    - zhis_k8s_ha
```

Повторный запуск безопасен: инициализация и присоединение пропускаются для нод, которые уже в кластере.

Установка идемпотентна при тех же параметрах. Если кластер уже стоит, роль продолжает его той же версией: без явно заданного патча пакеты остаются на версии кластера. Установку с другой минорной версией, другими подсетями или другим именем роль отклонит до изменений на нодах — kubeadm задаёт их один раз при создании кластера, а для смены версии служит обновление.

### Обновление

```shell
ansible-playbook upgrade.yml -e kubernetes_version=1.34 -e kubernetes_upgrade_version=1.34.1
```

Обновление задаётся тремя плейбуками, потому что ansible-core не гарантирует порядок хостов внутри одного плейбука: первый мастер, затем остальные мастера по одному (`serial: 1`), затем воркеры по одному. В каждом плейбуке:

```yaml
tasks:
  - name: Обновить Kubernetes на ноде
    ansible.builtin.import_role:
      name: zhis_k8s_ha
      tasks_from: upgrade.yml
```

Готовые плейбуки — в `upgrade.yaml` этого репозитория.

Начиная с Kubernetes 1.34 `kubeadm upgrade apply` спрашивает подтверждение и ждёт ответа. Роль передаёт `--yes`, если установленная версия kubeadm его поддерживает.

`kubectl drain` по умолчанию получает `--force`: иначе он останавливается на подах без контроллера. Такие поды удаляются и не пересоздаются, их список роль печатает до drain.

Повторный запуск после сбоя безопасен: если кластер уже на целевой версии, `kubeadm upgrade apply` пропускается, а ноды с прежним kubelet обновляются дальше.

Если запуск оборвался после drain, нода остаётся выведенной из работы с отметкой на ней. Повторный запуск возвращает такую ноду в работу, если её kubelet уже нужной версии.

После перезапуска kubelet на мастере его поды control plane перезапускаются вместе с ним, и API через VIP на несколько секунд недоступен. Роль ждёт готовности API перед возвратом ноды в работу.

## Dual-stack IPv6

```yaml
kubernetes_ipv6_enabled: true
```

- kubeadm получает обе подсети: поды `10.244.0.0/16` и `fd00:10:244::/56`, сервисы `10.96.0.0/16` и `fd00:10:96::/108`. Ноде выдаётся `/24` IPv4 и `/64` IPv6.
- На нодах включаются `net.ipv6.conf.all.forwarding` и `bridge-nf-call-ip6tables`.
- Flannel получает `EnableIPv6` и masquerade: поды с локальными адресами `fd00::/8` уходят наружу с глобальным IPv6-адресом ноды.
- Сервисы по умолчанию остаются IPv4. IPv6 у сервиса появится, если поставить ему `ipFamilyPolicy: PreferDualStack`.

На каждой ноде должны быть глобальный IPv6-адрес и IPv6-маршрут по умолчанию, иначе роль остановится с ошибкой до изменений.

Если нода получает адрес от роутера через SLAAC, роль ставит `net.ipv6.conf.<интерфейс>.accept_ra=2`. Без этого включённая пересылка пакетов заставляет ядро сбрасывать приём объявлений роутера: адрес стареет, ядро выбирает источником локальный адрес Flannel из `fd00::/8`, и выход из подов по IPv6 периодически пропадает.

Dual-stack IPv6 с Calico не проверялся на реальном кластере. Роль откажется работать, пока не поставить `kubernetes_calico_ipv6_allow_untested: true`.

## Переменные

### Версии и пакеты

| Переменная                        | По умолчанию                                        | Описание                                                                    |
| --------------------------------- | --------------------------------------------------- | --------------------------------------------------------------------------- |
| `kubernetes_version`              | `"1.33"`                                            | Минорная версия. Из неё собирается адрес apt-репозитория.                   |
| `kubernetes_package_version`      | `""`                                                | Патч kubelet, kubeadm и kubectl, например `"1.33.7"`. Пусто — последний.    |
| `kubernetes_version_kubeadm`      | `""`                                                | `kubernetesVersion` в ClusterConfiguration. Пусто — версия установленного kubeadm. |
| `kubernetes_cluster_name`         | `"kubernetes"`                                      | Имя кластера. Для `homelab` контекст kubeconfig — `kubernetes-admin@homelab`. |
| `kubernetes_apt_repository`       | `pkgs.k8s.io/core:/stable:/v…/deb`                  | Зеркало apt-репозитория. Если pkgs.k8s.io недоступен: `https://mirror.yandex.ru/mirrors/pkgs.k8s.io/core/stable/v{{ kubernetes_version }}/deb` |
| `kubernetes_pause_image`          | `""`                                | Образ pause в containerd. Пусто — тот, с которым работает установленный kubeadm. |
| `kubernetes_apt_hold`             | `true`                                              | Запретить apt обновлять kubelet, kubeadm и kubectl без роли.                |

### Control plane endpoint

| Переменная                                 | По умолчанию                        | Описание                                                     |
| ------------------------------------------ | ----------------------------------- | ------------------------------------------------------------ |
| `vip_ip_masters`                           | `""`                                | VIP keepalived с маской: `"192.168.1.100/24"`. Пусто — адрес первого мастера. |
| `kubernetes_control_plane_port`            | `6443`                              | Порт endpoint.                                               |
| `kubernetes_keepalived_interface`          | интерфейс IPv4-маршрута по умолчанию | Интерфейс, на котором держится VIP.                        |
| `kubernetes_keepalived_virtual_router_id`  | `60`                                | VRRP ID. Разный у кластеров в одном L2-сегменте.             |

### Сеть

| Переменная                               | По умолчанию                  | Описание                                                   |
| ---------------------------------------- | ----------------------------- | ---------------------------------------------------------- |
| `kubernetes_cni`                         | `"flannel"`                   | `flannel` или `calico`. Прежнее `flanel` принимается.      |
| `kubernetes_pod_subnet`                  | `10.244.0.0/16`               | Подсеть подов IPv4.                                        |
| `kubernetes_service_subnet`              | `10.96.0.0/16`                | Подсеть сервисов IPv4.                                     |
| `kubernetes_ipv6_enabled`                | `false`                       | Включить dual-stack.                                       |
| `kubernetes_ipv6_router_solicit_interval` | `60`                          | Как часто запрашивать объявление роутера IPv6, секунды. 0 — никогда. |
| `kubernetes_pod_subnet_ipv6`             | `fd00:10:244::/56`            | Подсеть подов IPv6, нода получает `/64`.                   |
| `kubernetes_service_subnet_ipv6`         | `fd00:10:96::/108`            | Подсеть сервисов IPv6, префикс не длиннее `/108`.          |
| `kubernetes_calico_ipv6_allow_untested`  | `false`                       | Разрешить Calico с IPv6, хотя это не проверялось вживую.   |
| `kubernetes_flannel_version`             | `v0.26.2`                     | Версия образа Flannel.                                     |
| `kubernetes_flannel_cni_plugin_version`   | `v1.6.0-flannel1`             | Версия CNI-плагина Flannel.                                |
| `kubernetes_calico_manifest_url`         | URL оператора Tigera v3.30.3  | Манифест оператора Calico.                                 |
| `kubernetes_calico_encapsulation`        | `VXLANCrossSubnet`            | Инкапсуляция пулов Calico.                                 |
| `kubernetes_calico_ip_pools`             | IPv4-пул, с IPv6 — и IPv6-пул | Список пулов Calico. Можно задать свой.                    |
| `kubernetes_metrics_server_version`      | `v0.7.2`                      | Версия metrics-server.                                     |

### kubeadm

| Переменная                                | По умолчанию                          | Описание                                                              |
| ----------------------------------------- | ------------------------------------- | --------------------------------------------------------------------- |
| `kubernetes_kubeadm_config_path`          | `/etc/kubernetes/kubeadm-config.yaml` | Куда сохраняется конфиг kubeadm на первом мастере.                    |
| `kubernetes_kubeadm_init_extra_opts`      | `""`                                  | Флаги `kubeadm init`, допустимые вместе с `--config`.                 |
| `kubernetes_apiserver_advertise_address`  | `""`                                  | Адрес локального endpoint. Пусто — интерфейс по умолчанию.            |
| `kubernetes_config_init_configuration`    | `localAPIEndpoint.advertiseAddress`   | InitConfiguration.                                                    |
| `kubernetes_config_cluster_configuration` | имя, endpoint, подсети                | ClusterConfiguration.                                                 |
| `kubernetes_config_kubelet_configuration` | `cgroupDriver: systemd`               | KubeletConfiguration. Драйвер должен совпадать с containerd.         |
| `kubernetes_config_kube_proxy_configuration` | `{}`                               | KubeProxyConfiguration. Пусто — kubeadm соберёт сам.                  |

### Прочее

| Переменная                           | По умолчанию                        | Описание                                                   |
| ------------------------------------ | ----------------------------------- | ---------------------------------------------------------- |
| `kubernetes_kubectl_user_dir`       | домашний каталог `ansible_user`     | Куда копируется `admin.conf` и настраивается `.bashrc`.    |
| `kubernetes_print_kubeconfig`       | `true`                              | Печатать `admin.conf` в конце установки.                   |
| `kubernetes_kubectl_env`            | `KUBECONFIG=/etc/kubernetes/admin.conf` | Окружение для `kubectl` на мастерах.                  |
| `kubernetes_upgrade_version`        | `""`                                | Патч-версия обновления. Обязательна для плейбука обновления. |
| `kubernetes_upgrade_drain_options`  | `"--force"`                         | Флаги `kubectl drain`. `--force` разрешает удалять поды без контроллера. При PodDisruptionBudget добавьте `--disable-eviction`. |
| `kubernetes_upgrade_drain_annotation` | `k8s-ha.zhis/upgrade-drained`     | Отметка на ноде, пока обновление держит её выведенной из работы.          |

Теги установки: `os`, `repo`, `packages`, `hosts`, `containerd`, `keepalived`, `control_plane`, `kubectl`, `cni`, `workers`, `wait`. Проверка переменных выполняется всегда.

## Что изменилось по сравнению с прежней версией роли

- Роль переехала из `roles/zhis-ansible-k8s-ha` в корень репозитория и называется `zhis_k8s_ha`.
- `kubernetes_cni` принимает `flannel` или `calico`. Прежнее значение `flanel` тоже работает.
- kubeadm инициализирует кластер по конфигу `templates/kubeadm-config.yaml.j2`, а не по флагам командной строки. Подсети и endpoint задаются в `kubernetes_config_cluster_configuration`.
- `kubernetes_version_kubeadm` по умолчанию пуст: берётся версия установленного kubeadm.
- kubelet работает с `cgroupDriver: systemd`, как и containerd.
- `kubectl` на мастерах настраивается для пользователя из `ansible_user`, а не для root.
- keepalived ставится только на мастера, приоритеты не зависят от состава запуска.
- Пакеты Kubernetes удерживаются от автоматических обновлений.
- Секреты join-команд не выводятся в лог.

## Разработка

Проверки без железа:

```shell
make lint           # yamllint и ansible-lint
make syntax         # синтаксис плейбуков
make kubeadm-check  # рендер шаблонов и фазы kubeadm 1.37 в контейнере, нужен docker; KUBEADM_VERSION=v1.33.7 — для старой версии
```

`make kubeadm-check` скачивает kubeadm, проверяет контрольную сумму и в одноразовом контейнере собирает по отрендеренному конфигу манифесты control plane, проверяя, что обе подсети дошли до apiserver и controller-manager. Там же запускается `kubeadm init` ровно с теми конфигом и флагами, с которыми его вызывает роль. С kubeadm 1.37 флаг `--certificate-key` нельзя сочетать с `--config`, поэтому ключ сертификатов несёт сам конфиг. В GitLab CI те же проверки запускает `.gitlab-ci.yml`.

Зависимости для разработки: `ansible-core`, `ansible-lint`, `yamllint`, `pyyaml` и коллекции из `requirements.yml`.

`make lint` проверяет с точным регистром, что файлы, на которые ссылаются задачи, существуют. На macOS регистр в именах не различается, а на нодах Linux — различается: файл задачи называется `repo_Debian.yml`, с большой буквы, как `ansible_os_family`.

Пример раскатки кластера этим репозиторием без отдельного проекта: `inventory.ini`, `main.yaml` и `upgrade.yaml` в корне.
