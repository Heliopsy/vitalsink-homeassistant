# Everything that CI runs, except hassfest and the HACS validation
check: lint test spec

lint:
    uv run ruff check .
    uv run ruff format --check .
    uv run mypy
    actionlint

test *args:
    uv run pytest -q {{ args }}

spec:
    OPENSPEC_TELEMETRY=0 openspec validate --all --strict --no-interactive
    python3 scripts/spec-coverage.py

# A real Home Assistant against a real vitalsink, in Podman. Takes about 8 minutes.
e2e:
    e2e/run.sh
