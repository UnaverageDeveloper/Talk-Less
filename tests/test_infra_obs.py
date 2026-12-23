"""
Infrastructure and Observability Tests

Tests for Alembic migrations, the non-PII Prometheus /metrics endpoint,
and Celery / Celery Beat pipeline scheduling configuration.
"""

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from prometheus_client.parser import text_string_to_metric_families
from sqlalchemy import create_engine, inspect

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from backend import celery_app as celery_module
from backend.api import database
from backend.api.models import (
    Base,
    BiasIndicatorRecord,
    PipelineRun,
    SourceArticle,
    Summary,
)
from backend.api.server import app

REPO_ROOT = Path(__file__).resolve().parent.parent
EXPECTED_TABLES = {
    "summaries",
    "source_articles",
    "summary_sources",
    "bias_indicators",
    "pipeline_runs",
}
FORBIDDEN_LABEL_NAMES = {
    "ip",
    "client_ip",
    "remote_addr",
    "user",
    "user_id",
    "email",
    "cookie",
    "session",
    "session_id",
    "token",
    "authorization",
    "user_agent",
}


def _build_alembic_config() -> Config:
    """Create an Alembic Config pointing at the repository alembic.ini."""
    cfg = Config(str(REPO_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(REPO_ROOT / "alembic"))
    return cfg


def _get_non_alembic_tables(database_url: str) -> set[str]:
    """Return user tables present in the database, excluding alembic_version."""
    eng = create_engine(database_url)
    try:
        tables = set(inspect(eng).get_table_names())
    finally:
        eng.dispose()
    tables.discard("alembic_version")
    return tables


def _seed_sample_data() -> None:
    """Insert sample records into the active database."""
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    with database.get_db_session() as session:
        article1 = SourceArticle(
            id="obs-art-1",
            title="Transit Project Approved",
            url="https://source-a.example/transit",
            source_name="Example Source A",
            author="Reporter One",
            published_at=now,
            fetched_at=now,
            content="Article content A.",
        )
        article2 = SourceArticle(
            id="obs-art-2",
            title="Council Votes on Transit Plan",
            url="https://source-b.example/transit",
            source_name="Example Source B",
            author="Reporter Two",
            published_at=now,
            fetched_at=now,
            content="Article content B.",
        )
        session.add_all([article1, article2])

        summary = Summary(
            id="obs-sum-1",
            topic="Regional Transit Project",
            summary_text="The council approved the regional transit expansion.",
            perspectives=[{"source": "Example Source A", "article_count": 1}],
            bias_summary={"loaded_language_count": 1},
            confidence="medium",
            created_at=now,
        )
        summary.source_articles.extend([article1, article2])
        session.add(summary)

        session.add(
            BiasIndicatorRecord(
                summary_id="obs-sum-1",
                indicator_type="loaded_language",
                description="Loaded verb detected",
                confidence="medium",
                examples=["critics blasted the plan"],
                category="emotional_verb",
                rationale="Sensational phrasing",
            )
        )
        session.add(
            PipelineRun(
                started_at=now,
                completed_at=now,
                status="completed",
                articles_fetched=2,
                articles_grouped=1,
                summaries_generated=1,
                bias_indicators_found=1,
                config_version="0.1.0",
            )
        )


def _parse_metrics(body: str) -> dict[str, list]:
    """Parse Prometheus text exposition format into sample lists keyed by family."""
    return {
        family.name: list(family.samples)
        for family in text_string_to_metric_families(body)
    }


@pytest.fixture()
def client(tmp_path):
    """Provide a TestClient backed by an isolated temporary SQLite database."""
    db_file = tmp_path / "test_obs.db"
    database.configure_database(f"sqlite:///{db_file.as_posix()}")
    database.init_db()
    with TestClient(app) as test_client:
        yield test_client
    database.engine.dispose()


class TestAlembicMigrations:
    """Tests for Alembic schema migrations."""

    def test_upgrade_downgrade_upgrade_sqlite(self, tmp_path, monkeypatch):
        db_file = tmp_path / "alembic_roundtrip.db"
        db_url = f"sqlite:///{db_file.as_posix()}"
        monkeypatch.setenv("DATABASE_URL", db_url)
        cfg = _build_alembic_config()

        command.upgrade(cfg, "head")
        assert _get_non_alembic_tables(db_url) == EXPECTED_TABLES

        # Verify schema matches SQLAlchemy ORM metadata with no drift.
        eng = create_engine(db_url)
        try:
            with eng.connect() as conn:
                mc = MigrationContext.configure(conn, opts={"compare_type": True})
                diffs = compare_metadata(mc, Base.metadata)
        finally:
            eng.dispose()
        assert diffs == []

        command.downgrade(cfg, "base")
        assert _get_non_alembic_tables(db_url) == set()

        command.upgrade(cfg, "head")
        assert _get_non_alembic_tables(db_url) == EXPECTED_TABLES

    def test_offline_postgresql_sql_generation(self, monkeypatch, capsys):
        monkeypatch.setenv(
            "DATABASE_URL", "postgresql://talkless:secret@postgres:5432/talkless"
        )
        cfg = _build_alembic_config()

        command.upgrade(cfg, "head", sql=True)
        sql_output = capsys.readouterr().out
        for table in EXPECTED_TABLES:
            assert f"CREATE TABLE {table}" in sql_output
        assert "SERIAL NOT NULL" in sql_output
        assert "CREATE UNIQUE INDEX ix_source_articles_url" in sql_output


class TestPrometheusMetricsEndpoint:
    """Tests for the /metrics Prometheus exposition endpoint."""

    def test_metrics_empty_database(self, client):
        response = client.get("/metrics")
        assert response.status_code == 200
        assert "text/plain" in response.headers["content-type"]
        assert "set-cookie" not in {k.lower() for k in response.headers.keys()}

        families = _parse_metrics(response.text)
        assert "talkless_http_requests" in families
        assert "talkless_http_request_duration_seconds" in families
        assert families["talkless_summaries_total"][0].value == 0.0
        assert families["talkless_source_articles_total"][0].value == 0.0
        assert families["talkless_bias_indicators_total"][0].value == 0.0
        assert families["talkless_pipeline_runs_total"][0].value == 0.0
        assert families["talkless_pipeline_last_run_timestamp_seconds"][0].value == 0.0

    def test_metrics_reflects_seeded_data_and_has_no_pii_labels(self, client):
        _seed_sample_data()
        client.get("/summaries/obs-sum-1")
        client.get("/nonexistent-probe-path")

        response = client.get("/metrics")
        assert response.status_code == 200
        families = _parse_metrics(response.text)

        assert families["talkless_summaries_total"][0].value == 1.0
        assert families["talkless_source_articles_total"][0].value == 2.0
        assert families["talkless_bias_indicators_total"][0].value == 1.0
        assert families["talkless_pipeline_runs_total"][0].value == 1.0
        assert families["talkless_pipeline_last_run_articles_fetched"][0].value == 2.0
        assert families["talkless_pipeline_last_run_articles_grouped"][0].value == 1.0
        assert (
            families["talkless_pipeline_last_run_summaries_generated"][0].value == 1.0
        )
        assert (
            families["talkless_pipeline_last_run_bias_indicators_found"][0].value == 1.0
        )
        assert families["talkless_pipeline_last_run_timestamp_seconds"][0].value > 0.0

        status_samples = {
            sample.labels["status"]: sample.value
            for sample in families["talkless_pipeline_last_run_status"]
        }
        assert status_samples == {"running": 0.0, "completed": 1.0, "failed": 0.0}

        # Verify route templates are used rather than raw IDs or arbitrary paths.
        http_routes = {
            sample.labels["route"]
            for sample in families["talkless_http_requests"]
            if "route" in sample.labels
        }
        assert "/summaries/{summary_id}" in http_routes
        assert "unmatched" in http_routes
        assert "/summaries/obs-sum-1" not in http_routes
        assert "/nonexistent-probe-path" not in http_routes

        # Verify zero PII labels exist on any exported metric.
        for samples in families.values():
            for sample in samples:
                assert FORBIDDEN_LABEL_NAMES.isdisjoint(sample.labels.keys())


class TestCeleryApp:
    """Tests for Celery and Celery Beat configuration."""

    def test_default_beat_schedule_registered(self):
        schedule = celery_module.celery_app.conf.beat_schedule
        assert celery_module.PIPELINE_SCHEDULE_NAME in schedule
        entry = schedule[celery_module.PIPELINE_SCHEDULE_NAME]
        assert entry["task"] == celery_module.PIPELINE_TASK_NAME
        assert entry["schedule"] == timedelta(minutes=30)
        assert celery_module.PIPELINE_TASK_NAME in celery_module.celery_app.tasks

    def test_env_overrides_broker_backend_and_interval(self, monkeypatch):
        monkeypatch.setenv("CELERY_BROKER_URL", "redis://custom-broker:6379/2")
        monkeypatch.setenv("CELERY_RESULT_BACKEND", "redis://custom-backend:6379/3")
        monkeypatch.setenv("PIPELINE_INTERVAL_MINUTES", "15")

        app_instance = celery_module.create_celery_app()
        assert app_instance.conf.broker_url == "redis://custom-broker:6379/2"
        assert app_instance.conf.result_backend == "redis://custom-backend:6379/3"
        entry = app_instance.conf.beat_schedule[celery_module.PIPELINE_SCHEDULE_NAME]
        assert entry["schedule"] == timedelta(minutes=15)

    def test_invalid_interval_falls_back_to_default(self, monkeypatch):
        monkeypatch.setenv("PIPELINE_INTERVAL_MINUTES", "not-a-number")
        assert celery_module.get_pipeline_interval_minutes() == 30.0
        monkeypatch.setenv("PIPELINE_INTERVAL_MINUTES", "-5")
        assert celery_module.get_pipeline_interval_minutes() == 30.0

    def test_redis_url_fallback(self, monkeypatch):
        monkeypatch.delenv("CELERY_BROKER_URL", raising=False)
        monkeypatch.delenv("CELERY_RESULT_BACKEND", raising=False)
        monkeypatch.setenv("REDIS_URL", "redis://shared-redis:6379/1")

        app_instance = celery_module.create_celery_app()
        assert app_instance.conf.broker_url == "redis://shared-redis:6379/1"
        assert app_instance.conf.result_backend == "redis://shared-redis:6379/1"

    def test_run_pipeline_task_delegates(self, monkeypatch):
        expected = {"run_id": 42, "status": "completed"}
        monkeypatch.setattr("backend.pipeline.run.run_pipeline", lambda: expected)
        assert celery_module.run_pipeline_task() == expected


class TestTransparencyConfigFields:
    """Tests ensuring /transparency exposes complete rule and clustering config."""

    def test_transparency_exposes_framing_omission_and_clustering(self, client):
        response = client.get("/transparency")
        assert response.status_code == 200
        config = response.json()["configuration"]
        assert config["framing_rules"] == 7
        assert config["omission_rules"] == 4
        assert config["clustering_method"] == "agglomerative"
        assert config["tfidf_similarity_threshold"] == 0.2
