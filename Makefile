.PHONY: lint syntax render validate kubeadm-check all

# Ansible и коллекции ставятся отдельно, например в venv:
#   pip install "ansible-core>=2.15" ansible-lint yamllint pyyaml
#   ansible-galaxy collection install -r requirements.yml

lint:
	yamllint .
	ansible-lint
	python3 tests/check_ci_config.py .gitlab-ci.yml
	python3 tests/check_task_files.py .

syntax:
	ansible-playbook --syntax-check main.yaml
	ansible-playbook --syntax-check upgrade.yaml
	ansible-playbook -i tests/inventory.ini --syntax-check tests/render.yml

# Версии в сценариях закреплены, поэтому при проверке старым или новым kubeadm
# они приводятся к его версии: kubeadm отказывается разворачивать слишком старый cluster.
KUBEADM_FLAT := $(patsubst v%,%,$(KUBEADM_VERSION))
kubeadm-check: RENDER_EXTRA = -e kubernetes_version_kubeadm=$(KUBEADM_FLAT) -e kubernetes_package_version=$(KUBEADM_FLAT)

render:
	rm -rf tests/out
	ansible-playbook -i tests/inventory.ini tests/render.yml \
		-e @tests/scenarios/ipv4.yaml -e kubernetes_render_scenario=ipv4 $(RENDER_EXTRA)
	ansible-playbook -i tests/inventory.ini tests/render.yml \
		-e @tests/scenarios/dual-stack.yaml -e kubernetes_render_scenario=dual-stack $(RENDER_EXTRA)

# Валидация отрендеренного конфига kubeadm настоящим kubeadm 1.33
# в одноразовом контейнере. Нужен docker.
KUBEADM_VERSION ?= v1.37.4
KUBEADM_ARCH ?= linux/amd64
KUBEADM_PLATFORM_FLAG ?= --platform linux/amd64

kubeadm-check: render
	rm -rf tests/.kubeadm && mkdir -p tests/.kubeadm
	curl -fsSL "https://dl.k8s.io/release/$(KUBEADM_VERSION)/bin/$(KUBEADM_ARCH)/kubeadm" -o tests/.kubeadm/kubeadm
	curl -fsSL "https://dl.k8s.io/release/$(KUBEADM_VERSION)/bin/$(KUBEADM_ARCH)/kubeadm.sha256" -o tests/.kubeadm/kubeadm.sha256
	echo "$$(cat tests/.kubeadm/kubeadm.sha256)  tests/.kubeadm/kubeadm" | shasum -a 256 -c -
	for scenario in ipv4 dual-stack; do \
		docker run --rm $(KUBEADM_PLATFORM_FLAG) -v "$$(pwd):$$(pwd)" -w "$$(pwd)" \
			-v "$$(pwd)/tests/.kubeadm:/kb:ro" alpine:3.20 sh -c \
			'cp /kb/kubeadm /usr/local/bin/kubeadm && chmod +x /usr/local/bin/kubeadm && ./tests/kubeadm_phases.sh '"$$scenario"'; rc=$$?; rm -rf /etc/kubernetes /var/lib/kubelet; exit $$rc'; \
	done

# Защита установки на настоящем конфиге роли: семь сценариев от пустой машины
# до кластера с другой подсетью. Нужен docker: задачам нужен root.
guard-check: render
	docker run --rm -v "$$(pwd):$$(pwd)" -w "$$(pwd)" python:3.12-bookworm sh -c \
		'apt-get update -qq > /dev/null && apt-get install -y -qq sudo > /dev/null && pip install -q ansible-core \
		 && ansible-galaxy collection install -r requirements.yml -p /tmp/collections > /dev/null \
		 && ANSIBLE_COLLECTIONS_PATH=/tmp/collections ansible-playbook -i tests/inventory.ini tests/guard.yml'

validate: lint syntax kubeadm-check guard-check
