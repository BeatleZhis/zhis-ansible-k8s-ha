# zhis-ansible-k8s-ha

Роль Ansible для HA-кластера Kubernetes на kubeadm.

![Схема раскатки](image.png)

Без haproxy: endpoint контрольной плоскости — это VIP от keepalived, который держится на мастерах.

## Что умеет

- HA-кластер из трёх мастеров и любого числа воркеров.
- containerd, CNI на выбор: Flannel или Calico.
- Dual-stack IPv4/IPv6: поды получают адреса обоих семейств и выходят в интернет по IPv6.
- Имя кластера по вашему выбору.
- Обновление Kubernetes по одной минорной версии за проход, с drain и uncordon каждой ноды.

## Требования

- ansible-core не ниже 2.15 и коллекции из `requirements.yml`.
- Debian 12 на всех нодах, SSH-доступ с sudo без пароля.
- Тестировалось на образе `debian-12-generic-amd64.qcow2`.
- Для dual-stack: на каждой ноде глобальный IPv6-адрес и IPv6-маршрут по умолчанию. Иначе роль остановится с ошибкой до каких-либо изменений.

## Инвентарь

Нужны две группы: `kube_control_plane` и `kube_node`.

```ini
[all:vars]
ansible_private_key_file=~/.ssh/id_ed25519_servers
ansible_user=debian

[kube_control_plane]
master1 ansible_host=192.168.1.101
master2 ansible_host=192.168.1.102
master3 ansible_host=192.168.1.103

[kube_node]
worker1 ansible_host=192.168.1.201
worker2 ansible_host=192.168.1.202
```

Первый мастер из списка инициализирует кластер и становится MASTER в keepalived.

## Установка

```shell
ansible-galaxy collection install -r requirements.yml
ansible-playbook main.yaml
```

Переменные для своего кластера задаются в `main.yaml`:

```yaml
vars:
  vip_ip_masters: "192.168.1.100/24"
  kubernetes_cni: flannel
  kubernetes_ipv6_enabled: true
  kubernetes_cluster_name: homelab
```

Полный список переменных — в [README роли](roles/zhis_k8s_ha/README.md).

После установки playbook печатает `admin.conf`. На мастерах `kubectl` уже настроен для пользователя из `ansible_user`.

## Dual-stack IPv6

```yaml
kubernetes_ipv6_enabled: true
```

Что при этом меняется:

- kubeadm получает обе подсети: поды `10.244.0.0/16` и `fd00:10:244::/56`, сервисы `10.96.0.0/16` и `fd00:10:96::/108`. Ноде выдаётся `/24` IPv4 и `/64` IPv6.
- На нодах включаются `net.ipv6.conf.all.forwarding` и `bridge-nf-call-ip6tables`.
- Flannel получает `EnableIPv6` и masquerade: поды с локальными адресами `fd00::/8` уходят наружу с глобальным IPv6-адресом ноды.
- Сервисы по умолчанию остаются IPv4. IPv6 у сервиса появится, если поставить ему `ipFamilyPolicy: PreferDualStack`.

Все адреса подсетей можно переопределить, см. `kubernetes_*_subnet*`.

С Calico dual-stack не проверялся на реальном кластере. Роль откажется работать, пока вы не поставите `kubernetes_calico_ipv6_allow_untested: true`.

## Имя кластера

```yaml
kubernetes_cluster_name: homelab
```

Имя попадает в конфигурацию kubeadm и в kubeconfig: контекст становится `kubernetes-admin@homelab`. Задаётся при создании кластера; переименование готового кластера роль не делает.

## Обновление версии

```shell
ansible-playbook upgrade.yaml -e kubernetes_version=1.34 -e kubernetes_upgrade_version=1.34.1
```

Ноды обрабатываются по одной: сначала мастера по порядку инвентаря, затем воркеры. На каждой ноде роль ставит новый kubeadm, выполняет `kubeadm upgrade apply` (первый мастер) или `kubeadm upgrade node` (остальные), выводит ноду из работы drain'ом, обновляет kubelet и kubectl, ждёт Ready и возвращает ноду в работу.

- За один проход — не больше одной минорной версии. Роль проверяет это до изменений и подскажет, если пропущена версия.
- Нода, на которой kubelet уже нужной версии, пропускается. Прерванное обновление можно просто запустить заново.
- Если PodDisruptionBudget не даёт вывести ноду, добавьте `-e kubernetes_upgrade_drain_options=--disable-eviction`.
- CNI роль при обновлении не трогает: Flannel и Calico обновляйте отдельно.

## Подключение роли в другом проекте

Роль лежит в подкаталоге `roles/zhis_k8s_ha`, поэтому при установке из git указывается подкаталог:

```shell
ansible-galaxy role install "git+https://gitlab.com/<группа>/zhis-ansible-k8s-ha.git,main,roles/zhis_k8s_ha"
```

## Проверка без железа

```shell
make lint           # yamllint и ansible-lint
make syntax         # синтаксис playbook
make kubeadm-check  # рендер шаблонов для IPv4 и dual-stack и прогон фаз kubeadm 1.33 в контейнере
```

`make kubeadm-check` нужен docker: он скачивает kubeadm, проверяет контрольную сумму и в одноразовом контейнере собирает по отрендеренному конфигу манифесты control plane, проверяя, что обе подсети дошли до apiserver и controller-manager. В GitLab CI те же проверки запускаются в `.gitlab-ci.yml`.

## LoadBalancer для сервисов

MetalLB ставится отдельно:

```shell
helm repo add metallb https://metallb.github.io/metallb
helm repo update
helm upgrade -i -n metallb-system --create-namespace metallb metallb/metallb
```

И пул адресов:

```yaml
apiVersion: metallb.io/v1beta1
kind: IPAddressPool
metadata:
  name: default-pool
  namespace: metallb-system
spec:
  addresses:
  - 192.168.1.200/32
---
apiVersion: metallb.io/v1beta1
kind: L2Advertisement
metadata:
  name: default-pool-advertisement
  namespace: metallb-system
spec:
  ipAddressPools:
  - default-pool
```

## Что изменилось по сравнению с прежней версией роли

- Роль переехала из `roles/zhis-ansible-k8s-ha` в `roles/zhis_k8s_ha`: имя с подчёркиваниями, как требует ansible-galaxy.
- `kubernetes_cni` теперь принимает `flannel` или `calico`. Прежнее значение `flanel` тоже работает.
- kubeadm инициализирует кластер по конфигу из шаблона `kubeadm-config.yaml.j2`, а не по флагам в командной строке. Подсети и endpoint задаются в `kubernetes_config_cluster_configuration`; `kubernetes_kubeadm_init_extra_opts` больше не принимает `--pod-network-cidr` и `--service-cidr`.
- `kubernetes_version_kubeadm` по умолчанию пуст: берётся версия установленного kubeadm. Прежнее значение `stable` заставляло kubeadm ходить за версией в сеть.
- kubelet работает с `cgroupDriver: systemd`, как и containerd. Раньше kubelet оставался на `cgroupfs`, и он расходился с containerd.
- `kubectl` на мастерах настраивается для пользователя из `ansible_user`, а не для root.
- keepalived ставится только на мастера, а приоритеты больше не зависят от состава запуска.
- Образ pause в containerd совпадает с ожидаемым kubeadm.
- `kubectl`-команды с секретами не выводятся в лог.

## Разработка

Структура роли стандартная: `defaults`, `handlers`, `meta`, `tasks`, `templates`. Точки входа:

| Файл задач     | Назначение                                                 |
| -------------- | ---------------------------------------------------------- |
| `main.yml`     | Установка кластера (`main.yaml`)                           |
| `upgrade.yml`  | Обновление ноды (`upgrade.yaml`)                           |
| `render.yml`   | Рендер шаблонов без изменений на хосте (`tests/render.yml`) |
