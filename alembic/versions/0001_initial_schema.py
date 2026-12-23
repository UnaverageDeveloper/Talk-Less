# Copyright (C) 2026 Talk-Less Contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Initial database schema matching backend.api.models.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-23 00:00:00.000000
"""

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0001_initial_schema"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create initial Talk-Less database tables and indexes."""
    op.create_table(
        "summaries",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("topic", sa.String(length=500), nullable=False),
        sa.Column("summary_text", sa.Text(), nullable=False),
        sa.Column("perspectives", sa.JSON(), nullable=True),
        sa.Column("bias_summary", sa.JSON(), nullable=True),
        sa.Column("confidence", sa.String(length=20), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_summaries_created_at"), "summaries", ["created_at"], unique=False
    )
    op.create_index(op.f("ix_summaries_topic"), "summaries", ["topic"], unique=False)

    op.create_table(
        "source_articles",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("title", sa.String(length=1000), nullable=False),
        sa.Column("url", sa.String(length=2000), nullable=False),
        sa.Column("source_name", sa.String(length=200), nullable=False),
        sa.Column("author", sa.String(length=500), nullable=True),
        sa.Column("published_at", sa.DateTime(), nullable=False),
        sa.Column("fetched_at", sa.DateTime(), nullable=False),
        sa.Column("content", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_source_articles_published_at"),
        "source_articles",
        ["published_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_source_articles_source_name"),
        "source_articles",
        ["source_name"],
        unique=False,
    )
    op.create_index(
        op.f("ix_source_articles_url"), "source_articles", ["url"], unique=True
    )

    op.create_table(
        "pipeline_runs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("started_at", sa.DateTime(), nullable=False),
        sa.Column("completed_at", sa.DateTime(), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("articles_fetched", sa.Integer(), nullable=False),
        sa.Column("articles_grouped", sa.Integer(), nullable=False),
        sa.Column("summaries_generated", sa.Integer(), nullable=False),
        sa.Column("bias_indicators_found", sa.Integer(), nullable=False),
        sa.Column("errors", sa.JSON(), nullable=True),
        sa.Column("config_version", sa.String(length=100), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_table(
        "summary_sources",
        sa.Column("summary_id", sa.String(length=32), nullable=False),
        sa.Column("source_article_id", sa.String(length=32), nullable=False),
        sa.ForeignKeyConstraint(["source_article_id"], ["source_articles.id"]),
        sa.ForeignKeyConstraint(["summary_id"], ["summaries.id"]),
        sa.PrimaryKeyConstraint("summary_id", "source_article_id"),
    )

    op.create_table(
        "bias_indicators",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("summary_id", sa.String(length=32), nullable=False),
        sa.Column("indicator_type", sa.String(length=100), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("confidence", sa.String(length=20), nullable=False),
        sa.Column("examples", sa.JSON(), nullable=True),
        sa.Column("category", sa.String(length=100), nullable=True),
        sa.Column("rationale", sa.Text(), nullable=True),
        sa.Column("detected_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["summary_id"], ["summaries.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_bias_indicators_indicator_type"),
        "bias_indicators",
        ["indicator_type"],
        unique=False,
    )


def downgrade() -> None:
    """Drop initial Talk-Less database tables and indexes."""
    op.drop_index(
        op.f("ix_bias_indicators_indicator_type"), table_name="bias_indicators"
    )
    op.drop_table("bias_indicators")
    op.drop_table("summary_sources")
    op.drop_table("pipeline_runs")
    op.drop_index(op.f("ix_source_articles_url"), table_name="source_articles")
    op.drop_index(op.f("ix_source_articles_source_name"), table_name="source_articles")
    op.drop_index(op.f("ix_source_articles_published_at"), table_name="source_articles")
    op.drop_table("source_articles")
    op.drop_index(op.f("ix_summaries_topic"), table_name="summaries")
    op.drop_index(op.f("ix_summaries_created_at"), table_name="summaries")
    op.drop_table("summaries")
