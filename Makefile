.PHONY: eval test

eval:
	python -m eval

test:
	python -m pytest -q
