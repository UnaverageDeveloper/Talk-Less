# TODO: Project Tasks

## Completed Foundation, Integration & Wave 2

### License & Governance
- [x] **AGPL v3 License** (`LICENSE`, `README.md`, `CONTRIBUTING.md`, `setup.py`, and SPDX headers across `backend/`)

### Pipeline Components (`backend/pipeline/`)
- [x] **RSS/API ingestion (`ingestion.py`)**: `requests` + `feedparser` + BeautifulSoup HTML cleaning, `robots.txt` check, per-source rate limiting, UTC normalization, and JSON Redis article caching
- [x] **Topic comparison (`comparison.py`)**: Complete-linkage `AgglomerativeClustering` default (`tfidf_similarity_threshold: 0.20`, optional `average` linkage or legacy `dbscan`), deterministic ordering & centroid capping, optional `SentenceTransformer` embeddings (`requirements-ml.txt`) with TF-IDF fallback, perspective comparison, and coverage-gap analysis
- [x] **Summarization (`summarization.py`)**: OpenAI v1+, Anthropic, and optional local Ollama (`ollama/<name>` via `OLLAMA_BASE_URL`, `/api/chat` with explicit timeout) clients; deterministic cited extractive fallback; citation extraction; and verbatim-copy validation
- [x] **Bias detection (`bias_detection.py`)**: Expanded `bias_indicators.yaml` v`0.2.0` (`117` loaded words, `46` attribution, `7` framing, `4` omission) with word-boundary matching, literal-use exclusions, executable framing and omission heuristics, group-level diversity/bias metrics, and transparency reporting
- [x] **Pipeline runner (`run.py`)**: Database persistence (`Summary`, `SourceArticle`, `BiasIndicatorRecord`, `PipelineRun`) and public JSON export

### Configuration (`backend/config/`)
- [x] 8 real multi-perspective RSS feeds in `sources.yaml`
- [x] SQLite dev default (`sqlite:///./talkless.db`) / PostgreSQL production connection via `DATABASE_URL`
- [x] Document optional env vars (`OLLAMA_BASE_URL`, `CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND`, `PIPELINE_INTERVAL_MINUTES`, `VITE_API_URL`) in `.env.example`

### Database, Scheduling & Backend API
- [x] **Alembic migrations (`alembic.ini`, `alembic/`)**: Initial schema revision (`0001_initial_schema`) honoring `DATABASE_URL` for SQLite and PostgreSQL
- [x] **Celery + Celery Beat (`backend/celery_app.py`)**: Periodic pipeline task scheduling controlled by `PIPELINE_INTERVAL_MINUTES` (default `30`), wired into `docker-compose.yml` (`celery-worker` and `celery-beat` services)
- [x] **FastAPI endpoints (`backend/api/server.py`)**: Database-backed `/summaries`, `/summaries/{id}`, `/sources`, `/transparency`, `/about`, `/health`, and non-PII Prometheus `/metrics`

### Frontend (`frontend/`)
- [x] **React 18 + Vite migration**: Replaced `react-scripts` with Vite + Vitest + React Testing Library (`dist/`, `npm test`, `npm run dev`/`build`), upgraded to `node:22` and `react-router-dom` v7

### Testing & Infrastructure
- [x] Unit & end-to-end integration tests (`101` pytest tests, `21` Vitest tests)
- [x] Backend & frontend Dockerfiles, `docker-compose.yml` (`redis`, `postgres`, `api`, `celery-worker`, `celery-beat`, `frontend`), and GitHub Actions CI (`ci.yml`, 8/8 jobs passing on `main`, Wave 2 verified on `94667f5`)
- [x] Live RSS-to-API smoke test verified via `alembic upgrade head` -> `run_pipeline()` -> FastAPI endpoints & `/metrics`

---

## Remaining / Future Roadmap

- [ ] Verify live summarization output with real OpenAI, Anthropic, and local Ollama models
- [ ] Add Grafana dashboard definitions for the Prometheus `/metrics` endpoint
- [ ] Evaluate precision/recall of `bias_indicators.yaml` v`0.2.0` rules on labeled live-feed samples
- [ ] Multi-language ingestion, clustering, and bias rule support
- [ ] Historical archive search across stored summaries and source articles
