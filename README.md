# Talk-Less

**An open-source, public-good news platform that makes bias visible, not hidden.**

Talk-Less uses a fully rule-based AI pipeline to present multi-perspective, source-grounded news summaries. No ads. No tracking. No editorial override. Just transparent, auditable news summarization.

[![License: AGPL v3](https://img.shields.io/badge/License-AGPL%20v3-blue.svg)](https://www.gnu.org/licenses/agpl-3.0)
[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/downloads/)

## Core Principles

- **No monetization**: No ads, subscriptions, premium features, or sponsorships
- **No tracking**: No accounts, cookies, or personalization
- **No editorial override**: Fully automated, rule-based system
- **Open source**: AGPL v3 - inspect everything
- **Bias transparency**: Bias is documented and visible, not eliminated
- **Source grounding**: All summaries cite original sources
- **Auditable**: All decisions logged and reproducible

## What Makes Talk-Less Different?

### What We Don't Do
- ❌ Claim to be "unbiased" or "neutral"
- ❌ Rank stories by popularity or engagement
- ❌ Optimize for clicks, shares, or time-on-site
- ❌ Use proprietary algorithms or closed systems
- ❌ Track users or build profiles
- ❌ Monetize in any way

### What We Do
- ✅ Make our bias-handling rules transparent
- ✅ Present multiple perspectives when available
- ✅ Document detected bias in sources
- ✅ Link to original sources for verification
- ✅ Use transformative summaries (not republished content)
- ✅ Design for cost efficiency and portability
- ✅ Allow anyone to audit and reproduce our work

## How It Works

```
1. Fetch articles from configured news sources (rule-based selection)
2. Group articles covering the same story
3. Compare perspectives across sources
4. Generate transformative summaries with citations
5. Document detected bias patterns
6. Serve via simple API with aggressive caching
7. Display in minimal frontend with source links
```

**Everything is logged. Everything is auditable. Everything is open source.**

## Documentation

- **[ARCHITECTURE.md](ARCHITECTURE.md)** - System design and technical details
- **[BIAS_HANDLING.md](BIAS_HANDLING.md)** - How we handle bias (plain English)
- **[CONTRIBUTING.md](CONTRIBUTING.md)** - How to contribute (BDFL governance)
- **[LICENSE](LICENSE)** - AGPL v3 license

## Project Status

🚀 **Active Development** — End-to-end pipeline, Alembic migrations, FastAPI + Prometheus `/metrics`, Celery Beat scheduling, React 18 + Vite UI, and Docker Compose setup (8/8 GitHub Actions CI jobs passing on `main`).

Implemented components:
- Rule-based RSS/API ingestion (8 multi-perspective feeds in `backend/config/sources.yaml`) with rate limiting, `robots.txt` checks, and Redis caching
- Topic clustering using complete-linkage `AgglomerativeClustering` (`tfidf_similarity_threshold: 0.20`) with optional `SentenceTransformer` embeddings (`requirements-ml.txt`) and TF-IDF fallback
- Transformative LLM summarization (OpenAI, Anthropic, or local `ollama/<name>` via `OLLAMA_BASE_URL`) with deterministic cited extractive fallback
- Rule-based bias detection (`backend/config/bias_indicators.yaml` v`0.2.0`: `117` loaded words, `46` attribution, `7` framing, `4` omission) and transparency reporting
- Read-only FastAPI backend (`/summaries`, `/summaries/{id}`, `/sources`, `/transparency`, `/about`, `/health`, `/metrics`) backed by SQLAlchemy (SQLite / PostgreSQL) and Alembic migrations
- Celery + Celery Beat periodic pipeline scheduling (`PIPELINE_INTERVAL_MINUTES`, default `30`)
- React 18 frontend built with Vite (`dist/`, `react-router-dom` v7, `node:22`), tested with Vitest and React Testing Library

## Quick Start

```bash
# Clone repository
git clone https://github.com/UnaverageDeveloper/Talk-Less.git
cd Talk-Less

# Set up Python environment
python -m venv venv
source venv/bin/activate  # or `venv\Scripts\activate` on Windows

# Install backend dependencies
pip install -r requirements.txt
# Optional: install dense sentence-transformer embeddings
# pip install -r requirements-ml.txt

# Apply database migrations (SQLite default: sqlite:///./talkless.db)
alembic upgrade head

# Run pipeline (uses extractive cited fallback if no LLM key or Ollama model is configured)
python -m backend.pipeline.run

# Start API server (includes Prometheus /metrics)
python -m uvicorn backend.api.server:app --reload --host 0.0.0.0 --port 8000

# In another terminal, start React frontend (Node.js 22+)
cd frontend
npm install
npm run dev
```

## Technology Stack

- **Backend**: Python 3.11+, FastAPI, SQLAlchemy, Alembic, PostgreSQL / SQLite, Redis, Celery + Celery Beat, Prometheus (`prometheus-client`)
- **Pipeline**: Rule-based ingestion, complete-linkage agglomerative clustering (`scikit-learn` / optional `sentence-transformers`), and LLM summarization (OpenAI / Anthropic / local Ollama with deterministic fallback)
- **Frontend**: React 18, React Router 7, Vite, Vitest, React Testing Library, Node.js 22+
- **Infrastructure**: Docker, Docker Compose, GitHub Actions

## Project Structure

```
Talk-Less/
├── alembic/              # Database migration environment and revisions
├── alembic.ini           # Alembic configuration (reads DATABASE_URL)
├── backend/
│   ├── pipeline/         # News ingestion, clustering, bias detection, summarization
│   ├── api/              # FastAPI REST API, SQLAlchemy models, Prometheus /metrics
│   ├── config/           # YAML configs (sources, bias indicators, pipeline)
│   └── celery_app.py     # Celery worker and Beat periodic schedule
├── frontend/             # React 18 + Vite frontend application
├── tests/                # Pytest unit and integration test suite
├── ARCHITECTURE.md       # System design
├── BIAS_HANDLING.md      # Bias methodology
├── CONTRIBUTING.md       # Contribution guidelines
├── DEPLOYMENT.md         # Docker Compose and production deployment
├── PROJECT_STATUS.md     # Current implementation snapshot
├── QUICKSTART.md         # Developer onboarding guide
├── TODO.md               # Completed work and remaining roadmap
└── LICENSE               # AGPL v3
```

## Limitations

We are upfront about what we cannot do:

- **Not real-time**: Summaries update on schedule, not instantly
- **Not comprehensive**: Limited to configured sources
- **Not perfect**: Bias detection is rule-based and imperfect
- **Not personalized**: Everyone sees the same content
- **Not mobile-optimized**: Desktop-first design
- **Not monetizable**: By design, forever

See [BIAS_HANDLING.md](BIAS_HANDLING.md) for detailed discussion of limitations.

## Contributing

We welcome contributions that align with our core principles:

- Bug fixes and improvements
- New source adapters
- Better bias detection rules
- Documentation enhancements
- Security audits

See [CONTRIBUTING.md](CONTRIBUTING.md) for guidelines.

**Not welcome**: Monetization features, tracking, personalization, closed-source components.

## License

This project is licensed under the **GNU Affero General Public License v3.0** (AGPL-3.0).

This means:
- You can use, modify, and distribute this code
- You must share your modifications under AGPL v3
- If you run modified code on a server, you must provide source to users
- No proprietary forks allowed

See [LICENSE](LICENSE) for full terms.

## Why AGPL v3?

We use AGPL v3 (not GPL v3) because:
- Talk-Less is designed to run as a network service
- AGPL requires sharing modifications even if not distributed
- This prevents proprietary forks that hide changes
- It ensures the community benefits from all improvements

## Philosophy

> "The answer to bias is not to pretend it doesn't exist. The answer is to make it visible, constrained, and auditable."

We believe:
- **Transparency** over claims of neutrality
- **Process** over individual judgment
- **Verifiability** over trust
- **Public good** over profit
- **Simplicity** over sophistication

## Non-Goals

Things we explicitly will NOT do:
- Grow at all costs
- Optimize for engagement
- Compete with commercial news
- Build a recommendation engine
- Create user accounts or profiles
- Monetize in any form
- Use proprietary technology

## Roadmap

Phase 1: Foundation (Complete)
- ✅ Project structure, AGPL v3 licensing, and documentation
- ✅ Core pipeline implementation (ingestion, clustering, bias detection, summarization)
- ✅ 8-source RSS configuration (`backend/config/sources.yaml`)
- ✅ Rule-based bias detection (`bias_indicators.yaml` v`0.2.0`)

Phase 2: MVP & Operationalization (Complete)
- ✅ FastAPI backend, SQLAlchemy persistence, and Alembic migrations
- ✅ React 18 + Vite frontend with Vitest & React Testing Library tests
- ✅ Local Ollama summarization support alongside OpenAI/Anthropic and extractive fallback
- ✅ Celery + Celery Beat scheduling, Prometheus `/metrics`, Docker Compose, and green 8/8 CI

Phase 3: Refinement (Next)
- Live OpenAI/Anthropic/Ollama key verification
- Grafana dashboards for Prometheus `/metrics`
- Bias indicator precision/recall evaluation on live feeds
- Multi-language support and historical archive search

See [TODO.md](TODO.md) and [GitHub Projects](https://github.com/UnaverageDeveloper/Talk-Less/projects) for details.

## Contact

- **Issues**: [GitHub Issues](https://github.com/UnaverageDeveloper/Talk-Less/issues)
- **Security**: See [CONTRIBUTING.md](CONTRIBUTING.md#security)
- **Questions**: Open an issue with `question` label

## Acknowledgments

This project is built on the shoulders of:
- Free software movement
- Open source community
- Researchers studying media bias
- Anyone who values transparency over profit

## Inspiration

Talk-Less is inspired by:
- Wikipedia's neutral point of view policy (but we admit we can't achieve it)
- Ad-free platforms like Library Genesis and Sci-Hub
- Public broadcasting's mission (minus government funding)
- Academic transparency and reproducibility standards

## Status Badges

- 🚀 **Active Development**
- 📝 Documentation: Synced
- 🔧 Backend & Pipeline: Implemented (FastAPI + SQLAlchemy + Alembic + Celery + Prometheus)
- 🎨 Frontend: React 18 + Vite UI Implemented (`react-router-dom` v7, `node:22`)
- 🧪 Testing: `101` pytest tests, `21` Vitest tests passing
- ✅ CI/CD: 8/8 GitHub Actions jobs passing on `main` (Wave 2 verified on `94667f5`)

---

**Talk-Less: Because news should inform, not manipulate.**
