# Talk-Less Project Status

**Status**: Active Development — Wave 2 Integrated on `main` (`94667f5`), Wave 3 Polish In Progress  
**Last Updated**: 2026-12-24  

---

## Quick Status Overview

- **Foundation & Licensing (AGPL v3)**: Complete (SPDX headers verified across backend modules)
- **Pipeline (`backend/pipeline/`)**:
  - RSS/API ingestion across 8 configured multi-perspective sources (`backend/config/sources.yaml`) with rate limiting, `robots.txt` checks, and Redis caching
  - Complete-linkage `AgglomerativeClustering` default (`tfidf_similarity_threshold: 0.20`) with deterministic centroid capping, optional `SentenceTransformer` embeddings (`requirements-ml.txt`), and TF-IDF fallback
  - LLM summarization supporting OpenAI, Anthropic, and optional local `ollama/<name>` (`OLLAMA_BASE_URL`), plus deterministic cited extractive fallback
  - Bias detection (`backend/config/bias_indicators.yaml` v`0.2.0`: `117` loaded words, `46` attribution, `7` framing, `4` omission) with executable framing and omission heuristics
- **Database, Scheduling & Observability**:
  - SQLAlchemy (`SQLite` local default / `PostgreSQL` via `DATABASE_URL`) with Alembic migrations (`alembic upgrade head`)
  - Celery + Celery Beat periodic scheduling (`backend/celery_app.py`, `PIPELINE_INTERVAL_MINUTES`, default `30`)
  - Non-PII Prometheus `/metrics` endpoint alongside `/summaries`, `/summaries/{id}`, `/sources`, `/transparency`, `/about`, and `/health`
- **Frontend (`frontend/`)**: React 18 UI migrated to Vite + Vitest + React Testing Library (`dist/`, `node:22`, `react-router-dom` v7) covering `SummaryList`, `SummaryDetail`, `SourceList`, `BiasIndicators`, `Transparency`, and `About`
- **Testing & CI**: `99` pytest tests, `21` Vitest tests, static checks (`black`, `isort`, `flake8`, `bandit`, `mypy`), live RSS-to-API smoke test, and **8/8** GitHub Actions jobs passing on `main` (`94667f5`)
- **Deployment**: Backend & Frontend Dockerfiles and `docker-compose.yml` (`redis`, `postgres`, `api`, `celery-worker`, `celery-beat`, `frontend`)

---

## Core Principles Status

| Principle | Implementation | Notes |
|-----------|---------------|-------|
| No monetization | Verified | Zero monetization code |
| No tracking | Verified | No tracking, accounts, cookies, or PII labels in `/metrics` |
| No editorial override | Verified | Fully rule-based pipeline |
| Open source | Complete | AGPL-3.0-or-later |
| Bias transparency | Complete | `bias_indicators.yaml` v`0.2.0` rules & audit metrics exposed in API/UI |
| Source grounding | Complete | All summaries cite original sources |
| Auditability | Complete | `PipelineRun` DB table, `/transparency`, `/metrics`, and structured logging |

---

## Contact & Links

- **Repository**: https://github.com/UnaverageDeveloper/Talk-Less
- **Issues**: https://github.com/UnaverageDeveloper/Talk-Less/issues
- **License**: AGPL v3 ([LICENSE](LICENSE))
