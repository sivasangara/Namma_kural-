.PHONY: install data network train test run api web

PYTHON ?= python
PIP ?= pip

install:
	$(PIP) install -r requirements.txt
	cd web && npm install

data:
	$(PYTHON) -m data.generate

network:
	$(PYTHON) -m data.network

train:
	$(PYTHON) -m model.train

test:
	$(PYTHON) -m pytest -v

api:
	$(PYTHON) -m uvicorn api.main:app --host 127.0.0.1 --port 8000

web:
	cd web && npm run dev

run:
	bash run.sh
