VENV := .venv
PYTHON := $(VENV)/bin/python
PIP := $(VENV)/bin/pip
PYTEST := $(VENV)/bin/pytest
RUFF := $(VENV)/bin/ruff
MYPY := $(VENV)/bin/mypy

.PHONY: setup run run-real test lint clean deploy deb release

setup:
	python3 -m venv $(VENV)
	$(PIP) install -e ".[dev]"
	$(PYTHON) -c "import pygame; pygame.init(); pygame.quit(); print('pygame OK')"
	$(PYTHON) -c "import evdev; print('evdev OK')" 2>/dev/null \
	  || echo "[WARN] evdev not available — physical input disabled (normal on macOS/WSL)"

run:
	FLINT_TARGET=emulator FLINT_MOCK_HAL=1 $(PYTHON) -m flint

run-real:
	FLINT_TARGET=cardputer $(PYTHON) -m flint

test:
	FLINT_MOCK_HAL=1 $(PYTEST) tests/ -v

lint:
	$(RUFF) check . && $(MYPY) flint/ tools/

deploy:
	@test -n "$(HOST)" || { echo "[ERROR] Usage: make deploy HOST=pi@<ip>"; exit 1; }
	rsync -avz --exclude='.venv' --exclude='__pycache__' --exclude='.git' \
	  . $(HOST):/usr/share/flint/
	ssh $(HOST) "cd /usr/share/flint && pip3 install -e . && systemctl restart flint || true"

clean:
	rm -rf $(VENV) __pycache__ .pytest_cache .mypy_cache
	find . -name '__pycache__' -exec rm -rf {} + 2>/dev/null || true
	find . -name '*.pyc' -delete 2>/dev/null || true

DEB_VERSION ?= $(shell python3 -c "import tomllib; print(tomllib.load(open('pyproject.toml','rb'))['project']['version'])")

release:
	@test -n "$(VERSION)" || { echo "[ERROR] Usage: make release VERSION=1.2.3"; exit 1; }
	@echo "Bumping version to $(VERSION)..."
	sed -i 's/^version = ".*"/version = "$(VERSION)"/' pyproject.toml
	git add pyproject.toml
	git commit -m "chore(release): bump version to $(VERSION)"
	git tag v$(VERSION)
	@echo "Tagged v$(VERSION). Push with: git push origin main v$(VERSION)"

deb:
	rm -rf dist/deb
	mkdir -p dist/deb/flint_$(DEB_VERSION)_all/DEBIAN
	mkdir -p dist/deb/flint_$(DEB_VERSION)_all/opt/flint
	mkdir -p dist/deb/flint_$(DEB_VERSION)_all/usr/local/bin
	cp -r flint tools pyproject.toml flint.desktop \
	    dist/deb/flint_$(DEB_VERSION)_all/opt/flint/
	sed "s/__VERSION__/$(DEB_VERSION)/" packaging/control.in \
	    > dist/deb/flint_$(DEB_VERSION)_all/DEBIAN/control
	cp packaging/postinst packaging/postrm \
	    dist/deb/flint_$(DEB_VERSION)_all/DEBIAN/
	chmod 755 dist/deb/flint_$(DEB_VERSION)_all/DEBIAN/postinst \
	          dist/deb/flint_$(DEB_VERSION)_all/DEBIAN/postrm
	cp packaging/flint.wrapper \
	    dist/deb/flint_$(DEB_VERSION)_all/usr/local/bin/flint
	chmod 755 dist/deb/flint_$(DEB_VERSION)_all/usr/local/bin/flint
	mkdir -p dist
	dpkg-deb --build dist/deb/flint_$(DEB_VERSION)_all \
	    dist/flint_$(DEB_VERSION)_all.deb
	@echo "Built: dist/flint_$(DEB_VERSION)_all.deb"
