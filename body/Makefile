# buddy-body (Jetson side). Usage: make -C body install
PY ?= python3
VENV ?= .venv
PIP := $(VENV)/bin/pip
PYTHON := $(CURDIR)/$(VENV)/bin/python

.PHONY: install run eyes harness gpio test clean

install: $(VENV)/bin/activate
	$(PIP) install --upgrade pip
	$(PIP) install -r requirements.txt
	@echo "body installed. On the Jetson also run: make -C body gpio"

$(VENV)/bin/activate:
	$(PY) -m venv $(VENV) --system-site-packages

gpio:
	$(PIP) install Jetson.GPIO

run:
	cd .. && $(PYTHON) body/main.py

# Phase-3 standalone eye demo (cycles all states).
eyes:
	cd .. && $(PYTHON) body/eyes.py --demo

# Phase-3 acceptance harness (TCP + keyboard control).
harness:
	cd .. && $(PYTHON) body/tools/eye_test_harness.py

test:
	cd .. && $(PYTHON) -m pytest tests -q

clean:
	rm -rf $(VENV) __pycache__
