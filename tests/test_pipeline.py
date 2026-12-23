"""
Unit Tests for Pipeline Components

Tests for ingestion, comparison, summarization, and bias detection modules.
"""

from datetime import datetime, timedelta, timezone
from unittest.mock import Mock, patch

from backend.pipeline.bias_detection import BiasDetector, BiasIndicator
from backend.pipeline.comparison import ArticleComparer, ArticleGroup
from backend.pipeline.ingestion import Article, ArticleIngester
from backend.pipeline.summarization import ArticleSummarizer, Summary


class TestArticle:
    """Tests for Article data model."""

    def test_article_creation(self):
        """Test creating an article with all fields."""
        article = Article(
            title="Test Article",
            url="https://example.com/article",
            source="Test Source",
            published_at=datetime.now(timezone.utc),
            content="Test content",
            author="Test Author",
        )

        assert article.title == "Test Article"
        assert article.url == "https://example.com/article"
        assert article.source == "Test Source"
        assert article.content == "Test content"
        assert article.author == "Test Author"
        assert article.published_at.tzinfo is None
        assert article.article_id is not None
        assert len(article.article_id) == 16

    def test_article_id_is_deterministic(self):
        """Test that article ID is deterministic based on URL and timestamp."""
        timestamp = datetime(2026, 1, 1, 12, 0, 0)

        article1 = Article(
            title="Test",
            url="https://example.com/test",
            source="Source",
            published_at=timestamp,
        )

        article2 = Article(
            title="Different Title",
            url="https://example.com/test",
            source="Source",
            published_at=timestamp,
        )

        assert article1.article_id == article2.article_id

    def test_article_to_dict_and_from_dict(self):
        """Test round-trip dictionary serialization."""
        article = Article(
            title="Test Article",
            url="https://example.com/article",
            source="Test Source",
            published_at=datetime(2026, 1, 1, 12, 0, 0),
            content="Body text",
            author="Reporter",
        )

        article_dict = article.to_dict()
        restored = Article.from_dict(article_dict)

        assert article_dict["title"] == "Test Article"
        assert article_dict["url"] == "https://example.com/article"
        assert article_dict["source"] == "Test Source"
        assert restored.article_id == article.article_id
        assert restored.content == "Body text"


class TestArticleIngester:
    """Tests for ArticleIngester."""

    def test_ingester_initialization(self):
        """Test initializing ingester with config."""
        config = {
            "sources": [
                {"name": "Source A", "url": "https://example.com/rss"},
                {"name": "Source B", "url": "https://example.org/rss"},
            ]
        }

        ingester = ArticleIngester(config)

        assert len(ingester.sources) == 2
        assert ingester.sources[0]["name"] == "Source A"

    def test_fetch_all_returns_list(self):
        """Test that fetch_all returns a list (even if empty)."""
        ingester = ArticleIngester({"sources": []})
        assert ingester.fetch_all() == []

    @patch("backend.pipeline.ingestion.requests.get")
    def test_fetch_rss_parses_and_cleans_html(self, mock_get):
        """Test RSS fetching parses dates, strips HTML, and filters stale articles."""
        now = datetime.now(timezone.utc)
        fresh_date = now.strftime("%a, %d %b %Y %H:%M:%S GMT")
        stale_date = (now - timedelta(days=10)).strftime("%a, %d %b %Y %H:%M:%S GMT")

        rss_xml = f"""<?xml version="1.0" encoding="UTF-8" ?>
        <rss version="2.0">
          <channel>
            <title>Test Feed</title>
            <item>
              <title>Fresh Story</title>
              <link>https://example.com/fresh</link>
              <pubDate>{fresh_date}</pubDate>
              <description>&lt;p&gt;Clean &lt;b&gt;body&lt;/b&gt; text.&lt;/p&gt;</description>
            </item>
            <item>
              <title>Old Story</title>
              <link>https://example.com/old</link>
              <pubDate>{stale_date}</pubDate>
              <description>Too old.</description>
            </item>
          </channel>
        </rss>""".encode("utf-8")

        mock_resp = Mock()
        mock_resp.status_code = 200
        mock_resp.content = rss_xml
        mock_resp.raise_for_status = Mock()
        mock_get.return_value = mock_resp

        ingester = ArticleIngester(
            {
                "sources": [
                    {
                        "name": "Test RSS",
                        "url": "https://example.com/rss",
                        "type": "rss",
                    }
                ],
                "ingestion": {"respect_robots_txt": False, "max_article_age_hours": 48},
            }
        )
        articles = ingester.fetch_all()

        assert len(articles) == 1
        assert articles[0].title == "Fresh Story"
        assert articles[0].content == "Clean body text."

    @patch("backend.pipeline.ingestion.requests.get")
    def test_fetch_api_handles_utc_z_timestamps(self, mock_get):
        """Test API ingestion handles ISO Z timestamps without timezone errors."""
        now_iso = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        mock_resp = Mock()
        mock_resp.status_code = 200
        mock_resp.raise_for_status = Mock()
        mock_resp.json.return_value = {
            "articles": [
                {
                    "title": "API Article",
                    "url": "https://example.com/api-1",
                    "publishedAt": now_iso,
                    "content": "<div>API content</div>",
                    "author": "API Reporter",
                }
            ]
        }
        mock_get.return_value = mock_resp

        ingester = ArticleIngester(
            {
                "sources": [
                    {
                        "name": "Test API",
                        "url": "https://example.com/api",
                        "type": "api",
                    }
                ],
                "ingestion": {"respect_robots_txt": False},
            }
        )
        articles = ingester.fetch_all()

        assert len(articles) == 1
        assert articles[0].content == "API content"


class TestArticleComparer:
    """Tests for ArticleComparer."""

    def test_comparer_initialization(self):
        """Test initializing comparer with config."""
        comparer = ArticleComparer({"similarity_threshold": 0.8})
        assert comparer.similarity_threshold == 0.8

    def test_group_by_topic_returns_list(self):
        """Test that group_by_topic returns an empty list on empty input."""
        comparer = ArticleComparer({"embedding_model": "tfidf"})
        assert comparer.group_by_topic([]) == []

    def test_group_by_topic_clusters_related_articles(self):
        """Test TF-IDF clustering groups related articles and leaves unrelated out."""
        now = datetime.now(timezone.utc)
        articles = [
            Article(
                title="Global Climate Summit Reaches Carbon Emissions Deal",
                url="https://a.com/1",
                source="Source A",
                published_at=now,
                content="World leaders signed a global climate summit agreement on carbon emissions.",
            ),
            Article(
                title="Climate Summit Deal Targets Carbon Emissions",
                url="https://b.com/1",
                source="Source B",
                published_at=now,
                content="Nations at the global climate summit agreed to cut carbon emissions.",
            ),
            Article(
                title="Local Bakery Wins Pastry Award",
                url="https://c.com/1",
                source="Source C",
                published_at=now,
                content="A downtown pastry chef won a regional baking competition.",
            ),
        ]

        comparer = ArticleComparer(
            {"embedding_model": "tfidf", "similarity_threshold": 0.2}
        )
        groups = comparer.group_by_topic(articles)

        assert len(groups) == 1
        assert groups[0].article_count == 2
        assert groups[0].source_count == 2

    def test_find_coverage_gaps_handles_empty_sources(self):
        """Test coverage gap finder safely handles empty source set."""
        comparer = ArticleComparer({"embedding_model": "tfidf"})
        assert comparer.find_coverage_gaps([], set()) == []


class TestArticleSummarizer:
    """Tests for ArticleSummarizer."""

    def test_summarizer_initialization(self):
        """Test initializing summarizer with config."""
        summarizer = ArticleSummarizer({"model": "gpt-4", "temperature": 0.3})
        assert summarizer.model == "gpt-4"
        assert summarizer.temperature == 0.3

    def test_extractive_fallback_generates_cited_summary(self):
        """Test deterministic extractive fallback works without external API keys."""
        now = datetime.now(timezone.utc)
        group = ArticleGroup(
            "Climate Agreement",
            [
                Article(
                    title="Nations Agree on Emissions Cut",
                    url="https://a.com/1",
                    source="Source A",
                    published_at=now,
                    content="Delegates agreed to lower industrial emissions over the next decade.",
                ),
                Article(
                    title="Debate Continues Over Climate Deal",
                    url="https://b.com/1",
                    source="Source B",
                    published_at=now,
                    content="Lawmakers debated compliance timelines and funding mechanisms.",
                ),
            ],
        )

        summarizer = ArticleSummarizer(
            {
                "model": "extractive",
                "min_summary_length": 50,
                "max_summary_length": 1000,
            }
        )
        summary = summarizer.generate_summary(group)

        assert summary is not None
        assert "[Source" in summary.summary_text
        assert len(summary.sources) == 2

    def test_validate_summary_rejects_verbatim_copy(self):
        """Test that 10+ word verbatim source copy fails validation."""
        now = datetime.now(timezone.utc)
        article = Article(
            title="Test",
            url="https://a.com/1",
            source="Source A",
            published_at=now,
            content="one two three four five six seven eight nine ten eleven twelve",
        )
        group = ArticleGroup("Test", [article])
        summarizer = ArticleSummarizer(
            {"model": "extractive", "min_summary_length": 20, "max_summary_length": 500}
        )
        copied = Summary(
            topic="Test",
            summary_text="one two three four five six seven eight nine ten [Source: Source A]",
            sources=[{"name": "Source A", "url": "https://a.com/1"}],
            perspectives=[],
            created_at="2026-01-01T00:00:00Z",
        )
        assert summarizer.validate_summary(copied, group) is False


class TestBiasDetector:
    """Tests for BiasDetector."""

    def test_detector_initialization(self):
        """Test initializing bias detector with config."""
        config = {}
        detector = BiasDetector(config)
        assert detector.config == config

    def test_detect_bias_returns_list(self):
        """Test that detect_bias detects loaded language and attribution issues."""
        detector = BiasDetector({})
        article = Article(
            title="Shocking Policy Proposal",
            url="https://example.com/test",
            source="Test Source",
            published_at=datetime.now(timezone.utc),
            content="Critics slammed the proposal while sources say negotiations stalled at 25%.",
        )

        indicators = detector.detect_bias(article)

        assert isinstance(indicators, list)
        types = {ind.indicator_type for ind in indicators}
        assert "loaded_language" in types
        assert "attribution_issue" in types


class TestBiasIndicator:
    """Tests for BiasIndicator data model."""

    def test_bias_indicator_creation(self):
        """Test creating a bias indicator."""
        indicator = BiasIndicator(
            indicator_type="loaded_language",
            description="Uses emotionally charged words",
            confidence="high",
            examples=["slammed", "blasted"],
        )

        assert indicator.indicator_type == "loaded_language"
        assert indicator.confidence == "high"
        assert indicator.context == "slammed"

    def test_bias_indicator_to_dict(self):
        """Test converting indicator to dictionary."""
        indicator = BiasIndicator(
            indicator_type="loaded_language",
            description="Test description",
            confidence="medium",
            examples=["example"],
        )

        indicator_dict = indicator.to_dict()
        assert indicator_dict["type"] == "loaded_language"
        assert indicator_dict["examples"] == ["example"]


class TestSummary:
    """Tests for Summary data model."""

    def test_summary_creation_and_to_dict(self):
        """Test creating and serializing a summary."""
        summary = Summary(
            topic="Test Topic",
            summary_text="Test summary text",
            sources=[{"name": "Source A", "url": "https://example.com"}],
            perspectives=[],
            created_at="2026-01-01T00:00:00Z",
        )

        summary_dict = summary.to_dict()
        assert summary.text == "Test summary text"
        assert summary_dict["topic"] == "Test Topic"
        assert summary_dict["summary"] == "Test summary text"
        assert len(summary_dict["sources"]) == 1


class TestArticleGroup:
    """Tests for ArticleGroup data model."""

    def test_article_group_creation(self):
        """Test creating an article group."""
        now = datetime.now(timezone.utc)
        articles = [
            Article("Article 1", "https://example.com/1", "Source A", now),
            Article("Article 2", "https://example.com/2", "Source B", now),
        ]

        group = ArticleGroup("Test Topic", articles)

        assert group.topic == "Test Topic"
        assert group.article_count == 2
        assert group.source_count == 2
        assert "Source A" in group.sources
        assert "Source B" in group.sources
