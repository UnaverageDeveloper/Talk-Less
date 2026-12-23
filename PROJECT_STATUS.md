# Talk-Less Project Status

**Status**: Active Revival — Core Pipeline, Database, API, Frontend, and Tests Integrated  
**Last Updated**: 2026-12-23  

---

## Quick Status Overview

- **Foundation & Licensing (AGPL v3)**: Complete
- **Pipeline (`backend/pipeline/`)**: RSS/API ingestion with rate limiting & Redis caching, clustering (SentenceTransformers with TF-IDF fallback), LLM summarization with deterministic cited fallback, rule-based bias detection, and database persistence
- **Backend API (`backend/api/`)**: Read-only FastAPI endpoints (`/summaries`, `/summaries/{id}`, `/sources`, `/transparency`, `/about`, `/health`) wired to SQLAlchemy (`SQLite` local default / `PostgreSQL` via `DATABASE_URL`)
- **Frontend (`frontend/`)**: React 18 UI aligned with backend API contracts (`SummaryList`, `SummaryDetail`, `SourceList`, `BiasIndicators`, `Transparency`, `About`)
- **Testing (`tests/`)**: Unit and end-to-end integration tests covering pipeline, database persistence, and FastAPI endpoints
- **Deployment & CI**: Backend & Frontend Dockerfiles, `docker-compose.yml`, and GitHub Actions CI/CD workflow

---

## Core Principles Status

| Principle | Implementation | Notes |
|-----------|---------------|-------|
| No monetization | Verified | Zero monetization code |
| No tracking | Verified | No tracking, accounts, or cookies |
| No editorial override | Verified | Fully rule-based pipeline |
| Open source | Complete | AGPL-3.0-or-later |
| Bias transparency | Complete | Rule-based indicators & audit metrics exposed in API/UI |
| Source grounding | Complete | All summaries cite original sources |
| Auditability | Complete | `PipelineRun` DB table + structured logging |

---

## Contact & Links

- **Repository**: https://github.com/UnaverageDeveloper/Talk-Less
- **Issues**: https://github.com/UnaverageDeveloper/Talk-Less/issues
- **License**: AGPL v3 ([LICENSE](LICENSE))
