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
Article Comparison Module

Responsible for:
- Grouping articles by topic/event using embeddings (or TF-IDF fallback)
- Identifying perspective differences
- Detecting coverage gaps across sources
"""

import hashlib
import logging
from collections import defaultdict
from typing import Any, Dict, List, Optional, Set, Tuple

import numpy as np
from sklearn.cluster import DBSCAN, AgglomerativeClustering
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

try:
    from sentence_transformers import SentenceTransformer
except ImportError:  # Optional ML extra
    SentenceTransformer = None

from .ingestion import Article

logger = logging.getLogger(__name__)


class ArticleGroup:
    """Represents a group of articles covering the same story."""

    def __init__(self, topic: str, articles: List[Article]):
        self.topic = topic
        self.articles = articles
        self.sources = self._extract_sources()
        self.group_id = self._generate_id()

    @property
    def article_count(self) -> int:
        """Number of articles in this group."""
        return len(self.articles)

    @property
    def source_count(self) -> int:
        """Number of unique sources in this group."""
        return len(self.sources)

    def _extract_sources(self) -> Set[str]:
        """Extract unique sources in this group."""
        return {article.source for article in self.articles}

    def _generate_id(self) -> str:
        """Generate deterministic ID for the group."""
        article_ids = sorted(article.article_id for article in self.articles)
        content = "|".join(article_ids)
        return hashlib.md5(content.encode(), usedforsecurity=False).hexdigest()

    def to_dict(self) -> Dict[str, Any]:
        """Convert group to dictionary."""
        return {
            "group_id": self.group_id,
            "topic": self.topic,
            "article_count": self.article_count,
            "source_count": self.source_count,
            "sources": list(self.sources),
            "articles": [article.to_dict() for article in self.articles],
        }


class ArticleComparer:
    """Compares and groups articles by topic using embeddings."""

    def __init__(self, config: Dict[str, Any]):
        """
        Initialize the comparer.

        Args:
            config: Configuration dictionary with comparison settings
        """
        comparison_cfg = config.get("comparison", config)
        self.config = comparison_cfg
        self.similarity_threshold = comparison_cfg.get("similarity_threshold", 0.7)
        self.tfidf_similarity_threshold = comparison_cfg.get(
            "tfidf_similarity_threshold", 0.20
        )
        self.clustering_method = str(
            comparison_cfg.get("clustering_method", "agglomerative")
        ).lower()
        if self.clustering_method not in {"agglomerative", "dbscan"}:
            raise ValueError(
                f"Unsupported clustering_method: {self.clustering_method!r} "
                "(expected 'agglomerative' or 'dbscan')"
            )
        self.clustering_linkage = str(
            comparison_cfg.get("clustering_linkage", "complete")
        ).lower()
        if self.clustering_linkage not in {"average", "complete"}:
            raise ValueError(
                f"Unsupported clustering_linkage: {self.clustering_linkage!r} "
                "(expected 'average' or 'complete')"
            )
        self.min_articles_per_group = comparison_cfg.get("min_articles_per_group", 2)
        self.max_articles_per_group = comparison_cfg.get("max_articles_per_group", 10)
        self.embedding_model_name = comparison_cfg.get(
            "embedding_model", "all-MiniLM-L6-v2"
        )
        self.embedding_model = None
        self._model_load_attempted = False

        logger.info(
            f"Initialized ArticleComparer (model={self.embedding_model_name}, "
            f"method={self.clustering_method}, linkage={self.clustering_linkage}, "
            f"threshold={self.similarity_threshold}, "
            f"tfidf_threshold={self.tfidf_similarity_threshold})"
        )

    def _get_embedding_model(self) -> Optional[Any]:
        """Lazy-load SentenceTransformer if available and configured."""
        if self.embedding_model_name == "tfidf":
            return None
        if self.embedding_model is not None:
            return self.embedding_model
        if self._model_load_attempted:
            return None

        self._model_load_attempted = True
        if SentenceTransformer is None:
            logger.info(
                "sentence-transformers not installed; using TF-IDF similarity backend"
            )
            return None

        try:
            logger.info(f"Loading embedding model: {self.embedding_model_name}")
            self.embedding_model = SentenceTransformer(self.embedding_model_name)
            return self.embedding_model
        except Exception as e:
            logger.warning(
                f"Failed to load SentenceTransformer ({e}); falling back to TF-IDF"
            )
            return None

    def _encode_texts(self, texts: List[str]) -> Tuple[np.ndarray, bool]:
        """Encode article texts and return (embeddings, used_tfidf_fallback)."""
        model = self._get_embedding_model()
        if model is not None:
            embeddings = model.encode(texts, show_progress_bar=False)
            return np.asarray(embeddings, dtype=float), False

        vectorizer = TfidfVectorizer(
            stop_words="english",
            ngram_range=(1, 1),
            sublinear_tf=True,
            max_features=5000,
        )
        try:
            matrix = vectorizer.fit_transform(texts)
        except ValueError:
            # All texts may contain only stop words or be empty
            fallback_vectorizer = TfidfVectorizer(max_features=5000)
            try:
                matrix = fallback_vectorizer.fit_transform(texts)
            except ValueError:
                return np.zeros((len(texts), 1), dtype=float), True
        return matrix.toarray(), True

    def group_by_topic(self, articles: List[Article]) -> List[ArticleGroup]:
        """
        Group articles that cover the same story using semantic similarity.

        Args:
            articles: List of articles to group

        Returns:
            List of ArticleGroup objects
        """
        if not articles:
            logger.info("No articles to group")
            return []

        if len(articles) < self.min_articles_per_group:
            logger.info(
                f"Only {len(articles)} article(s); minimum per group is "
                f"{self.min_articles_per_group}"
            )
            return []

        logger.info(f"Grouping {len(articles)} articles by topic")

        ordered_articles = sorted(articles, key=lambda a: (a.article_id, a.url))
        texts = [self._prepare_text(article) for article in ordered_articles]
        embeddings, used_tfidf = self._encode_texts(texts)

        similarity_matrix = cosine_similarity(embeddings)

        effective_threshold = self.similarity_threshold
        if used_tfidf and effective_threshold < 0.95:
            effective_threshold = min(
                effective_threshold, self.tfidf_similarity_threshold
            )

        distance_threshold = max(0.0, 1.0 - effective_threshold)
        distance_matrix = np.clip(1.0 - similarity_matrix, 0.0, 2.0)
        np.fill_diagonal(distance_matrix, 0.0)

        cluster_labels = self._fit_clusters(distance_matrix, distance_threshold)

        clusters: Dict[int, List[int]] = defaultdict(list)
        for idx, label in enumerate(cluster_labels):
            if label != -1:
                clusters[int(label)].append(idx)

        groups: List[ArticleGroup] = []
        for cluster_id in sorted(clusters):
            indices = clusters[cluster_id]
            if len(indices) >= self.min_articles_per_group:
                if len(indices) > self.max_articles_per_group:
                    logger.warning(
                        f"Cluster {cluster_id} has {len(indices)} articles, "
                        f"limiting to {self.max_articles_per_group}"
                    )
                    indices = self._select_centroid_members(
                        indices, embeddings, self.max_articles_per_group
                    )

                cluster_articles = [ordered_articles[i] for i in indices]
                cluster_embeddings = embeddings[indices]
                topic = self._identify_topic(cluster_articles, cluster_embeddings)
                group = ArticleGroup(topic=topic, articles=cluster_articles)
                groups.append(group)
                logger.debug(
                    f"Created group '{topic}' with {len(cluster_articles)} articles "
                    f"from {len(group.sources)} sources"
                )

        groups.sort(key=lambda g: g.group_id)
        logger.info(
            f"Created {len(groups)} article groups from {len(articles)} articles"
        )
        return groups

    def _fit_clusters(
        self, distance_matrix: np.ndarray, distance_threshold: float
    ) -> np.ndarray:
        """Cluster precomputed cosine distances using the configured algorithm."""
        if self.clustering_method == "dbscan":
            clusterer = DBSCAN(
                eps=distance_threshold,
                min_samples=self.min_articles_per_group,
                metric="precomputed",
            )
            return clusterer.fit_predict(distance_matrix)

        clusterer = AgglomerativeClustering(
            n_clusters=None,
            metric="precomputed",
            linkage=self.clustering_linkage,
            distance_threshold=distance_threshold,
        )
        return clusterer.fit_predict(distance_matrix)

    def _select_centroid_members(
        self,
        indices: List[int],
        embeddings: np.ndarray,
        limit: int,
    ) -> List[int]:
        """Keep the `limit` members closest to the cluster centroid deterministically."""
        cluster_embeddings = embeddings[indices]
        centroid = np.mean(cluster_embeddings, axis=0, keepdims=True)
        sims = cosine_similarity(cluster_embeddings, centroid).ravel()
        ranked = sorted(
            zip(indices, sims),
            key=lambda item: (-float(item[1]), item[0]),
        )
        return sorted(idx for idx, _ in ranked[:limit])

    def _prepare_text(self, article: Article) -> str:
        """Prepare combined article text for embedding."""
        content_preview = article.content[:500] if article.content else ""
        return f"{article.title}. {content_preview}".strip()

    def _identify_topic(
        self,
        articles: List[Article],
        embeddings: Optional[np.ndarray] = None,
    ) -> str:
        """Identify the representative topic using the article closest to cluster centroid."""
        if not articles:
            return "Unknown Topic"
        if len(articles) == 1 or embeddings is None or len(embeddings) != len(articles):
            return articles[0].title

        centroid = np.mean(embeddings, axis=0, keepdims=True)
        sims = cosine_similarity(embeddings, centroid).ravel()
        best_idx = int(np.argmax(sims))
        return articles[best_idx].title

    def compare_perspectives(
        self,
        group: ArticleGroup,
        source_metadata: Optional[Dict[str, Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        """
        Analyze perspective differences within a group.

        Args:
            group: ArticleGroup to analyze
            source_metadata: Optional mapping from source name to configured metadata

        Returns:
            Dictionary with perspective analysis
        """
        logger.info(f"Comparing perspectives for topic: {group.topic}")
        source_metadata = source_metadata or {}

        source_coverage: Dict[str, Dict[str, Any]] = {}
        for article in group.articles:
            source = article.source
            if source not in source_coverage:
                source_coverage[source] = {
                    "article_count": 0,
                    "titles": [],
                    "authors": [],
                }
            source_coverage[source]["article_count"] += 1
            source_coverage[source]["titles"].append(article.title)
            if article.author:
                source_coverage[source]["authors"].append(article.author)

        perspectives = []
        for source, data in source_coverage.items():
            meta = source_metadata.get(source, {})
            entry: Dict[str, Any] = {
                "source": source,
                "article_count": data["article_count"],
                "unique_titles": len(set(data["titles"])),
                "authors": list(set(data["authors"])),
            }
            if meta.get("documented_lean"):
                entry["documented_lean"] = meta["documented_lean"]
            perspectives.append(entry)

        analysis = {
            "topic": group.topic,
            "group_id": group.group_id,
            "source_count": len(group.sources),
            "total_articles": len(group.articles),
            "perspectives": perspectives,
            "source_diversity": (
                len(group.sources) / len(group.articles) if group.articles else 0.0
            ),
        }

        logger.debug(
            f"Perspective analysis complete: {len(perspectives)} perspectives found"
        )
        return analysis

    def find_coverage_gaps(
        self, groups: List[ArticleGroup], all_sources: Set[str]
    ) -> List[Dict[str, Any]]:
        """
        Identify stories covered by some sources but not others.

        Args:
            groups: List of article groups
            all_sources: Set of all configured source names

        Returns:
            List of coverage gap analyses
        """
        if not all_sources:
            return []

        logger.info(
            f"Finding coverage gaps across {len(all_sources)} configured sources"
        )
        gaps = []

        for group in groups:
            sources_in_group = group.sources
            missing_sources = all_sources - sources_in_group

            if missing_sources:
                gap = {
                    "topic": group.topic,
                    "group_id": group.group_id,
                    "covered_by": list(sources_in_group),
                    "missing_from": list(missing_sources),
                    "coverage_percentage": len(sources_in_group)
                    / len(all_sources)
                    * 100,
                }
                gaps.append(gap)
                logger.debug(
                    f"Gap found: '{group.topic}' missing from {len(missing_sources)} sources"
                )

        logger.info(f"Found {len(gaps)} coverage gaps")
        return gaps
