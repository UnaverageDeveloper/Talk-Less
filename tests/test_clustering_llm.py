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

"""Unit tests for agglomerative clustering tightness, determinism, and Ollama summarization."""

from datetime import datetime, timezone
from unittest.mock import Mock, patch

import numpy as np
import pytest
import requests
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from backend.pipeline.comparison import ArticleComparer, ArticleGroup
from backend.pipeline.ingestion import Article
from backend.pipeline.summarization import ArticleSummarizer


def _make_article(idx: int, title: str, content: str, source: str) -> Article:
    return Article(
        title=title,
        url=f"https://example.com/{source.lower().replace(' ', '-')}/{idx}",
        source=source,
        published_at=datetime(2026, 12, 23, 12, 0, idx % 60, tzinfo=timezone.utc),
        content=content,
    )


def _make_group() -> ArticleGroup:
    return ArticleGroup(
        topic="Orbital Rocket Recovery",
        articles=[
            _make_article(
                1,
                "Launch Company Catches Heavy Booster",
                "Engineers recovered the heavy booster using launch tower arms after orbital flight.",
                "Source A",
            ),
            _make_article(
                2,
                "Reusable Rocket Milestone Completed",
                "Aerospace analysts described the tower catch as a major step for reusable launchers.",
                "Source B",
            ),
        ],
    )


class TestClusteringTightnessAndCompatibility:
    """Tests for agglomerative clustering preventing transitive over-chaining."""

    def test_complete_linkage_prevents_transitive_chaining(self):
        """Bridge articles sharing keywords with distinct stories must not merge them."""
        articles = [
            _make_article(
                1,
                "Alpha summit Iran talks",
                "alpha bravo charlie delta echo Iran talks summit",
                "Source A",
            ),
            _make_article(
                2,
                "Iran talks bridge protest",
                "delta echo foxtrot golf hotel india protests",
                "Source B",
            ),
            _make_article(
                3,
                "Bridge protests transit strike",
                "foxtrot golf hotel india juliett kilo lima",
                "Source C",
            ),
            _make_article(
                4,
                "Transit strike rail disruption",
                "india juliett kilo lima mike november oscar",
                "Source D",
            ),
        ]

        dbscan_comparer = ArticleComparer(
            {
                "embedding_model": "tfidf",
                "clustering_method": "dbscan",
                "tfidf_similarity_threshold": 0.20,
                "similarity_threshold": 0.7,
            }
        )
        agg_comparer = ArticleComparer(
            {
                "embedding_model": "tfidf",
                "clustering_method": "agglomerative",
                "clustering_linkage": "complete",
                "tfidf_similarity_threshold": 0.20,
                "similarity_threshold": 0.7,
            }
        )

        dbscan_groups = dbscan_comparer.group_by_topic(articles)
        agg_groups = agg_comparer.group_by_topic(articles)

        # DBSCAN chains all 4 into one loose cluster.
        assert max((g.article_count for g in dbscan_groups), default=0) == 4
        # Complete-linkage agglomerative clustering keeps clusters tight.
        assert max((g.article_count for g in agg_groups), default=0) < 4

        texts = [agg_comparer._prepare_text(a) for a in articles]
        vec = TfidfVectorizer(
            stop_words="english",
            ngram_range=(1, 1),
            sublinear_tf=True,
            max_features=5000,
        )
        sim_matrix = cosine_similarity(vec.fit_transform(texts).toarray())
        id_to_idx = {a.article_id: i for i, a in enumerate(articles)}
        for group in agg_groups:
            idxs = [id_to_idx[a.article_id] for a in group.articles]
            for i in range(len(idxs)):
                for j in range(i + 1, len(idxs)):
                    assert sim_matrix[idxs[i], idxs[j]] >= 0.20

    def test_grouping_is_deterministic_across_input_permutations(self):
        """Shuffling input article order yields identical group IDs and ordering."""
        articles = [
            _make_article(
                1,
                "Global Climate Summit Reaches Accord",
                "Nations signed a global climate summit accord to curb carbon emissions.",
                "Source A",
            ),
            _make_article(
                2,
                "Climate Summit Accord Curbs Emissions",
                "Leaders at the global climate summit agreed to cut carbon emissions.",
                "Source B",
            ),
            _make_article(
                3,
                "City Council Approves Bike Lane Network",
                "Municipal officials approved protected bike lanes across downtown streets.",
                "Source C",
            ),
            _make_article(
                4,
                "Downtown Bike Lane Plan Wins Approval",
                "The city council voted for a new protected downtown bike lane network.",
                "Source D",
            ),
        ]

        comparer = ArticleComparer({"embedding_model": "tfidf"})
        groups_forward = comparer.group_by_topic(articles)
        groups_reversed = comparer.group_by_topic(list(reversed(articles)))
        groups_shuffled = comparer.group_by_topic(
            [articles[2], articles[0], articles[3], articles[1]]
        )

        assert len(groups_forward) == 2
        expected_ids = [g.group_id for g in groups_forward]
        assert [g.group_id for g in groups_reversed] == expected_ids
        assert [g.group_id for g in groups_shuffled] == expected_ids

    def test_max_articles_per_group_selects_centroid_members(self):
        """When capped, the cluster retains the most central articles deterministically."""
        articles = [
            _make_article(
                i,
                f"SpaceX Starship Booster Recovery {i}",
                "SpaceX launched Starship and recovered the orbital rocket booster at the tower.",
                f"Source {i}",
            )
            for i in range(1, 6)
        ]
        comparer = ArticleComparer(
            {
                "embedding_model": "tfidf",
                "max_articles_per_group": 3,
                "similarity_threshold": 0.7,
            }
        )
        groups_a = comparer.group_by_topic(articles)
        groups_b = comparer.group_by_topic(list(reversed(articles)))

        assert len(groups_a) == 1
        assert groups_a[0].article_count == 3
        assert groups_a[0].group_id == groups_b[0].group_id

    def test_sentence_transformer_compatibility(self):
        """Preloaded SentenceTransformer embeddings work with agglomerative clustering."""
        articles = [
            _make_article(1, "Topic A one", "Different words", "Source A"),
            _make_article(2, "Topic A two", "Other wording", "Source B"),
            _make_article(3, "Topic B one", "Unrelated text", "Source C"),
        ]
        comparer = ArticleComparer(
            {"embedding_model": "all-MiniLM-L6-v2", "similarity_threshold": 0.7}
        )
        mock_model = Mock()

        def _encode_side_effect(texts, show_progress_bar=False):
            vectors = []
            for text in texts:
                if "Topic A one" in text:
                    vectors.append([1.0, 0.0, 0.0])
                elif "Topic A two" in text:
                    vectors.append([0.95, 0.05, 0.0])
                else:
                    vectors.append([0.0, 0.0, 1.0])
            return np.array(vectors)

        mock_model.encode.side_effect = _encode_side_effect
        comparer.embedding_model = mock_model

        groups = comparer.group_by_topic(articles)
        assert len(groups) == 1
        assert groups[0].article_count == 2
        assert groups[0].sources == {"Source A", "Source B"}
        mock_model.encode.assert_called_once()

    def test_invalid_clustering_config_raises_value_error(self):
        """Invalid clustering method or linkage fails explicitly."""
        with pytest.raises(ValueError, match="clustering_method"):
            ArticleComparer({"clustering_method": "kmeans"})
        with pytest.raises(ValueError, match="clustering_linkage"):
            ArticleComparer({"clustering_linkage": "single"})

    def test_similarity_threshold_attribute_and_average_linkage(self):
        """Preserves similarity_threshold attribute and supports average linkage."""
        comparer = ArticleComparer(
            {
                "embedding_model": "tfidf",
                "similarity_threshold": 0.8,
                "clustering_linkage": "average",
            }
        )
        assert comparer.similarity_threshold == 0.8
        assert comparer.clustering_linkage == "average"


class TestOllamaSummarizer:
    """Tests for optional local Ollama summarization provider."""

    def test_ollama_initialization_defaults_and_env_override(self, monkeypatch):
        """Reads OLLAMA_BASE_URL with default localhost:11434 and strips trailing slash."""
        monkeypatch.delenv("OLLAMA_BASE_URL", raising=False)
        default_summ = ArticleSummarizer({"model": "ollama/llama3.2"})
        assert default_summ.ollama_enabled is True
        assert default_summ.ollama_model_name == "llama3.2"
        assert default_summ.ollama_base_url == "http://localhost:11434"

        monkeypatch.setenv("OLLAMA_BASE_URL", "http://127.0.0.1:11435/")
        custom_summ = ArticleSummarizer({"model": "ollama/gpt-oss:20b"})
        assert custom_summ.ollama_enabled is True
        assert custom_summ.ollama_model_name == "gpt-oss:20b"
        assert custom_summ.ollama_base_url == "http://127.0.0.1:11435"
        assert custom_summ.openai_client is None

    @patch("backend.pipeline.summarization.requests.post")
    def test_ollama_generate_summary_success(self, mock_post, monkeypatch):
        """Calls /api/chat with explicit timeout and returns validated LLM summary."""
        monkeypatch.setenv("OLLAMA_BASE_URL", "http://localhost:11434/")
        group = _make_group()
        llm_text = (
            "A launch provider completed a booster catch using tower arms following an orbital mission "
            "[Source: Source A]. Independent observers noted that the recovery marks progress toward "
            "reusable spaceflight operations [Source: Source B]."
        )
        mock_resp = Mock()
        mock_resp.raise_for_status = Mock()
        mock_resp.json.return_value = {"message": {"content": llm_text}}
        mock_post.return_value = mock_resp

        summarizer = ArticleSummarizer(
            {
                "model": "ollama/llama3.2",
                "temperature": 0.2,
                "min_summary_length": 100,
                "max_summary_length": 1000,
                "fallback_to_extractive": False,
            }
        )
        summary = summarizer.generate_summary(group)

        assert summary is not None
        assert summary.generation_mode == "llm"
        assert summary.summary_text == llm_text
        assert len(summary.sources) == 2
        mock_post.assert_called_once()
        call_args, call_kwargs = mock_post.call_args
        assert call_args[0] == "http://localhost:11434/api/chat"
        assert call_kwargs["timeout"] == 60
        assert call_kwargs["json"]["model"] == "llama3.2"
        assert call_kwargs["json"]["stream"] is False
        assert call_kwargs["json"]["options"] == {"temperature": 0.2}

    @patch("backend.pipeline.summarization.requests.post")
    def test_ollama_error_falls_back_to_extractive(self, mock_post, monkeypatch):
        """Connection errors retry and fall back to extractive mode when enabled."""
        monkeypatch.delenv("OLLAMA_BASE_URL", raising=False)
        mock_post.side_effect = requests.ConnectionError("Ollama unreachable")
        group = _make_group()

        summarizer = ArticleSummarizer(
            {
                "model": "ollama/llama3.2",
                "max_retries": 1,
                "min_summary_length": 50,
                "fallback_to_extractive": True,
            }
        )
        summary = summarizer.generate_summary(group)

        assert summary is not None
        assert summary.generation_mode == "extractive"
        assert "[Source" in summary.summary_text
        assert mock_post.call_count == 2

    @patch("backend.pipeline.summarization.requests.post")
    def test_ollama_error_returns_none_without_fallback(self, mock_post, monkeypatch):
        """Returns None when Ollama fails and fallback_to_extractive is False."""
        monkeypatch.delenv("OLLAMA_BASE_URL", raising=False)
        mock_resp = Mock()
        mock_resp.raise_for_status.side_effect = requests.HTTPError("500 Server Error")
        mock_post.return_value = mock_resp
        group = _make_group()

        summarizer = ArticleSummarizer(
            {
                "model": "ollama/llama3.2",
                "max_retries": 0,
                "fallback_to_extractive": False,
            }
        )
        assert summarizer.generate_summary(group) is None
        mock_post.assert_called_once()

    @patch("backend.pipeline.summarization.requests.post")
    def test_ollama_malformed_response_falls_back(self, mock_post, monkeypatch):
        """Malformed JSON payloads are handled gracefully and trigger extractive fallback."""
        monkeypatch.delenv("OLLAMA_BASE_URL", raising=False)
        mock_resp = Mock()
        mock_resp.raise_for_status = Mock()
        mock_resp.json.return_value = {"unexpected": "payload"}
        mock_post.return_value = mock_resp
        group = _make_group()

        summarizer = ArticleSummarizer(
            {
                "model": "ollama/llama3.2",
                "max_retries": 0,
                "min_summary_length": 50,
                "fallback_to_extractive": True,
            }
        )
        summary = summarizer.generate_summary(group)
        assert summary is not None
        assert summary.generation_mode == "extractive"

    def test_invalid_empty_ollama_model_name_handles_fallback(self):
        """`ollama/` with missing model name disables Ollama safely."""
        group = _make_group()
        summ_fallback = ArticleSummarizer(
            {
                "model": "ollama/",
                "min_summary_length": 50,
                "fallback_to_extractive": True,
            }
        )
        assert summ_fallback.ollama_enabled is False
        res = summ_fallback.generate_summary(group)
        assert res is not None
        assert res.generation_mode == "extractive"

        summ_no_fallback = ArticleSummarizer(
            {"model": "ollama/", "fallback_to_extractive": False}
        )
        assert summ_no_fallback.generate_summary(group) is None
