# Copyright (C) 2026 Talk-Less Contributors
# SPDX-License-Identifier: AGPL-3.0-or-later

"""
News Pipeline Package

This package contains the core news processing pipeline:
- Ingestion: Fetching articles from configured sources
- Comparison: Grouping and comparing articles by topic
- Summarization: Generating transformative summaries with citations
- Bias Detection: Identifying and documenting bias patterns
"""

__all__ = [
    "ArticleIngester",
    "ArticleComparer",
    "ArticleSummarizer",
    "BiasDetector",
]
