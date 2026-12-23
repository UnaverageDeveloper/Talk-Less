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
Pipeline Runner

Main entry point for running the news processing pipeline.
"""

import json
import logging
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

# Ensure repository root is on sys.path so `backend.*` imports work whether invoked
# via `python backend/pipeline/run.py` or `python -m backend.pipeline.run`.
_repo_root = Path(__file__).resolve().parent.parent.parent
if str(_repo_root) not in sys.path:
    sys.path.insert(0, str(_repo_root))

from backend.api.database import get_db_session, init_db  # noqa: E402
from backend.api.models import _utc_now  # noqa: E402
from backend.api.models import (  # noqa: E402
    BiasIndicatorRecord,
    PipelineRun,
    SourceArticle,
)
from backend.api.models import Summary as SummaryModel  # noqa: E402
from backend.config_loader import build_source_metadata_map, load_configs  # noqa: E402
from backend.pipeline.bias_detection import BiasDetector, BiasIndicator  # noqa: E402
from backend.pipeline.comparison import ArticleComparer, ArticleGroup  # noqa: E402
from backend.pipeline.ingestion import Article, ArticleIngester  # noqa: E402
from backend.pipeline.summarization import ArticleSummarizer, Summary  # noqa: E402

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)


def _configure_file_logging(pipeline_cfg: Dict[str, Any]) -> None:
    """Attach a file logger if enabled and the target path is writable."""
    log_cfg = pipeline_cfg.get("logging", {})
    if not log_cfg.get("log_to_file"):
        return

    log_path = Path(log_cfg.get("log_file_path", "./logs/pipeline.log"))
    try:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        root_logger = logging.getLogger()
        for handler in root_logger.handlers:
            if (
                isinstance(handler, logging.FileHandler)
                and Path(handler.baseFilename) == log_path.resolve()
            ):
                return
        file_handler = logging.FileHandler(log_path, encoding="utf-8")
        file_handler.setFormatter(
            logging.Formatter("%(asctime)s - %(name)s - %(levelname)s - %(message)s")
        )
        root_logger.addHandler(file_handler)
    except OSError as exc:
        logger.warning(f"Could not configure file logging at {log_path}: {exc}")


def _upsert_source_article(session, article: Article) -> SourceArticle:
    """Insert or update a SourceArticle record keyed by URL."""
    db_article = (
        session.query(SourceArticle).filter(SourceArticle.url == article.url).first()
    )
    if db_article is None:
        db_article = (
            session.query(SourceArticle)
            .filter(SourceArticle.id == article.article_id)
            .first()
        )

    now = _utc_now()
    if db_article is None:
        db_article = SourceArticle(
            id=article.article_id,
            title=article.title[:1000],
            url=article.url[:2000],
            source_name=article.source[:200],
            author=article.author[:500] if article.author else None,
            published_at=article.published_at,
            fetched_at=now,
            content=article.content,
        )
        session.add(db_article)
    else:
        db_article.title = article.title[:1000]
        db_article.fetched_at = now
        if article.content:
            db_article.content = article.content
    return db_article


def _persist_pipeline_results(
    groups_and_summaries: List[tuple[ArticleGroup, Summary]],
    article_bias: Dict[str, List[BiasIndicator]],
    bias_detector: BiasDetector,
    source_metadata: Dict[str, Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Persist summaries, linked source articles, and bias indicators to the database."""
    persisted_dicts: List[Dict[str, Any]] = []

    with get_db_session() as session:
        for group, summary in groups_and_summaries:
            summary_id = (summary.group_id or group.group_id)[:32]
            db_summary = (
                session.query(SummaryModel)
                .filter(SummaryModel.id == summary_id)
                .first()
            )

            bias_summary = bias_detector.summarize_group_bias(
                group, article_bias, source_metadata=source_metadata
            )

            if db_summary is None:
                db_summary = SummaryModel(
                    id=summary_id,
                    topic=summary.topic[:500],
                    summary_text=summary.summary_text,
                    perspectives=summary.perspectives,
                    bias_summary=bias_summary,
                    confidence=summary.confidence,
                )
                session.add(db_summary)
            else:
                db_summary.topic = summary.topic[:500]
                db_summary.summary_text = summary.summary_text
                db_summary.perspectives = summary.perspectives
                db_summary.bias_summary = bias_summary
                db_summary.confidence = summary.confidence
                db_summary.source_articles.clear()
                db_summary.bias_indicators.clear()

            session.flush()

            seen_urls = set()
            for article in group.articles:
                if article.url in seen_urls:
                    continue
                seen_urls.add(article.url)
                db_article = _upsert_source_article(session, article)
                db_summary.source_articles.append(db_article)

                for indicator in article_bias.get(article.article_id, []):
                    session.add(
                        BiasIndicatorRecord(
                            summary_id=summary_id,
                            indicator_type=indicator.indicator_type[:100],
                            description=indicator.description,
                            confidence=indicator.confidence[:20],
                            examples=indicator.examples,
                            category=(
                                indicator.category[:100] if indicator.category else None
                            ),
                            rationale=indicator.rationale,
                        )
                    )

            session.flush()
            persisted_dicts.append(db_summary.to_dict())

    return persisted_dicts


def _export_public_snapshot(
    pipeline_cfg: Dict[str, Any],
    summaries_data: List[Dict[str, Any]],
    transparency_report: Dict[str, Any],
) -> None:
    """Optionally export public JSON snapshots if configured."""
    output_cfg = pipeline_cfg.get("output", {})
    if not output_cfg.get("export_public_data"):
        return

    export_dir = Path(output_cfg.get("export_path", "./data/export"))
    try:
        export_dir.mkdir(parents=True, exist_ok=True)
        (export_dir / "summaries.json").write_text(
            json.dumps(summaries_data, indent=2), encoding="utf-8"
        )
        (export_dir / "transparency.json").write_text(
            json.dumps(transparency_report, indent=2), encoding="utf-8"
        )
        logger.info(f"Exported public data snapshot to {export_dir}")
    except OSError as exc:
        logger.warning(f"Could not export public data to {export_dir}: {exc}")


def run_pipeline(
    ingester: Optional[ArticleIngester] = None,
    comparer: Optional[ArticleComparer] = None,
    summarizer: Optional[ArticleSummarizer] = None,
    bias_detector: Optional[BiasDetector] = None,
) -> Dict[str, Any]:
    """Run the complete pipeline and persist results."""
    logger.info("=" * 60)
    logger.info("Starting Talk-Less Pipeline")
    logger.info("=" * 60)

    configs = load_configs()
    _configure_file_logging(configs.get("pipeline", {}))
    init_db()

    run_id: Optional[int] = None
    with get_db_session() as session:
        run_record = PipelineRun(
            started_at=_utc_now(),
            status="running",
            config_version=str(
                configs.get("bias_indicators", {}).get("version", "0.1.0")
            ),
        )
        session.add(run_record)
        session.flush()
        run_id = run_record.id

    errors: List[str] = []
    articles_count = 0
    groups_count = 0
    summaries_count = 0
    indicators_count = 0

    try:
        source_metadata = build_source_metadata_map(configs["sources"])
        all_sources = set(source_metadata.keys())

        if ingester is None:
            ingestion_config = {
                **configs["sources"],
                "ingestion": configs["pipeline"].get("ingestion", {}),
            }
            ingester = ArticleIngester(ingestion_config)
        if comparer is None:
            comparer = ArticleComparer(configs["pipeline"].get("comparison", {}))
        if summarizer is None:
            summarizer = ArticleSummarizer(configs["pipeline"].get("summarization", {}))
        if bias_detector is None:
            bias_path = os.getenv(
                "BIAS_CONFIG_PATH",
                str(
                    Path(__file__).resolve().parent.parent
                    / "config"
                    / "bias_indicators.yaml"
                ),
            )
            bias_detector = BiasDetector(
                configs["pipeline"].get("bias_detection", {}),
                bias_path,
            )

        logger.info("Stage 1: Fetching articles from sources...")
        articles = ingester.fetch_all()
        articles_count = len(articles)

        if not articles:
            logger.warning(
                "No articles fetched. Pipeline will finish with 0 summaries."
            )
            with get_db_session() as session:
                existing_run = session.get(PipelineRun, run_id)
                if existing_run:
                    existing_run.completed_at = _utc_now()
                    existing_run.status = "completed"
                    existing_run.articles_fetched = 0
            return {
                "run_id": run_id,
                "status": "completed",
                "articles_fetched": 0,
                "groups_created": 0,
                "summaries_generated": 0,
                "bias_indicators_found": 0,
                "coverage_gaps": 0,
            }

        logger.info(f"Fetched {articles_count} articles")

        logger.info("Stage 2: Detecting bias in articles...")
        article_bias: Dict[str, List[BiasIndicator]] = {}
        for article in articles:
            indicators = bias_detector.detect_bias(article)
            if indicators:
                article_bias[article.article_id] = indicators
                indicators_count += len(indicators)

        logger.info(
            f"Detected {indicators_count} bias indicators across {len(article_bias)} articles"
        )

        logger.info("Stage 3: Grouping articles by topic...")
        groups = comparer.group_by_topic(articles)
        groups_count = len(groups)
        logger.info(f"Created {groups_count} article groups")

        logger.info("Stage 4: Analyzing perspectives...")
        perspective_analyses = {
            group.group_id: comparer.compare_perspectives(
                group, source_metadata=source_metadata
            )
            for group in groups
        }
        coverage_gaps = comparer.find_coverage_gaps(groups, all_sources)
        logger.info(f"Found {len(coverage_gaps)} coverage gaps")

        logger.info("Stage 5: Generating summaries...")
        groups_and_summaries: List[tuple[ArticleGroup, Summary]] = []
        for group in groups:
            try:
                perspective_analysis = perspective_analyses.get(group.group_id, {})
                summary = summarizer.generate_summary(group, perspective_analysis)
                if summary:
                    groups_and_summaries.append((group, summary))
                    logger.info(f"Generated summary for: {group.topic[:60]}")
                else:
                    msg = f"Summary generation returned None for: {group.topic[:60]}"
                    errors.append(msg)
                    logger.warning(msg)
            except Exception as exc:
                msg = f"Error generating summary for {group.topic[:60]}: {exc}"
                errors.append(msg)
                logger.error(msg)

        summaries_count = len(groups_and_summaries)
        logger.info(f"Generated {summaries_count}/{groups_count} summaries")

        logger.info("Stage 6: Generating transparency report...")
        transparency_report = bias_detector.generate_transparency_report(
            articles, article_bias
        )

        logger.info("Stage 7: Persisting results to database...")
        persisted_summaries = _persist_pipeline_results(
            groups_and_summaries,
            article_bias,
            bias_detector,
            source_metadata,
        )
        _export_public_snapshot(
            configs.get("pipeline", {}),
            persisted_summaries,
            transparency_report,
        )

        with get_db_session() as session:
            existing_run = session.get(PipelineRun, run_id)
            if existing_run:
                existing_run.completed_at = _utc_now()
                existing_run.status = "completed"
                existing_run.articles_fetched = articles_count
                existing_run.articles_grouped = groups_count
                existing_run.summaries_generated = summaries_count
                existing_run.bias_indicators_found = indicators_count
                existing_run.errors = errors or None

        logger.info("=" * 60)
        logger.info("Pipeline completed successfully")
        logger.info(f"  Articles processed: {articles_count}")
        logger.info(f"  Article groups: {groups_count}")
        logger.info(f"  Summaries persisted: {summaries_count}")
        logger.info(f"  Bias indicators found: {indicators_count}")
        logger.info(f"  Coverage gaps: {len(coverage_gaps)}")
        logger.info("=" * 60)

        return {
            "run_id": run_id,
            "status": "completed",
            "articles_fetched": articles_count,
            "groups_created": groups_count,
            "summaries_generated": summaries_count,
            "bias_indicators_found": indicators_count,
            "coverage_gaps": len(coverage_gaps),
        }

    except Exception as exc:
        errors.append(str(exc))
        with get_db_session() as session:
            existing_run = session.get(PipelineRun, run_id)
            if existing_run:
                existing_run.completed_at = _utc_now()
                existing_run.status = "failed"
                existing_run.articles_fetched = articles_count
                existing_run.articles_grouped = groups_count
                existing_run.summaries_generated = summaries_count
                existing_run.bias_indicators_found = indicators_count
                existing_run.errors = errors
        raise


if __name__ == "__main__":
    try:
        run_pipeline()
    except KeyboardInterrupt:
        logger.info("Pipeline interrupted by user")
        sys.exit(0)
    except Exception as e:
        logger.error(f"Pipeline failed with error: {e}", exc_info=True)
        sys.exit(1)
