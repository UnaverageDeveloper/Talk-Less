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
Database Models for Talk-Less

This module defines SQLAlchemy models for storing summaries and related data.
"""

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import JSON, Column, DateTime, ForeignKey, Integer, String, Table, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    """Declarative base for Talk-Less ORM models."""


def _utc_now() -> datetime:
    """Return naive UTC datetime for SQLAlchemy DateTime columns."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _iso_utc(dt: Optional[datetime]) -> Optional[str]:
    """Format a datetime as ISO-8601 UTC string."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.isoformat() + "Z"
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


summary_sources = Table(
    "summary_sources",
    Base.metadata,
    Column("summary_id", String(32), ForeignKey("summaries.id"), primary_key=True),
    Column(
        "source_article_id",
        String(32),
        ForeignKey("source_articles.id"),
        primary_key=True,
    ),
)


class Summary(Base):
    """Represents a generated news summary."""

    __tablename__ = "summaries"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    topic: Mapped[str] = mapped_column(String(500), nullable=False, index=True)
    summary_text: Mapped[str] = mapped_column(Text, nullable=False)
    perspectives: Mapped[Optional[List[Dict[str, Any]]]] = mapped_column(
        JSON, nullable=True
    )
    bias_summary: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON, nullable=True)
    confidence: Mapped[str] = mapped_column(String(20), default="medium")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utc_now, index=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=_utc_now, onupdate=_utc_now
    )

    source_articles: Mapped[List["SourceArticle"]] = relationship(
        "SourceArticle",
        secondary=summary_sources,
        back_populates="summaries",
    )
    bias_indicators: Mapped[List["BiasIndicatorRecord"]] = relationship(
        "BiasIndicatorRecord",
        back_populates="summary",
        cascade="all, delete-orphan",
    )

    def __repr__(self) -> str:
        return f"<Summary(id={self.id}, topic={self.topic[:50]})>"

    def _derive_bias_summary(self) -> Dict[str, Any]:
        """Compute bias_summary when not precomputed."""
        if isinstance(self.bias_summary, dict):
            return self.bias_summary

        loaded = sum(
            1 for bi in self.bias_indicators if bi.indicator_type == "loaded_language"
        )
        unsupported = sum(
            1
            for bi in self.bias_indicators
            if bi.indicator_type in ("attribution_issue", "omission_flag")
        )
        framing = sum(
            1 for bi in self.bias_indicators if bi.indicator_type == "framing_issue"
        )

        perspective_balance: Dict[str, int] = {}
        for item in self.perspectives or []:
            if isinstance(item, dict):
                label = item.get("documented_lean") or item.get("source")
                if label:
                    perspective_balance[label] = perspective_balance.get(
                        label, 0
                    ) + item.get("article_count", 1)

        num_articles = len(self.source_articles)
        distinct_sources = len({a.source_name for a in self.source_articles})
        diversity = (
            round(min(1.0, distinct_sources / max(num_articles, 2)), 2)
            if num_articles
            else 0.0
        )

        flags = []
        if distinct_sources < 2 and num_articles > 0:
            flags.append("Single-source coverage")
        if loaded > 0:
            flags.append(f"{loaded} loaded language indicator(s) detected")
        if unsupported > 0:
            flags.append(f"{unsupported} attribution/context flag(s) detected")
        if framing > 0:
            flags.append(f"{framing} headline framing flag(s) detected")

        return {
            "loaded_language_count": loaded,
            "unsupported_claims_count": unsupported,
            "framing_issues_count": framing,
            "source_diversity_score": diversity,
            "perspective_balance": perspective_balance,
            "flags": flags,
        }

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for API responses."""
        return {
            "id": self.id,
            "topic": self.topic,
            "summary": self.summary_text,
            "perspectives": self.perspectives or [],
            "confidence": self.confidence,
            "created_at": _iso_utc(self.created_at),
            "sources_count": len(self.source_articles),
            "source_articles": [article.to_dict() for article in self.source_articles],
            "bias_indicators": [bi.to_dict() for bi in self.bias_indicators],
            "bias_summary": self._derive_bias_summary(),
        }


class SourceArticle(Base):
    """Represents a source article used in summaries."""

    __tablename__ = "source_articles"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    title: Mapped[str] = mapped_column(String(1000), nullable=False)
    url: Mapped[str] = mapped_column(
        String(2000), nullable=False, unique=True, index=True
    )
    source_name: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    author: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    published_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime, default=_utc_now)
    content: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    summaries: Mapped[List["Summary"]] = relationship(
        "Summary",
        secondary=summary_sources,
        back_populates="source_articles",
    )

    def __repr__(self) -> str:
        return f"<SourceArticle(id={self.id}, title={self.title[:50]})>"

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for API responses."""
        return {
            "id": self.id,
            "title": self.title,
            "url": self.url,
            "source": self.source_name,
            "author": self.author,
            "published_at": _iso_utc(self.published_at),
        }


class BiasIndicatorRecord(Base):
    """Represents a detected bias indicator in a summary or article."""

    __tablename__ = "bias_indicators"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    summary_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("summaries.id"), nullable=False
    )
    indicator_type: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    confidence: Mapped[str] = mapped_column(String(20), nullable=False)
    examples: Mapped[Optional[List[str]]] = mapped_column(JSON, nullable=True)
    category: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    rationale: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    detected_at: Mapped[datetime] = mapped_column(DateTime, default=_utc_now)

    summary: Mapped["Summary"] = relationship(
        "Summary", back_populates="bias_indicators"
    )

    def __repr__(self) -> str:
        return (
            f"<BiasIndicator(type={self.indicator_type}, confidence={self.confidence})>"
        )

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for API responses."""
        result: Dict[str, Any] = {
            "type": self.indicator_type,
            "description": self.description,
            "confidence": self.confidence,
            "examples": self.examples or [],
            "detected_at": _iso_utc(self.detected_at),
        }
        if self.category:
            result["category"] = self.category
        if self.rationale:
            result["rationale"] = self.rationale
        return result


class PipelineRun(Base):
    """Represents a pipeline execution for transparency/audit purposes."""

    __tablename__ = "pipeline_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    started_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=_utc_now
    )
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    articles_fetched: Mapped[int] = mapped_column(Integer, default=0)
    articles_grouped: Mapped[int] = mapped_column(Integer, default=0)
    summaries_generated: Mapped[int] = mapped_column(Integer, default=0)
    bias_indicators_found: Mapped[int] = mapped_column(Integer, default=0)
    errors: Mapped[Optional[List[str]]] = mapped_column(JSON, nullable=True)
    config_version: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)

    def __repr__(self) -> str:
        return (
            f"<PipelineRun(id={self.id}, status={self.status}, "
            f"started={self.started_at})>"
        )

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for API responses."""
        return {
            "id": self.id,
            "started_at": _iso_utc(self.started_at),
            "completed_at": _iso_utc(self.completed_at),
            "status": self.status,
            "stats": {
                "articles_fetched": self.articles_fetched,
                "articles_grouped": self.articles_grouped,
                "summaries_generated": self.summaries_generated,
                "bias_indicators_found": self.bias_indicators_found,
            },
            "errors": self.errors or [],
        }
