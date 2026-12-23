# TODO: Project Tasks

## Completed Foundation & Integration

### License & Governance
- [x] **AGPL v3 License** (`LICENSE`, `README.md`, `CONTRIBUTING.md`, `setup.py`, and SPDX headers across `backend/`)

### Pipeline Components (`backend/pipeline/`)
- [x] **RSS/API ingestion (`ingestion.py`)**: `requests` + `feedparser` + BeautifulSoup HTML cleaning, `robots.txt` check, per-source rate limiting, UTC normalization, and JSON Redis article caching
- [x] **Topic comparison (`comparison.py`)**: SentenceTransformer support with TF-IDF fallback, clamped cosine-distance DBSCAN clustering, centroid topic selection, perspective comparison, and coverage-gap analysis
- [x] **Summarization (`summarization.py`)**: OpenAI v1+ & Anthropic clients, deterministic cited fallback when no LLM key is configured, citation extraction, and verbatim-copy validation
- [x] **Bias detection (`bias_detection.py`)**: Loaded language, weak attribution, framing mismatch, omission heuristics, group-level diversity/bias metrics, and transparency reporting
- [x] **Pipeline runner (`run.py`)**: Database persistence (`Summary`, `SourceArticle`, `BiasIndicatorRecord`, `PipelineRun`) and public JSON export

### Configuration (`backend/config/`)
- [x] Real multi-perspective RSS feeds in `sources.yaml`
- [x] SQLite dev default / PostgreSQL production connection via `DATABASE_URL`

### Backend API & Frontend
- [x] **FastAPI endpoints (`backend/api/server.py`)**: Database-backed `/summaries`, `/summaries/{id}`, `/sources`, `/transparency`, `/about`, and `/health`
- [x] **React 18 UI (`frontend/`)**: Aligned with backend endpoints and schemas (`SummaryList`, `SummaryDetail`, `SourceList`, `BiasIndicators`, `Transparency`, `About`)

### Testing & Infrastructure
- [x] Unit & end-to-end integration tests (`tests/`)
- [x] Frontend test & production build (`frontend/`)
- [x] Backend & frontend Dockerfiles, `docker-compose.yml`, and GitHub Actions CI (`ci.yml`)

---

## Remaining / Future Roadmap

- [ ] Add Alembic database migrations for zero-downtime PostgreSQL schema upgrades
- [ ] Expand `bias_indicators.yaml` rules and evaluate precision/recall on live feeds
- [ ] Add optional Celery beat worker configuration for scheduled production ingestion
- [ ] Add Prometheus `/metrics` endpoint and Grafana dashboard definitions
- [ ] Multi-language support and historical archive search
