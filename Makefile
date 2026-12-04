# Let's use bash!
SHELL := /bin/bash
.SHELLFLAGS := -euo pipefail -c

# --- Configuration Variables ---
# Reuse container content if possible. Set to 'false' to always rebuild.
USE_CACHE ?= true
USE_CONTAINER ?= true

# Container and Python Configuration
CONTAINER_ENGINE ?= podman
# Pre-built builder image (see builder/Containerfile and the build-builder.yml
# workflow). It ships the toolchain (python3.12 + devel, gcc, git, make) so the
# check-python-version / install-deps steps become no-ops and builds are faster.
# Set BUILDER_NAMESPACE to match your quay namespace, or override CONTAINER_IMAGE
# entirely to fall back to the plain base, e.g.:
#   make build CONTAINER_IMAGE=quay.io/centos/centos:stream10
BUILDER_NAMESPACE ?= os-migrate
CONTAINER_IMAGE  ?= quay.io/$(BUILDER_NAMESPACE)/os-migrate-builder:latest
CONTAINER_NAME   ?= os-migrate
PYTHON_VERSION   ?= 3.12

# Directory and Mount Structure
COLLECTION_ROOT         := $(CURDIR)
CONTAINER_COLLECTION_ROOT := /ansible_collections/os_migrate/os_migrate
MOUNT_PATH                := $(COLLECTION_ROOT):$(CONTAINER_COLLECTION_ROOT)
VENV_DIR                  := $(CONTAINER_COLLECTION_ROOT)/.venv

# --- Core Logic for Container Creation ---

# Check if the container already exists and strip any whitespace/newlines
CONTAINER_EXISTS = $(strip $(shell $(CONTAINER_ENGINE) ps -a -q -f name=$(CONTAINER_NAME)))


# --- Dynamic Variable Setup ---

# Check if SELinux is enforcing to set container security options
GETENFORCE_CMD := $(shell command -v getenforce 2>/dev/null)
SELINUX_ENFORCING := $(shell $(GETENFORCE_CMD) 2>/dev/null | grep -q "Enforcing" && echo "yes" || echo "no")

ifeq ($(SELINUX_ENFORCING),yes)
    SECURITY_OPT := --security-opt label=disable
else
    SECURITY_OPT :=
endif

# Extract collection metadata from galaxy.yml
GALAXY_YML := $(COLLECTION_ROOT)/galaxy.yml
ifneq ($(wildcard $(GALAXY_YML)),)
    COLLECTION_NAMESPACE := $(shell grep -E "^namespace:" $(GALAXY_YML) | sed 's/namespace: *//g')
    COLLECTION_NAME      := $(shell grep -E "^name:" $(GALAXY_YML) | sed 's/name: *//g')
    COLLECTION_VERSION   := $(shell grep -E "^version:" $(GALAXY_YML) | sed 's/version: *//g')
    COLLECTION_TARBALL   := $(COLLECTION_NAMESPACE)-$(COLLECTION_NAME)-$(COLLECTION_VERSION).tar.gz
else
    COLLECTION_TARBALL   :=
endif

# Collection install path (project-local, excluded from build via build_ignore)
COLLECTIONS_PATH       := $(CONTAINER_COLLECTION_ROOT)/.ansible/collections
COLLECTION_INSTALL_DIR := $(COLLECTIONS_PATH)/ansible_collections/$(COLLECTION_NAMESPACE)/$(COLLECTION_NAME)

# --- Core Logic for Container Creation ---

# Check if the container already exists
CONTAINER_EXISTS = $(shell $(CONTAINER_ENGINE) ps -a -q -f name=$(CONTAINER_NAME))

# Determine if we need to create a container based on cache settings and existence.
# Default to 0 (don't create).
CREATE_CONTAINER := 0
ifeq ($(USE_CACHE),true)
    # If using cache, only create if the container doesn't exist.
    ifeq ($(CONTAINER_EXISTS),)
        CREATE_CONTAINER := 1
    endif
else
    # If not using cache, always create a fresh container.
    CREATE_CONTAINER := 1
endif

# --- Phony Targets Definition ---
.PHONY: all help build clean-build tests test-ansible-lint test-ansible-sanity test-ansible-units \
        test-func create-centos-container clean-centos-container check-root check-python-version \
        create-venv install-deps install generate-auth-files

# --- Main User-Facing Targets ---

# Default target when running `make`
all: build

# Help screen
help:
	@echo "Available targets:"
	@echo "  help                  - Display this help message"
	@echo "  build                 - Build the Ansible collection tarball"
	@echo "  clean-build           - Remove the built collection tarball"
	@echo "  install               - Build and install the collection and all dependencies in the container"
	@echo "  tests                 - Launch all available tests (lint, sanity, units)"
	@echo "  test-ansible-lint     - Launch ansible-lint tests"
	@echo "  test-ansible-sanity   - Launch ansible-sanity tests"
	@echo "  test-ansible-units    - Launch ansible-test unit tests"
	@echo "  test-func             - Launch functional tests against gostack (in container)"
	@echo "  test-e2e-tenant       - Launch e2e tenant tests"
	@echo "  test-e2e-admin        - Launch e2e admin tests"
	@echo "  generate-auth-files   - Generate auth files for e2e tests"
	@echo ""
	@echo "  create-centos-container - Create the CentOS container (if needed)"
	@echo "  clean-centos-container  - Stop and remove the CentOS container"
	@echo "  create-venv           - Create the Python virtual environment in the container"
	@echo "  install-deps          - Install Python dependencies from requirements files"
	@echo "  vendor-import         - Import the OpenStack upstream collection as a git submodule"
	@echo "  vendor-links          - Create symlinks for vendored modules and module_utils"
	@echo "  vendor-clean          - Remove symlinks for vendored modules and module_utils"
	@echo ""
	@echo "Customizable variables:"
	@echo "  USE_CACHE        - Reuse container if it exists (default: $(USE_CACHE))"
	@echo "  CONTAINER_ENGINE - Container runtime (default: $(CONTAINER_ENGINE))"
	@echo "  CONTAINER_IMAGE  - Container image (default: $(CONTAINER_IMAGE))"
	@echo "  PYTHON_VERSION   - Python version to use in the container (default: $(PYTHON_VERSION))"

# --- Vendor install ---
VENDOR_DIR         := plugins/modules/_vendor
UPSTREAM_REPO      := $(VENDOR_DIR)/openstack.cloud
UPSTREAM_MODULES   := $(UPSTREAM_REPO)/plugins/modules
UPSTREAM_UTILS     := $(UPSTREAM_REPO)/plugins/module_utils

# Latest stable release:
OS_CLOUD_VERSION   ?= 2.6.0
OS_CLOUD_REPO      ?= https://github.com/openstack/ansible-collections-openstack.git

# List of required modules from vendor openstack.cloud collection.
VENDORED_MODULES := auth compute_flavor compute_flavor_info floating_ip identity_domain identity_role \
	identity_user identity_user_info image image_info keypair network networks_info port project \
	project_info role_assignment router security_group security_group_rule server \
	server_action server_info server_volume subnet subnets_info volume volume_info

# module_utils copied from openstack.cloud. Upstream's resource.py (StateMachine,
# used by the identity_* modules) is vendored as openstack_resource.py because
# os-migrate already has its own, unrelated plugins/module_utils/resource.py.
VENDORED_MODULE_UTILS := openstack ironic openstack_resource

# Sanity test excludes for vendored OpenStack modules and upstream sources.
VENDORED_SANITY_EXCLUDES := \
	--exclude plugins/modules/_vendor/ \
	$(foreach mod,$(VENDORED_MODULES),--exclude plugins/modules/$(mod).py ) \
	$(foreach util,$(VENDORED_MODULE_UTILS),--exclude plugins/module_utils/$(util).py )

# Ansible-lint CLI excludes for the same vendored content. They are kept out of
# .ansible-lint on purpose: partner certification does not allow exclude_paths
# to exclude content directories such as plugins/.
ANSIBLE_LINT_VENDORED_EXCLUDES := \
	--exclude .ansible/collections/ \
	--exclude plugins/modules/_vendor/ \
	$(foreach mod,$(VENDORED_MODULES),--exclude plugins/modules/$(mod).py ) \
	$(foreach util,$(VENDORED_MODULE_UTILS),--exclude plugins/module_utils/$(util).py )

.PHONY: vendor-import vendor-links vendor-clean

# Fetch the upstream openstack.cloud collection at $(OS_CLOUD_VERSION).
# This is a plain clone into the gitignored $(VENDOR_DIR), not a git submodule:
# nothing is added to this repository's index or .gitmodules, and no submodule
# state under .git/modules can get out of sync and break the build.
# An existing checkout is reused only if it is a repository of its own: an
# empty or stale directory would otherwise make the git commands below run
# against the os-migrate repository itself.
vendor-import: vendor-clean
	@echo "--- Fetching openstack.cloud $(OS_CLOUD_VERSION) into $(UPSTREAM_REPO) ---"
	@# "|| true": these probes fail when there is no checkout yet, which must not
	@# abort the recipe under .SHELLFLAGS -e (GNU make >= 3.82, e.g. in CI).
	@top="$$(git -C "$(UPSTREAM_REPO)" rev-parse --show-toplevel 2>/dev/null || true)"; \
	here="$$(cd "$(UPSTREAM_REPO)" 2>/dev/null && pwd -P || true)"; \
	if [ -z "$$top" ] || [ "$$top" != "$$here" ]; then \
		rm -rf "$(UPSTREAM_REPO)" && mkdir -p "$(VENDOR_DIR)" && \
		git -c advice.detachedHead=false clone --quiet --depth 1 --branch "$(OS_CLOUD_VERSION)" "$(OS_CLOUD_REPO)" "$(UPSTREAM_REPO)" || exit 1; \
	else \
		git -C "$(UPSTREAM_REPO)" fetch --quiet --depth 1 origin tag "$(OS_CLOUD_VERSION)" && \
		git -C "$(UPSTREAM_REPO)" -c advice.detachedHead=false checkout --quiet "$(OS_CLOUD_VERSION)" || exit 1; \
	fi; \
	echo "openstack.cloud checked out at $$(git -C "$(UPSTREAM_REPO)" describe --tags)"

# Copy vendored modules and module_utils into the collection.
# They are written as real files (not symlinks into _vendor/), so the built
# collection is self-contained and plugins/modules/_vendor/ can be left out of
# the tarball (see build_ignore in galaxy.yml). Modules are rewritten to use
# os-migrate's copies of the openstack.cloud module_utils and doc fragment.
# "rm -f" first: writing through a leftover symlink would modify _vendor/.
vendor-links: vendor-import
	@echo "--- Copying vendored modules ---"
	@for mod in $(VENDORED_MODULES); do \
		rm -f plugins/modules/$$mod.py; \
		sed -e 's/ansible_collections\.openstack\.cloud\.plugins\.module_utils\.resource import/ansible_collections.os_migrate.os_migrate.plugins.module_utils.openstack_resource import/g' \
			-e 's/ansible_collections\.openstack\.cloud\.plugins\.module_utils\./ansible_collections.os_migrate.os_migrate.plugins.module_utils./g' \
			-e 's/^\( *\)- openstack\.cloud\.openstack$$/\1- os_migrate.os_migrate.openstack/' \
			$(UPSTREAM_MODULES)/$$mod.py > plugins/modules/$$mod.py || exit 1; \
		echo "Vendored module: os_migrate.os_migrate.$$mod"; \
	done
	@echo "--- Copying vendored module_utils ---"
	@for util in $(VENDORED_MODULE_UTILS); do \
		src=$$util; [ "$$util" = openstack_resource ] && src=resource; \
		rm -f plugins/module_utils/$$util.py; \
		sed -e 's/ansible_collections\.openstack\.cloud\.plugins\.module_utils\.resource import/ansible_collections.os_migrate.os_migrate.plugins.module_utils.openstack_resource import/g' \
			-e 's/ansible_collections\.openstack\.cloud\.plugins\.module_utils\./ansible_collections.os_migrate.os_migrate.plugins.module_utils./g' \
			-e "s/collection_name='openstack\.cloud'/collection_name='os_migrate.os_migrate'/g" \
			$(UPSTREAM_UTILS)/$$src.py > plugins/module_utils/$$util.py || exit 1; \
		echo "Vendored module_util: os_migrate.os_migrate.$$util"; \
	done

# Remove the vendored files generated by vendor-links. Refuses to delete a file
# tracked by git, so a name clash in the lists above cannot delete os-migrate's
# own code.
vendor-clean:
	@echo "--- Removing vendored modules and module_utils ---"
	@files="$(foreach mod,$(VENDORED_MODULES),plugins/modules/$(mod).py) \
		$(foreach util,$(VENDORED_MODULE_UTILS),plugins/module_utils/$(util).py)"; \
	for f in $$files; do \
		if git ls-files --error-unmatch "$$f" >/dev/null 2>&1; then \
			echo "ERROR: $$f is tracked by git, refusing to delete it as vendored code" >&2; \
			exit 1; \
		fi; \
	done; \
	rm -f $$files
	@rm -rf plugins/module_utils/openstack/cloud


# --- Build Targets ---

build: check-root clean-build install-deps
	@echo "--- Building Ansible collection: $(COLLECTION_TARBALL) ---"
	@$(CONTAINER_ENGINE) exec -w $(CONTAINER_COLLECTION_ROOT) $(CONTAINER_NAME) bash -c '\
		trap "make vendor-clean >/dev/null 2>&1 || true" EXIT; \
		make vendor-links && \
		source $(VENV_DIR)/bin/activate && \
		pip install ansible-core && \
		ansible-galaxy collection build --force'


clean-build:
	@echo "--- Cleaning built collection ---"
	@if [ -n "$(COLLECTION_TARBALL)" ]; then \
		if [ -f "$(COLLECTION_TARBALL)" ]; then \
			echo "Removing $(COLLECTION_TARBALL)"; \
			rm -f "$(COLLECTION_TARBALL)"; \
		fi \
	else \
		echo "Skipping removal, collection tarball name not determined from galaxy.yml."; \
	fi

# --- Container and Environment Setup Targets ---

# Define a reusable function to verify we're in the right directory
define verify_collection_root
    @if [ ! -f "$(COLLECTION_ROOT)/galaxy.yml" ]; then \
        echo "Error: Must be run from the Ansible collection root directory (missing galaxy.yml)."; \
        exit 1; \
    fi
endef

check-root:
	$(call verify_collection_root)

create-centos-container:
ifeq ($(CREATE_CONTAINER),1)
	@# This recipe runs only if a new container is needed.
	@# First, check with a shell 'if' if the old one must be cleaned up.
	@if [ "$(USE_CACHE)" = "false" ] && [ -n "$(CONTAINER_EXISTS)" ]; then \
		echo "--- Stale container found and USE_CACHE is false. Cleaning it first. ---"; \
		$(MAKE) clean-centos-container; \
	fi
	@echo "--- Spawning new container: $(CONTAINER_NAME) ---"
	@$(CONTAINER_ENGINE) run --pull always -q --rm -d --name $(CONTAINER_NAME) -v $(MOUNT_PATH) \
		$(SECURITY_OPT) $(CONTAINER_IMAGE) sleep infinity
else
	@# This recipe runs if CREATE_CONTAINER is 0
	@echo "--- Using cached container ---"
endif

clean-centos-container:
	@echo "--- Removing container '$(CONTAINER_NAME)' if it exists ---"
	@$(CONTAINER_ENGINE) rm -f $(CONTAINER_NAME)

check-python-version: create-centos-container
	@echo "--- Checking for Python $(PYTHON_VERSION) in container ---"
	@$(CONTAINER_ENGINE) exec $(CONTAINER_NAME) bash -c '\
	if [[ ! -x "$$(command -v pip$(PYTHON_VERSION))" ]]; then \
		echo "Installing Python $(PYTHON_VERSION) development packages..."; \
		dnf upgrade --refresh -y --skip-broken --nobest && \
		dnf -y install gcc python$(PYTHON_VERSION) python$(PYTHON_VERSION)-devel >/dev/null || \
			(echo "Error: packages are unavailable." && exit 1); \
	fi'

create-venv: check-python-version
	@echo "--- Ensuring venv exists at $(VENV_DIR) ---"
	@$(CONTAINER_ENGINE) exec -w $(CONTAINER_COLLECTION_ROOT) $(CONTAINER_NAME) bash -c '\
		if [[ ! -d "$(VENV_DIR)" ]]; then \
			echo "Creating venv..."; \
			python$(PYTHON_VERSION) -m venv $(VENV_DIR); \
		fi'

install-deps: create-venv
	@echo "--- Installing/updating Python dependencies ---"
	@$(CONTAINER_ENGINE) exec -w $(CONTAINER_COLLECTION_ROOT) $(CONTAINER_NAME) bash -c '\
		dnf install -y git; \
		source $(VENV_DIR)/bin/activate; \
		pip install --root-user-action ignore -q --upgrade pip; \
		pip install --root-user-action ignore -q -r requirements.txt; \
		pip install --root-user-action ignore -q -r requirements-tests.txt'

install: build
	@echo "--- Installing collection $(COLLECTION_TARBALL) into the container ---"
	@$(CONTAINER_ENGINE) exec -w $(CONTAINER_COLLECTION_ROOT) $(CONTAINER_NAME) bash -c '\
		source $(VENV_DIR)/bin/activate; \
		rm -rf "$(COLLECTION_INSTALL_DIR)"; \
		export ANSIBLE_COLLECTIONS_PATH="$(COLLECTIONS_PATH)"; \
		pip install ansible-core && \
		ansible-galaxy collection install $(COLLECTION_TARBALL) \
		  --collections-path "$(COLLECTIONS_PATH)" --force-with-deps'

# --- Test Targets ---

tests: test-ansible-lint test-ansible-sanity test-ansible-units

test-ansible-lint: install-deps
	@echo "--- Launching ansible-lint ---"
	@$(CONTAINER_ENGINE) exec -w $(CONTAINER_COLLECTION_ROOT) $(CONTAINER_NAME) bash -c '\
		trap "make vendor-clean >/dev/null 2>&1 || true" EXIT; \
		make vendor-links && \
		source $(VENV_DIR)/bin/activate && \
		ansible-lint $(ANSIBLE_LINT_VENDORED_EXCLUDES)'
	@if [[ $(USE_CACHE) == false ]]; then $(MAKE) clean-centos-container; fi

test-ansible-sanity: install-deps
	@echo "--- Running Ansible sanity tests ---"
	@$(CONTAINER_ENGINE) exec -w $(CONTAINER_COLLECTION_ROOT) $(CONTAINER_NAME) bash -c '\
		trap "make vendor-clean >/dev/null 2>&1 || true" EXIT; \
		make vendor-links && \
		source $(VENV_DIR)/bin/activate && \
		ansible-test sanity --python $(PYTHON_VERSION) --requirements \
		  $(VENDORED_SANITY_EXCLUDES)'
	@if [[ $(USE_CACHE) == false ]]; then $(MAKE) clean-centos-container; fi

test-ansible-units: install-deps
	@echo "--- Running Ansible unit tests ---"
	@$(CONTAINER_ENGINE) exec -w $(CONTAINER_COLLECTION_ROOT) $(CONTAINER_NAME) bash -c '\
		trap "make vendor-clean >/dev/null 2>&1 || true" EXIT; \
		make vendor-links && \
		source $(VENV_DIR)/bin/activate && \
		ansible-test units --python $(PYTHON_VERSION) --local'
	@if [[ $(USE_CACHE) == false ]]; then $(MAKE) clean-centos-container; fi

# --- Functional tests (gostack) ---
# gostack repo/ref to build the fake OpenStack server from.
GOSTACK_REPO ?= https://github.com/os-migrate/gostack.git
GOSTACK_REF  ?= main

# Run tests/func against two gostack fake-OpenStack instances (a source and a
# destination cloud), entirely inside the build container. Builds gostack from
# $(GOSTACK_REF) (override with: make test-func GOSTACK_REF=my-branch). The
# vendored openstack.cloud symlinks are removed again on exit, so the working
# tree is left clean.
#
# NOTE: the default builder image is amd64-only. On a non-amd64 host (e.g. Apple
# silicon) it runs under emulation and the compiled gostack binary segfaults;
# use a multi-arch base image there, e.g.:
#   make test-func CONTAINER_IMAGE=quay.io/centos/centos:stream9
# (if you switch CONTAINER_IMAGE architecture, run 'rm -rf .venv' first, since
# an existing venv is reused and its wheels are arch-specific).
test-func: install-deps
	@echo "--- Running functional tests against gostack (in container) ---"
	@$(CONTAINER_ENGINE) exec -w $(CONTAINER_COLLECTION_ROOT) $(CONTAINER_NAME) bash -c '\
		set -e; \
		if ! command -v go >/dev/null 2>&1 || ! command -v curl >/dev/null 2>&1; then dnf clean all -q; fi; \
		command -v go >/dev/null 2>&1 || dnf install -y -q golang git; \
		command -v curl >/dev/null 2>&1 || dnf install -y -q --allowerasing curl; \
		rm -rf /tmp/gostack && git clone --depth 1 --branch $(GOSTACK_REF) $(GOSTACK_REPO) /tmp/gostack; \
		( cd /tmp/gostack && go build -o bin/fake-openstack ./cmd/fake-openstack ); \
		make vendor-links; \
		trap "make vendor-clean >/dev/null 2>&1 || true" EXIT; \
		source $(VENV_DIR)/bin/activate; \
		export ANSIBLE_COLLECTIONS_PATH="/:$(COLLECTIONS_PATH)"; \
		ansible-galaxy collection install \
			$(CONTAINER_COLLECTION_ROOT)/plugins/modules/_vendor/openstack.cloud \
			-p "$(COLLECTIONS_PATH)" --force; \
		GOSTACK_BIN=/tmp/gostack/bin/fake-openstack bash tests/func/run-gostack.sh'
	@if [[ $(USE_CACHE) == false ]]; then $(MAKE) clean-centos-container; fi


# --- E2E Test Auth Generation ---

generate-auth-files: install-deps install
	@echo "--- Generating auth files ---"
	@echo "SRC_CLOUD: $(SRC_CLOUD)"
	@echo "DST_CLOUD: $(DST_CLOUD)"
	@if [ -z "$(SRC_CLOUD)" ] || [ -z "$(DST_CLOUD)" ]; then \
		echo "Error: SRC_CLOUD and DST_CLOUD variables must be set"; \
		exit 1; \
	fi
	@$(CONTAINER_ENGINE) exec -w $(CONTAINER_COLLECTION_ROOT) $(CONTAINER_NAME) bash -c '\
		source "$(VENV_DIR)/bin/activate" && \
		pip install --root-user-action ignore -q shyaml && \
		dnf -y install util-linux openssh-clients sshpass && \
		./scripts/auth-from-clouds.sh --config "$(CONTAINER_COLLECTION_ROOT)/tests/clouds.yml" --src "$(SRC_CLOUD)" --dst "$(DST_CLOUD)" | tee "$(CONTAINER_COLLECTION_ROOT)/tests/auth_tenant.yml"'


test-e2e-tenant: install-deps install generate-auth-files
	@echo "--- Running e2e tenant tests ---"
	@$(CONTAINER_ENGINE) exec -w $(CONTAINER_COLLECTION_ROOT) $(CONTAINER_NAME) bash -c '\
		if [ ! -f "$(CONTAINER_COLLECTION_ROOT)/tests/auth_tenant.yml" ]; then \
			echo "Error: auth_tenant.yml not found. Please run auth generation first."; \
			exit 1; \
		fi && \
		source $(VENV_DIR)/bin/activate && \
		cd tests/e2e; \
		export ANSIBLE_COLLECTIONS_PATH="$(COLLECTIONS_PATH)"; \
		ansible-playbook \
			-v \
			-i $(CONTAINER_COLLECTION_ROOT)/inventory/localhost.yml \
			-e os_migrate_tests_tmp_dir=$(CONTAINER_COLLECTION_ROOT)/tests/e2e/tmp \
			-e os_migrate_data_dir=$(CONTAINER_COLLECTION_ROOT)/tests/e2e/tmp/data \
			-e os_migrate_conversion_host_key=$(CONTAINER_COLLECTION_ROOT)/tests/e2e/tmpdata/conversion/ssh.key \
			-e @$(CONTAINER_COLLECTION_ROOT)/tests/auth_tenant.yml \
			-e @$(CONTAINER_COLLECTION_ROOT)/tests/e2e/tasks/tenant/scenario_variables.yml \
			$(OS_MIGRATE_E2E_TEST_ARGS) test_as_tenant.yml'

# --- Docs Targets ---

docs: docs-diagrams
	@echo "--- Generate documentation ---"
	@$(CONTAINER_ENGINE) exec -w $(CONTAINER_COLLECTION_ROOT) $(CONTAINER_NAME) bash -c '\
		dnf -y install git-core && \
		source $(VENV_DIR)/bin/activate && \
		pip install --root-user-action ignore -r requirements-docs.txt && \
		./scripts/docs-build.sh'

docs-diagrams: install
	@echo "--- Generate diagrams ---"
	@$(CONTAINER_ENGINE) exec -w $(CONTAINER_COLLECTION_ROOT) $(CONTAINER_NAME) bash -c '\
		dnf config-manager --set-enabled crb && \
		dnf install -y epel-release && \
		dnf install -y plantuml graphviz && \
		plantuml -progress -SDpi=150 -output render ./docs/src/images/plantuml/*.plantuml && \
		echo'
