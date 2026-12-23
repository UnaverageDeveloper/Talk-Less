"""
Unit Tests for API Endpoints

Tests for the FastAPI application backed by an isolated SQLite database.
"""

from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from backend.api import database
from backend.api.models import BiasIndicatorRecord, PipelineRun, SourceArticle, Summary
from backend.api.server import app


@pytest.fixture()
def client(tmp_path):
    """Provide a TestClient backed by an isolated temporary SQLite database."""
    db_file = tmp_path / "test_api.db"
    database.configure_database(f"sqlite:///{db_file.as_posix()}")
    database.init_db()
    with TestClient(app) as test_client:
        yield test_client


def _seed_sample_data():
    """Insert sample summary, articles, bias indicators, and pipeline run."""
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    with database.get_db_session() as session:
        article1 = SourceArticle(
            id="art-1",
            title="Energy Bill Passes Vote",
            url="https://source-a.example/energy",
            source_name="Example Source A",
            author="Reporter One",
            published_at=now,
            fetched_at=now,
            content="Article A content.",
        )
        article2 = SourceArticle(
            id="art-2",
            title="Lawmakers Debate Energy Bill",
            url="https://source-b.example/energy",
            source_name="Example Source B",
            author="Reporter Two",
            published_at=now,
            fetched_at=now,
            content="Article B content.",
        )
        session.add_all([article1, article2])

        summary = Summary(
            id="sum-1",
            topic="Energy Bill Debate",
            summary_text=(
                "Lawmakers passed the energy bill amid debate over costs "
                "[Sources: Example Source A, Example Source B]."
            ),
            perspectives=[
                {
                    "source": "Example Source A",
                    "article_count": 1,
                    "documented_lean": "center-left",
                },
                {
                    "source": "Example Source B",
                    "article_count": 1,
                    "documented_lean": "center-right",
                },
            ],
            bias_summary={
                "loaded_language_count": 1,
                "unsupported_claims_count": 0,
                "perspective_balance": {"center-left": 1, "center-right": 1},
                "source_diversity_score": 1.0,
                "flags": ["1 loaded language indicator(s) detected"],
            },
            confidence="medium",
            created_at=now,
        )
        summary.source_articles.extend([article1, article2])
        session.add(summary)

        session.add(
            BiasIndicatorRecord(
                summary_id="sum-1",
                indicator_type="loaded_language",
                description="Emotionally loaded word: 'slammed'",
                confidence="medium",
                examples=["...critics slammed the bill..."],
                category="emotional_verb",
                rationale="Overused in headlines",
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


class TestRootEndpoint:
    """Tests for root endpoint."""

    def test_root_returns_api_info(self, client):
        response = client.get("/")
        assert response.status_code == 200
        data = response.json()
        assert data["name"] == "Talk-Less API"
        assert data["version"] == "0.1.0"
        assert "principles" in data
        assert "endpoints" in data
        assert "documentation" in data

    def test_root_lists_principles(self, client):
        response = client.get("/")
        principles_text = " ".join(response.json()["principles"]).lower()
        assert "no tracking" in principles_text
        assert "open source" in principles_text


class TestSummariesEndpoint:
    """Tests for summaries endpoints."""

    def test_get_summaries_empty(self, client):
        response = client.get("/summaries")
        assert response.status_code == 200
        data = response.json()
        assert data["summaries"] == []
        assert data["total"] == 0
        assert "limit" in data
        assert "offset" in data

    def test_get_summaries_returns_seeded_records(self, client):
        _seed_sample_data()
        response = client.get("/summaries?limit=10&offset=0")
        assert response.status_code == 200
        data = response.json()
        assert data["total"] == 1
        assert len(data["summaries"]) == 1
        item = data["summaries"][0]
        assert item["id"] == "sum-1"
        assert item["topic"] == "Energy Bill Debate"
        assert item["sources_count"] == 2
        assert item["bias_summary"]["source_diversity_score"] == 1.0

    def test_get_summaries_respects_limit_and_offset(self, client):
        response = client.get("/summaries?limit=10&offset=20")
        assert response.status_code == 200
        data = response.json()
        assert data["limit"] == 10
        assert data["offset"] == 20

    def test_get_summaries_validates_limit(self, client):
        assert client.get("/summaries?limit=200").status_code == 422
        assert client.get("/summaries?limit=-1").status_code == 422


class TestSummaryDetailEndpoint:
    """Tests for individual summary endpoint."""

    def test_get_summary_by_id_returns_404(self, client):
        response = client.get("/summaries/nonexistent")
        assert response.status_code == 404
        assert "detail" in response.json()

    def test_get_summary_by_id_returns_seeded_detail(self, client):
        _seed_sample_data()
        response = client.get("/summaries/sum-1")
        assert response.status_code == 200
        data = response.json()
        assert data["id"] == "sum-1"
        assert len(data["source_articles"]) == 2
        assert len(data["bias_indicators"]) == 1


class TestSourcesEndpoint:
    """Tests for sources endpoint."""

    def test_get_sources_returns_configured_sources(self, client):
        response = client.get("/sources")
        assert response.status_code == 200
        data = response.json()
        assert isinstance(data["sources"], list)
        assert len(data["sources"]) > 0
        assert isinstance(data["selection_criteria"], list)
        assert "documented_lean" in data["sources"][0]


class TestTransparencyEndpoint:
    """Tests for transparency endpoint."""

    def test_get_transparency_returns_stats(self, client):
        _seed_sample_data()
        response = client.get("/transparency")
        assert response.status_code == 200
        data = response.json()
        assert data["pipeline_stats"]["articles_fetched"] == 2
        assert data["pipeline_stats"]["summaries_generated"] == 1
        assert data["totals"]["summaries"] == 1
        config = data["configuration"]
        assert config["loaded_word_rules"] > 0
        assert config["attribution_rules"] > 0
        assert config["framing_rules"] > 0
        assert config["omission_rules"] > 0
        assert config["clustering_method"] == "agglomerative"
        assert config["tfidf_similarity_threshold"] == 0.2
        assert data["principles"]["no_tracking"] is True
        assert data["principles"]["no_personalization"] is True
        assert data["principles"]["no_monetization"] is True
        assert data["principles"]["open_source"] is True


class TestAboutAndHealthEndpoints:
    """Tests for about and health endpoints."""

    def test_get_about_returns_info(self, client):
        response = client.get("/about")
        assert response.status_code == 200
        data = response.json()
        assert data["name"] == "Talk-Less"
        assert "UnaverageDeveloper/Talk-Less" in data["repository"]

    def test_health_check_returns_healthy(self, client):
        response = client.get("/health")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "healthy"
        assert data["database"] == "connected"
        assert "timestamp" in data


class TestCORSAndDesignPrinciples:
    """Tests for CORS and read-only public principles."""

    def test_cors_allows_all_origins(self, client):
        response = client.get("/", headers={"Origin": "https://example.com"})
        assert response.status_code == 200
        assert "access-control-allow-origin" in response.headers

    def test_no_post_endpoints_for_users(self, client):
        for endpoint in ["/summaries", "/sources", "/about"]:
            assert client.post(endpoint, json={}).status_code == 405

    def test_no_authentication_required(self, client):
        for endpoint in [
            "/",
            "/summaries",
            "/sources",
            "/transparency",
            "/about",
            "/health",
        ]:
            assert client.get(endpoint).status_code != 401
