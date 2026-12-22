PYTHON ?= python3
VERSION ?= 1.1.0

.PHONY: test build dist clean

test:
	$(PYTHON) -m unittest discover -s tests -v

build:
	$(PYTHON) abl_bufswap.py build

dist: test
	./scripts/make-release.sh $(VERSION)

clean:
	rm -rf dist __pycache__ tests/__pycache__
