# Buddy monorepo top-level convenience targets.
# Each side installs independently — brain on the PC, body on the Jetson.

.PHONY: help install-brain install-body test demo-eyes run-brain-mock

help:
	@echo "Buddy — local AI desk companion"
	@echo ""
	@echo "  make install-brain    install buddy-brain (run on the PC / RTX 4090)"
	@echo "  make install-body     install buddy-body  (run on the Jetson)"
	@echo "  make test             run the pure-logic test suite"
	@echo "  make run-brain-mock   run the brain with no models (mock backends)"
	@echo "  make demo-eyes        cycle through all 10 eye states (needs a display)"

install-brain:
	$(MAKE) -C brain install

install-body:
	$(MAKE) -C body install

test:
	python3 -m pytest tests -q

run-brain-mock:
	$(MAKE) -C brain run-mock

demo-eyes:
	$(MAKE) -C body eyes
