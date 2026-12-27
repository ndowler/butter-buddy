# buddy-brain (PC side). Usage: make -C brain install
PY ?= python3
VENV ?= .venv
PIP := $(VENV)/bin/pip
PYTHON := $(CURDIR)/$(VENV)/bin/python

.PHONY: install models run run-mock test clean

install: $(VENV)/bin/activate
	$(PIP) install --upgrade pip
	$(PIP) install -r requirements.txt
	@echo "brain installed. Pull the LLM with: make -C brain models"

$(VENV)/bin/activate:
	$(PY) -m venv $(VENV)

models:
	ollama pull qwen3:14b-q8_0 || echo "install Ollama first: https://ollama.com"

run:
	cd .. && $(PYTHON) -m brain.server

# Run the whole pipeline with no GPU / no models loaded.
run-mock:
	cd .. && BUDDY_STT_BACKEND=mock BUDDY_LLM_BACKEND=mock BUDDY_TTS_BACKEND=mock \
		$(PYTHON) -m brain.server

test:
	cd .. && $(PYTHON) -m pytest tests -q

clean:
	rm -rf $(VENV) __pycache__
