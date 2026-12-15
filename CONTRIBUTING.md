# Contributing to EquiPilot AI

## How to contribute

1. Open an issue to discuss the change before writing code.
2. Fork the repo and create a branch from `main`.
3. Make your change, with tests.
4. Run the checks below.
5. Open a pull request against `main`.

## Development setup

```bash
git clone https://github.com/Aryan41211/Equipilot-AI.git
cd Equipilot-AI
python -m venv venv
venv\Scripts\activate   # Windows
source venv/bin/activate   # Linux/macOS
pip install -r requirements.txt
pip install -r requirements-dev.txt
cp .env.example .env
# Add OPENAI_API_KEY (required) and optionally NEWS_API_KEY
```

## Checks

```bash
# Lint
ruff check backend/ frontend/ tests/ --output-format=github
black --check backend/ frontend/ tests/

# Tests
pytest tests/ --verbose --tb=short --strict-markers --cov=backend

# Docker compose validation
docker compose config --quiet
```

## Commit style

Use Conventional Commits: `feat(area): description`, `fix(area): description`, `docs(area): description`, `chore(deps): description`.

## Before you submit

- No uncommitted `.env` files or API keys.
- All tests pass with mocked LLM and news API calls.
- No trading signals or buy/sell recommendations introduced — this project is informational only.