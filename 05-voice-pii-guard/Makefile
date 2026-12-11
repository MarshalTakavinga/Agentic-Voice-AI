.PHONY: install run test lint fmt security evals bench corpus sample demo-call docker

install:
	pip install -r requirements.lock && pip install -e ".[dev]"

# Optional: name detection and the Presidio comparison used by `make evals`.
install-extras:
	pip install -e ".[ner,baseline]" && pip install "$(SPACY_MODEL_URL)"

SPACY_MODEL_URL = https://github.com/explosion/spacy-models/releases/download/en_core_web_sm-3.8.0/en_core_web_sm-3.8.0-py3-none-any.whl

run:
	uvicorn piiguard.api:app --reload --port 8000

test:
	pytest --cov=piiguard --cov-report=term-missing --cov-fail-under=90

lint:
	ruff check . && ruff format --check .

fmt:
	ruff format . && ruff check --fix .

security:
	bandit -r piiguard -ll && pip-audit -r requirements.lock

evals:
	piiguard eval --gate

bench:
	piiguard bench

corpus:
	python scripts/generate_corpus.py

# Needs: pip install piper-tts scipy, and the voice from
# https://github.com/rhasspy/piper/releases/download/v0.0.2/voice-en-us-libritts-high.tar.gz
sample:
	python scripts/make_sample_call.py --voice $(VOICE)

demo-call:
	piiguard transcript data/samples/sample_call.json --audio data/samples/sample_call.wav --channel 1

docker:
	docker build -t voice-pii-guard:local .
