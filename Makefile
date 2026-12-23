.PHONY: install lint format test demo fetch alberta results docs app smoke sample

install:
	pip install -e ".[dev,app]"

lint:
	ruff check src tests scripts streamlit_app.py
	ruff format --check src tests scripts streamlit_app.py

format:
	ruff format src tests scripts streamlit_app.py

test:
	python -m pytest

demo:
	econ demo

fetch:
	econ fetch --config configs/alberta.yaml

alberta:
	econ run --config configs/alberta.yaml

results:
	python scripts/results.py

sample:
	python scripts/make_sample.py --from outputs/alberta

docs:
	mkdocs build --strict

app:
	econ app --outputs outputs/alberta

smoke:
	python scripts/app_smoke.py
