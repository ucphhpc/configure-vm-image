
OWNER:=rasmunk
PACKAGE_NAME=configure-vm-image
PACKAGE_NAME_fmtTED=$(subst -,_,${PACKAGE_NAME})
CONFIGURE_IMAGES_DIR=configure-images
ARGS=

ENVHELP_DIR=./envhelp
LOCAL_PYTHON_BIN=${ENVHELP_DIR}/lpython

.PHONY: all
all: init install-dep install

.PHONY: init
init:
	mkdir -p ${CONFIGURE_IMAGES_DIR}

.PHONY: clean
clean: distclean
	@rm -f ./envhelp/local.depends
	@rm -f ./envhelp/dev-requirements.depends
	@rm -f ./envhelp/test-requirements.depends
	@rm -f ./envhelp/prod-requirements.depends
	@rm -rf ./envhelp/venv
	@rm -rf ./envhelp/output
	@rm -rf ./envhelp/staging
	@rm -rf ./public/build

.PHONY: fmt
fmt: ./envhelp/local.depends
	make fmt-py

.PHONY: fmt-py
fmt-py: ./envhelp/dev-requirements.depends
# https://docs.astral.sh/ruff/formatter/#sorting-imports
# Sort the imports first and then reformat
	@$(LOCAL_PYTHON_BIN) -m ruff check --select I --fix .
	@$(LOCAL_PYTHON_BIN) -m ruff format .

.PHONY: lint
lint: ./envhelp/local.depends
	make lint-py

.PHONY: lint-py
lint-py: ./envhelp/local.depends ./envhelp/dev-requirements.depends
	@$(LOCAL_PYTHON_BIN) -m ruff check .

.PHONY: lint-py-fix
lint-py-fix: ./envhelp/local.depends ./envhelp/dev-requirements.depends
	@$(LOCAL_PYTHON_BIN) -m ruff check --fix .

.PHONY: configure
configure: install
	${ENVHELP_CONFIGURE} ${ARGS}

.PHONY: development
development: ./envhelp/local.depends

.PHONY: dist
dist: ./envhelp/local.depends build

.PHONY: distclean
distclean:
	@rm -rf ./dist
	@rm -fr ./build
	@rm -fr ./$(PACKAGE_NAME).egg-info
	@rm -fr ./$(PACKAGE_NAME_FORMATTED).egg-info

.PHONY: maintainer-clean
maintainer-clean:
	@echo 'This command is intended for maintainers to use; it'
	@echo 'deletes files that may need special tools to rebuild.'
	${MAKE} clean

.PHONY: install
install: ./envhelp/local.depends
	${LOCAL_PYTHON_BIN} -m pip install .

.PHONY: uninstall
uninstall: ./envhelp/local.depends
	${LOCAL_PYTHON_BIN} -m pip uninstall -y ${PACKAGE_NAME}

.PHONY: install-dep
install-dep: ./envhelp/prod-requirements.depends

.PHONY: uninstall-dep
uninstall-dep: ./envhelp/venv/pyvenv.cfg
	${LOCAL_PYTHON_BIN} -m pip uninstall -r requirements.txt
	rm -f ./envhelp/prod-requirements.depends

.PHONY: installtest
installtest:
	make ./envhelp/local.depends
	make ./envhelp/test-requirements.depends

.PHONY: uninstalltest
uninstalltest:
	$(LOCAL_PYTHON_BIN) -m pip uninstall -y -r requirements/test-requirements.txt
	@rm -fr ./envhelp/test-requirements.depends

.PHONY: test
test: ./envhelp/local.depends ./envhelp/test-requirements.depends
	$(LOCAL_PYTHON_BIN) -m pytest -m 'not smoke' -s -v tests/

.PHONY: dockertest-clean
dockertest-clean:
	docker rmi -f ${OWNER}/configure-vm-image-tests

.PHONY: dockertest-build
dockertest-build:
# Use the docker image to test the installation
	docker build -f tests/Dockerfile -t ${OWNER}/configure-vm-image-tests .

.PHONY: dockertest-run
dockertest-run:
	docker run -it ${OWNER}/configure-vm-image-tests

# Environment Helpers
./envhelp/docs.depends: ./envhelp/local.depends
	@echo "installing docs dependencies"
	@./envhelp/venv/bin/pip install -q -r docs/local-requirements.txt
	@touch ./envhelp/docs.depends

./envhelp/local.depends: ./envhelp/venv/pyvenv.cfg
	@echo "installing development dependencies"
	@./envhelp/venv/bin/pip install -q -r requirements/local-requirements.txt
	@touch ./envhelp/local.depends

./envhelp/dev-requirements.depends:
	@echo "installing development dependencies"
	@./envhelp/venv/bin/pip install -q -r requirements/dev-requirements.txt
	@touch ./envhelp/dev-requirements.depends

./envhelp/test-requirements.depends:
	@echo "installing test dependencies"
	@./envhelp/venv/bin/pip install -q -r requirements/test-requirements.txt
	@touch ./envhelp/test-requirements.depends

./envhelp/prod-requirements.depends:
	@echo "installing production dependencies"
	@./envhelp/venv/bin/pip install -q -r requirements/prod-requirements.txt
	@touch ./envhelp/prod-requirements.depends

./envhelp/smoke-requirements.depends:
	@echo "installing smoke test dependencies"
	@./envhelp/venv/bin/pip install -q -r requirements/smoke-test-requirements.txt
	@touch ./envhelp/smoke-requirements.depends

./envhelp/venv/pyvenv.cfg:
	@echo "provisioning environment"
	python3 -m venv ./envhelp/venv