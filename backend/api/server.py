# Copyright (C) 2026 Talk-Less Contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# This file is part of Talk-Less.
#
# Talk-Less is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# Talk-Less is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with Talk-Less. If not, see <https://www.gnu.org/licenses/>.

"""
FastAPI Application for Talk-Less

This module provides the read-only REST API for serving news summaries.
No user tracking, no personalization, no authentication.
"""

import logging
import os
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any, List

from fastapi import Depends, FastAPI, HTTPException, Query, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import func, text
from sqlalchemy.orm import Session, selectinload

from ..config_loader import load_configs
from .database import get_db, init_db
from .models import BiasIndicatorRecord, PipelineRun, SourceArticle, Summary, _iso_utc

logger = logging.getLogger(__name__)

SOURCE_SELECTION_CRITERIA = [
    "Editorial transparency",
    "Fact-checking track record",
    "Diverse perspectives",
    "Consistent publication",
    "RSS/API availability",
]


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Initialize database schema on startup."""
    init_db()
    yield


app = FastAPI(
    title="Talk-Less API",
    description="Open-source, public-good news platform API",
    version="0.1.0",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["GET"],
    allow_headers=["*"],
)


@app.get("/")
async def root():
    """Root endpoint - provides API information."""
    return {
        "name": "Talk-Less API",
        "version": "0.1.0",
        "description": "Open-source, public-good news platform",
        "principles": [
            "No ads, no tracking, no personalization",
            "No editorial override - fully rule-based",
            "Bias made visible, not hidden",
            "All summaries cite sources",
            "Fully open source (AGPL v3)",
        ],
        "endpoints": {
            "/": "API information",
            "/summaries": "Get recent news summaries",
            "/summaries/{id}": "Get specific summary",
            "/sources": "List configured news sources",
            "/transparency": "System transparency data",
            "/about": "About the platform",
            "/health": "Service health check",
        },
        "documentation": "/docs",
    }


@app.get("/summaries")
async def get_summaries(
    response: Response,
    limit: int = Query(
        default=20, ge=1, le=100, description="Number of summaries to return"
    ),
    offset: int = Query(default=0, ge=0, description="Offset for pagination"),
    db: Session = Depends(get_db),
):
    """
    Get recent news summaries.

    No personalization - everyone sees the same content.
    """
    logger.info(f"GET /summaries - limit={limit}, offset={offset}")
    response.headers["Cache-Control"] = "public, max-age=60"

    total = db.query(func.count(Summary.id)).scalar() or 0
    summaries = (
        db.query(Summary)
        .options(
            selectinload(Summary.source_articles),
            selectinload(Summary.bias_indicators),
        )
        .order_by(Summary.created_at.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )

    return {
        "summaries": [summary.to_dict() for summary in summaries],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@app.get("/summaries/{summary_id}")
async def get_summary(
    summary_id: str,
    response: Response,
    db: Session = Depends(get_db),
):
    """Get a specific summary by ID."""
    logger.info(f"GET /summaries/{summary_id}")
    response.headers["Cache-Control"] = "public, max-age=300"

    summary = (
        db.query(Summary)
        .options(
            selectinload(Summary.source_articles),
            selectinload(Summary.bias_indicators),
        )
        .filter(Summary.id == summary_id)
        .first()
    )
    if not summary:
        raise HTTPException(
            status_code=404,
            detail=f"Summary '{summary_id}' not found",
        )

    return summary.to_dict()


@app.get("/sources")
async def get_sources(
    response: Response,
    db: Session = Depends(get_db),
):
    """List all configured news sources with runtime fetch stats."""
    logger.info("GET /sources")
    response.headers["Cache-Control"] = "public, max-age=300"

    configs = load_configs()
    sources_cfg = configs.get("sources", {})
    configured_sources = sources_cfg.get("sources", [])
    selection_rules = sources_cfg.get("selection_rules", {})

    stats_rows: List[Any] = (
        db.query(
            SourceArticle.source_name,
            func.count(SourceArticle.id).label("article_count"),
            func.max(SourceArticle.fetched_at).label("last_fetch"),
        )
        .group_by(SourceArticle.source_name)
        .all()
    )
    stats_by_name = {
        row.source_name: {
            "article_count": row.article_count,
            "last_fetch": _iso_utc(row.last_fetch),
        }
        for row in stats_rows
    }

    enriched_sources = []
    for src in configured_sources:
        if not isinstance(src, dict):
            continue
        name = src.get("name", "Unknown")
        runtime = stats_by_name.get(name, {"article_count": 0, "last_fetch": None})
        enriched_sources.append(
            {
                "name": name,
                "url": src.get("url"),
                "type": src.get("type", "rss"),
                "documented_lean": src.get("documented_lean"),
                "rationale": src.get("rationale"),
                "fact_check_rating": src.get("fact_check_rating"),
                "added_date": src.get("added_date"),
                "article_count": runtime["article_count"],
                "last_fetch": runtime["last_fetch"],
            }
        )

    return {
        "sources": enriched_sources,
        "selection_rules": selection_rules,
        "selection_criteria": SOURCE_SELECTION_CRITERIA,
    }


@app.get("/transparency")
async def get_transparency(
    response: Response,
    db: Session = Depends(get_db),
):
    """Get aggregated transparency and pipeline audit data."""
    logger.info("GET /transparency")
    response.headers["Cache-Control"] = "public, max-age=60"

    configs = load_configs()
    latest_run = (
        db.query(PipelineRun)
        .order_by(PipelineRun.started_at.desc(), PipelineRun.id.desc())
        .first()
    )
    recent_runs = (
        db.query(PipelineRun)
        .order_by(PipelineRun.started_at.desc(), PipelineRun.id.desc())
        .limit(5)
        .all()
    )

    total_summaries = db.query(func.count(Summary.id)).scalar() or 0
    total_articles = db.query(func.count(SourceArticle.id)).scalar() or 0
    total_indicators = db.query(func.count(BiasIndicatorRecord.id)).scalar() or 0
    total_runs = db.query(func.count(PipelineRun.id)).scalar() or 0

    pipeline_cfg = configs.get("pipeline", {})
    bias_rules = configs.get("bias_indicators", {})
    sources_list = configs.get("sources", {}).get("sources", [])

    return {
        "pipeline_stats": {
            "last_run": (
                _iso_utc(latest_run.completed_at or latest_run.started_at)
                if latest_run
                else None
            ),
            "last_status": latest_run.status if latest_run else None,
            "articles_fetched": latest_run.articles_fetched if latest_run else 0,
            "articles_grouped": latest_run.articles_grouped if latest_run else 0,
            "summaries_generated": latest_run.summaries_generated if latest_run else 0,
            "bias_indicators_detected": (
                latest_run.bias_indicators_found if latest_run else 0
            ),
        },
        "totals": {
            "summaries": total_summaries,
            "source_articles": total_articles,
            "bias_indicators": total_indicators,
            "pipeline_runs": total_runs,
        },
        "recent_runs": [run.to_dict() for run in recent_runs],
        "configuration": {
            "configured_sources": len(sources_list),
            "summarization_model": pipeline_cfg.get("summarization", {}).get(
                "model", "gpt-4"
            ),
            "similarity_threshold": pipeline_cfg.get("comparison", {}).get(
                "similarity_threshold", 0.7
            ),
            "loaded_word_rules": len(bias_rules.get("loaded_words", [])),
            "attribution_rules": len(bias_rules.get("attribution_issues", [])),
        },
        "system_info": {
            "version": "0.1.0",
            "license": "AGPL v3",
            "source_code": "https://github.com/UnaverageDeveloper/Talk-Less",
        },
        "principles": {
            "no_tracking": True,
            "no_personalization": True,
            "no_monetization": True,
            "open_source": True,
        },
    }


@app.get("/about")
async def get_about():
    """Get information about the Talk-Less platform."""
    logger.info("GET /about")

    return {
        "name": "Talk-Less",
        "tagline": "An open-source, public-good news platform that makes bias visible, not hidden",
        "philosophy": {
            "transparency": "Not just open source code, but open decision-making",
            "bias_handling": "Bias is documented and visible, not eliminated",
            "source_grounding": "All summaries cite original sources",
            "no_tracking": "No accounts, no cookies, no personalization",
            "no_monetization": "No ads, subscriptions, or premium features",
            "no_editorial_override": "Fully automated, rule-based system",
        },
        "documentation": {
            "readme": "https://github.com/UnaverageDeveloper/Talk-Less/blob/main/README.md",
            "architecture": "https://github.com/UnaverageDeveloper/Talk-Less/blob/main/ARCHITECTURE.md",
            "bias_handling": "https://github.com/UnaverageDeveloper/Talk-Less/blob/main/BIAS_HANDLING.md",
            "contributing": "https://github.com/UnaverageDeveloper/Talk-Less/blob/main/CONTRIBUTING.md",
        },
        "license": "AGPL v3",
        "repository": "https://github.com/UnaverageDeveloper/Talk-Less",
    }


@app.get("/health")
async def health_check(db: Session = Depends(get_db)):
    """Health check endpoint verifying database readiness."""
    db.execute(text("SELECT 1"))
    return {
        "status": "healthy",
        "database": "connected",
        "timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
    }


@app.exception_handler(404)
async def not_found_handler(_request, exc):
    return JSONResponse(
        status_code=404,
        content={
            "error": "Not found",
            "detail": (
                str(exc.detail) if hasattr(exc, "detail") else "Resource not found"
            ),
            "message": (
                str(exc.detail) if hasattr(exc, "detail") else "Resource not found"
            ),
        },
    )


@app.exception_handler(500)
async def internal_error_handler(_request, exc):
    logger.error(f"Internal server error: {exc}")
    return JSONResponse(
        status_code=500,
        content={
            "error": "Internal server error",
            "message": "An error occurred processing your request",
        },
    )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        app,
        host=os.getenv("API_HOST", "127.0.0.1"),
        port=int(os.getenv("API_PORT", "8000")),
    )
