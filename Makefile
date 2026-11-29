.PHONY: eval test smoke

eval:
	python -m eval

test:
	python -m pytest -q

smoke:
	python scripts/smoke.py
