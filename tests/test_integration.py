"""
Integration Tests for Talk-Less Pipeline and API

End-to-end tests for the complete news processing pipeline:
ingestion -> bias detection -> grouping -> summarization -> DB persistence -> API serving.
"""

from datetime import datetime, timedelta, timezone
from unittest.mock import Mock, patch

import pytest
from fastapi.testclient import TestClient

from backend.api import database
from backend.api.server import app
from backend.pipeline.bias_detection import BiasDetector
from backend.pipeline.comparison import ArticleComparer
from backend.pipeline.ingestion import Article
from backend.pipeline.run import run_pipeline
from backend.pipeline.summarization import ArticleSummarizer


@pytest.fixture
def sample_articles():
    """Create sample articles for testing."""
    now = datetime.now(timezone.utc)
    return [
        Article(
            title="Climate Summit Reaches Historic Agreement",
            url="https://source1.com/climate-1",
            source="Source 1",
            published_at=now - timedelta(hours=2),
            content=(
                "World leaders at the climate summit announced a historic agreement "
                "to reduce carbon emissions by 50% by 2030. Over 150 countries joined."
            ),
            author="Reporter A",
        ),
        Article(
            title="Major Climate Deal Signed at International Summit",
            url="https://source2.com/climate-2",
            source="Source 2",
            published_at=now - timedelta(hours=1),
            content=(
                "An unprecedented climate agreement was reached at the summit with "
                "nations pledging emission reductions. Critics say enforcement is unclear."
            ),
            author="Reporter B",
        ),
        Article(
            title="Tech Giant Announces AI Breakthrough",
            url="https://source1.com/tech-1",
            source="Source 1",
            published_at=now - timedelta(minutes=30),
            content="A leading technology company revealed a new natural language architecture.",
            author="Tech Reporter",
        ),
    ]


@pytest.fixture
def config_dict():
    """Configuration dictionary for testing."""
    return {
        "comparison": {
            "min_articles_per_group": 2,
            "similarity_threshold": 0.15,
            "tfidf_similarity_threshold": 0.15,
            "embedding_model": "tfidf",
            "max_articles_per_group": 10,
        },
        "summarization": {
            "model": "gpt-3.5-turbo",
            "temperature": 0.3,
            "max_summary_length": 500,
            "min_summary_length": 100,
            "require_citations": True,
            "max_retries": 2,
            "fallback_to_extractive": True,
        },
        "bias_detection": {
            "enabled": True,
            "min_confidence": "low",
            "generate_reports": True,
        },
    }


class TestPipelineIntegration:
    """Integration tests for complete pipeline flow."""

    @pytest.mark.integration
    def test_article_grouping_integration(self, sample_articles, config_dict):
        """Test that articles are correctly grouped by topic."""
        comparer = ArticleComparer(config_dict["comparison"])
        groups = comparer.group_by_topic(sample_articles)

        assert len(groups) >= 1
        climate_group = next(
            (g for g in groups if any("Climate" in a.title for a in g.articles)), None
        )
        assert climate_group is not None
        assert climate_group.article_count == 2
        assert climate_group.source_count == 2

    @pytest.mark.integration
    def test_bias_detection_integration(self, sample_articles, config_dict):
        """Test bias detection with custom rules override."""
        bias_config = {
            "indicators": {
                "loaded_language": {
                    "patterns": ["historic", "unprecedented", "major"],
                    "description": "Emotionally charged language",
                }
            }
        }
        detector = BiasDetector(config_dict["bias_detection"])

        for article in sample_articles:
            indicators = detector.detect_bias(article, bias_config)
            if "Climate" in article.title:
                assert len(indicators) > 0
                assert any(i.indicator_type == "loaded_language" for i in indicators)
                assert all(i.context for i in indicators)

    @pytest.mark.integration
    @patch("backend.pipeline.summarization.openai.OpenAI")
    def test_summarization_integration(
        self, mock_openai, sample_articles, config_dict, monkeypatch
    ):
        """Test LLM summarization with mocked OpenAI v1 client."""
        monkeypatch.setenv("OPENAI_API_KEY", "test-key")
        mock_client = Mock()
        mock_response = Mock()
        mock_response.choices = [Mock()]
        mock_response.choices[0].message.content = (
            "World leaders reached a climate accord targeting lower emissions [Source: Source 1]. "
            "More than 150 nations backed the pact [Source: Source 1], while observers questioned "
            "enforcement details [Source: Source 2]. Both outlets covered the summit [Source: Source 2]."
        )
        mock_client.chat.completions.create.return_value = mock_response
        mock_openai.return_value = mock_client

        summarizer = ArticleSummarizer(config_dict["summarization"])
        comparer = ArticleComparer(config_dict["comparison"])
        groups = comparer.group_by_topic(sample_articles)

        assert len(groups) > 0
        group = groups[0]
        perspectives = comparer.compare_perspectives(group)
        summary = summarizer.generate_summary(group, perspectives)

        assert summary is not None
        assert len(summary.text) > 0
        assert summary.article_count == len(group.articles)
        assert len(summary.source_citations) >= 2
        assert summary.transformative is True

    @pytest.mark.integration
    def test_end_to_end_pipeline_to_api(
        self, sample_articles, config_dict, tmp_path, monkeypatch
    ):
        """Test full flow: mocked ingester -> pipeline -> SQLite DB -> FastAPI endpoints."""
        db_file = tmp_path / "e2e_test.db"
        database.configure_database(f"sqlite:///{db_file.as_posix()}")
        database.init_db()
        monkeypatch.delenv("OPENAI_API_KEY", raising=False)
        monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)

        mock_ingester = Mock()
        mock_ingester.fetch_all.return_value = sample_articles

        comparer = ArticleComparer(config_dict["comparison"])
        summarizer = ArticleSummarizer(
            {"model": "extractive", "min_summary_length": 50}
        )
        detector = BiasDetector(config_dict["bias_detection"])

        result = run_pipeline(
            ingester=mock_ingester,
            comparer=comparer,
            summarizer=summarizer,
            bias_detector=detector,
        )

        assert result["status"] == "completed"
        assert result["articles_fetched"] == 3
        assert result["groups_created"] >= 1
        assert result["summaries_generated"] >= 1

        with TestClient(app) as client:
            list_resp = client.get("/summaries")
            assert list_resp.status_code == 200
            payload = list_resp.json()
            assert payload["total"] == result["summaries_generated"]
            first_id = payload["summaries"][0]["id"]

            detail_resp = client.get(f"/summaries/{first_id}")
            assert detail_resp.status_code == 200
            assert len(detail_resp.json()["source_articles"]) == 2

            transp_resp = client.get("/transparency")
            assert transp_resp.status_code == 200
            assert transp_resp.json()["pipeline_stats"]["articles_fetched"] == 3
            assert (
                transp_resp.json()["totals"]["summaries"]
                == result["summaries_generated"]
            )


class TestPipelineValidationAndResilience:
    """Tests for error handling and core principles."""

    @pytest.mark.integration
    def test_single_article_returns_no_groups(self, config_dict):
        article = Article(
            title="Single Article",
            url="https://example.com/single",
            source="Test Source",
            published_at=datetime.now(timezone.utc),
            content="Single article content for testing.",
        )
        comparer = ArticleComparer(config_dict["comparison"])
        assert comparer.group_by_topic([article]) == []

    @pytest.mark.integration
    def test_malformed_article_content_does_not_crash(self, config_dict):
        article = Article(
            title="",
            url="https://example.com/malformed",
            source="Test Source",
            published_at=datetime.now(timezone.utc),
            content="",
            author=None,
        )
        detector = BiasDetector(config_dict["bias_detection"])
        assert detector.detect_bias(article) == []

    @pytest.mark.integration
    def test_deterministic_grouping(self, sample_articles, config_dict):
        comparer = ArticleComparer(config_dict["comparison"])
        groups1 = comparer.group_by_topic(sample_articles)
        groups2 = comparer.group_by_topic(sample_articles)
        assert [g.group_id for g in groups1] == [g.group_id for g in groups2]

    @pytest.mark.integration
    def test_no_tracking_attributes(self, config_dict):
        comparer = ArticleComparer(config_dict["comparison"])
        detector = BiasDetector(config_dict["bias_detection"])
        assert not hasattr(comparer, "user_id")
        assert not hasattr(comparer, "session_id")
        assert not hasattr(detector, "user_id")
        assert not hasattr(detector, "session_id")
