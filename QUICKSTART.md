# Developer Quick Start Guide

This guide will help you get started with Talk-Less development.

## Prerequisites

- Python 3.11 or higher
- Node.js 22+ (for the Vite frontend)
- Git
- Optional: Redis (article caching / Celery broker) and Ollama (`ollama/<name>` local LLM)

## Initial Setup

### 1. Clone the Repository

```bash
git clone https://github.com/UnaverageDeveloper/Talk-Less.git
cd Talk-Less
```

### 2. Set Up Python Environment

```bash
# Create virtual environment
python3 -m venv venv

# Activate virtual environment
# On Linux/Mac:
source venv/bin/activate
# On Windows:
venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt
pip install -r requirements-dev.txt
# Optional: dense sentence-transformer embeddings
# pip install -r requirements-ml.txt
```

### 3. Understand the Project Structure

```
Talk-Less/
├── alembic/           # Database migrations (reads DATABASE_URL)
├── alembic.ini        # Alembic configuration
├── backend/
│   ├── pipeline/      # Ingestion, clustering, bias detection, summarization
│   ├── api/           # FastAPI REST API, SQLAlchemy models, Prometheus /metrics
│   ├── config/        # YAML configuration files
│   └── celery_app.py  # Celery worker and Beat periodic schedule
├── frontend/          # React 18 + Vite frontend (Vitest + RTL tests, builds to dist/)
└── tests/             # Pytest unit and integration test suite
```

### 4. Read the Documentation

Before coding, read:
1. [README.md](README.md) - Project overview and philosophy
2. [ARCHITECTURE.md](ARCHITECTURE.md) - System design
3. [BIAS_HANDLING.md](BIAS_HANDLING.md) - Bias methodology
4. [CONTRIBUTING.md](CONTRIBUTING.md) - Contribution guidelines

## Running the Platform Locally

```bash
# 1. Apply Alembic migrations (creates sqlite:///./talkless.db by default)
alembic upgrade head

# 2. Run the news pipeline (extractive fallback if no LLM key or Ollama model is set)
#    Optional: set OPENAI_API_KEY, ANTHROPIC_API_KEY, or OLLAMA_BASE_URL (default http://localhost:11434)
python -m backend.pipeline.run

# 3. Start the read-only API server (includes Prometheus /metrics)
python -m uvicorn backend.api.server:app --reload --host 0.0.0.0 --port 8000

# 4. Start the React + Vite frontend (in another terminal)
cd frontend
npm install
npm run dev   # or `npm start` (both run Vite; set VITE_API_URL to override http://localhost:8000)
```

## Development Workflow

### 1. Pick a Task

Check [TODO.md](TODO.md) for tasks to work on.

### 2. Create a Branch

```bash
git checkout -b feature/your-feature-name
```

### 3. Make Changes

- Write clean, documented code
- Follow existing code style
- Add type hints
- Keep functions small and focused

### 4. Test Your Changes

```bash
# Backend test suite (101 tests)
pytest tests/

# Backend formatting, linting, security, and type checks
black --check backend/ tests/ alembic/
isort --check-only backend/ tests/ alembic/
flake8 backend/ tests/ alembic/ --max-line-length=120 --extend-ignore=E203,W503
bandit -r backend/ -ll -q
mypy backend/ --ignore-missing-imports --follow-imports=silent

# Frontend tests (21 Vitest tests) and production build (dist/)
cd frontend
npm test
npm run build
```

### 5. Commit and Push

```bash
git add .
git commit -m "Description of your changes"
git push origin feature/your-feature-name
```

### 6. Open Pull Request

- Provide clear description
- Explain rationale
- Reference any related issues

## Configuration Files

All behavior is controlled by YAML files in `backend/config/`:

- **sources.yaml** - News sources and selection rules
- **bias_indicators.yaml** - Bias detection patterns
- **pipeline_config.yaml** - Pipeline settings

Changes to configuration files must include rationale.

## Key Principles to Remember

1. **No tracking or personalization** - Everyone sees the same content
2. **No monetization** - No ads, subscriptions, or paid features
3. **Transparency first** - All decisions must be auditable
4. **Source grounding** - All claims must cite sources
5. **Bias visibility** - Make bias visible, don't claim to eliminate it

## Current Implementation Status

✅ **Done:**
- Core pipeline (`ingestion.py`, `comparison.py`, `summarization.py`, `bias_detection.py`, `run.py`)
- 8 configured RSS sources, complete-linkage agglomerative clustering, `ollama/<name>` support, and `bias_indicators.yaml` v`0.2.0`
- FastAPI backend with `/metrics` (Prometheus), Alembic migrations, and Celery + Celery Beat scheduling
- React 18 + Vite frontend (`react-router-dom` v7, `node:22`) with Vitest + React Testing Library tests
- `101` pytest tests, `21` Vitest tests, Docker Compose, and 8/8 GitHub Actions CI jobs passing on `main` (Wave 2 verified on `94667f5`)

⏳ **Next (see [TODO.md](TODO.md)):**
- Live OpenAI/Anthropic/Ollama key verification
- Grafana dashboards for `/metrics`
- Bias precision/recall evaluation on live feeds
- Multi-language support and historical archive search

## Common Tasks

### Adding a News Source

1. Edit `backend/config/sources.yaml`
2. Add source with all required fields (`name`, `url`, `type`, `documented_lean`, `rationale`, `fact_check_rating`, `added_date`, `rate_limit`)
3. Include rationale for adding
4. Verify the RSS/API endpoint parses cleanly

### Adding a Bias Indicator

1. Edit `backend/config/bias_indicators.yaml`
2. Define pattern or keyword with `category` and `rationale` (plus `exclude_context` if literal uses could cause false positives)
3. Check for duplicates and test for false positives
4. Re-run `pytest tests/test_bias_rules.py`

### Running Celery Locally

With Redis running (matching `CELERY_BROKER_URL` / `REDIS_URL`):

```bash
celery -A backend.celery_app:celery_app worker --loglevel=info --concurrency=1
celery -A backend.celery_app:celery_app beat --loglevel=info
```

## Testing

The repository includes `101` pytest backend tests under `tests/` and `21` Vitest + React Testing Library tests under `frontend/src/`. Mock external HTTP/LLM calls, keep tests deterministic, and verify all checks in Step 4 pass before opening a PR.

## Getting Help

- Open an issue with the `question` label
- Tag with relevant component (pipeline, api, frontend)
- Be specific about what you need help with
- Review existing docs first

## Code Style

- **Python**: PEP 8, type hints, docstrings
- **YAML**: 2-space indentation, comments for rationale
- **Markdown**: Clear headings, code blocks for examples

## Security

- Never commit secrets or credentials
- Use environment variables for sensitive data
- Report security issues privately (see CONTRIBUTING.md)

## License

All contributions are AGPL v3 licensed. By contributing, you agree to this license.

## Questions?

If you're stuck or confused:
1. Re-read the relevant documentation
2. Check TODO.md for context
3. Look at existing code for patterns
4. Open an issue if still unclear

**Welcome to Talk-Less! Let's build something trustworthy.**
