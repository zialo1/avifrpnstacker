PYTHON ?= $(or $(wildcard .venv/bin/python),python3)
PYTHONFLAGS ?= -B
UV ?= uv
UVFLAGS ?=
DISTDIR ?= dist

.PHONY: all check test dist
all:

check: all
	$(PYTHON) $(PYTHONFLAGS) -m unittest discover -v

test: check

dist:
	$(UV) build --sdist --python "$(PYTHON)" --out-dir "$(DISTDIR)" $(UVFLAGS)
