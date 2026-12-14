NAME    := mp-rig-display
VERSION := $(shell sed -n 's/^__version__ = "\(.*\)"/\1/p' rig_display/__init__.py)
PYTHON  ?= /usr/bin/python3

.PHONY: run test clean

run:
	$(PYTHON) -m rig_display

test:
	QT_QPA_PLATFORM=offscreen $(PYTHON) -m unittest discover -s tests -t . -v

clean:
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
