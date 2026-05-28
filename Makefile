VENV := .venv
PYTHON := $(VENV)/bin/python
PIP := $(VENV)/bin/pip
PYTEST := $(VENV)/bin/pytest
RUFF := $(VENV)/bin/ruff
MYPY := $(VENV)/bin/mypy

CZDEV := ../flint/vendor/CardputerZero-AppBuilder/target/release/czdev

.PHONY: setup run run-real test lint clean deploy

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

run-applaunch:
	@test -f $(CZDEV) || { \
	  echo "[ERROR] czdev not found."; \
	  echo "        Run: cd ../flint && make setup"; \
	  echo "        Or use 'make run' for development without APPLaunch."; \
	  exit 1; }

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
