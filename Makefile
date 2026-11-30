.PHONY: help hygiene lint test experiments receipts evidence verify docker-build docker-verify clean

PYTHON ?= python3
PYTHONPATH := src

help:
	@echo "Targets: hygiene, lint, test, experiments, receipts, evidence, verify, docker-verify, clean"

hygiene:
	$(PYTHON) tools/check_repo_hygiene.py

lint:
	PYTHONPATH=$(PYTHONPATH) $(PYTHON) tools/check_lint.py

test:
	PYTHONPATH=$(PYTHONPATH) $(PYTHON) tools/run_tests.py

experiments:
	PYTHONPATH=$(PYTHONPATH) $(PYTHON) experiments/run_all.py

receipts:
	PYTHONPATH=$(PYTHONPATH) $(PYTHON) tools/collect_metrics.py --skip-tests
	PYTHONPATH=$(PYTHONPATH) $(PYTHON) tools/check_numbers.py

evidence:
	PYTHONPATH=$(PYTHONPATH) $(PYTHON) tools/render_diagrams.py
	PYTHONPATH=$(PYTHONPATH) $(PYTHON) tools/build_explorer.py

verify: hygiene lint test receipts

docker-build:
	docker build -t supply-ledger-reconciler:latest .

docker-verify: docker-build
	docker run --rm supply-ledger-reconciler:latest verify

clean:
	rm -rf .pytest_cache .ruff_cache coverage.json coverage.xml junit.xml build dist src/*.egg-info
	find . -name "__pycache__" -type d -exec rm -rf {} +
