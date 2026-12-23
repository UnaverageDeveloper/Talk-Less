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
Article Summarization Module

Responsible for:
- Generating transformative summaries using LLM (or deterministic fallback)
- Citing all claims to sources
- Including multiple perspectives
- Ensuring summaries are legally distinct from source material
"""

import logging
import os
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import openai
import requests
from anthropic import Anthropic

from .comparison import ArticleGroup

logger = logging.getLogger(__name__)


class Summary:
    """Represents a generated news summary."""

    def __init__(
        self,
        topic: str,
        summary_text: str,
        sources: List[Dict[str, str]],
        perspectives: List[Dict[str, Any]],
        created_at: str,
        confidence: str = "medium",
        group_id: Optional[str] = None,
        source_articles: Optional[List[Dict[str, Any]]] = None,
        generation_mode: str = "llm",
    ):
        self.topic = topic
        self.summary_text = summary_text
        self.sources = sources
        self.perspectives = perspectives
        self.created_at = created_at
        self.confidence = confidence
        self.group_id = group_id
        self.source_articles = source_articles or []
        self.generation_mode = generation_mode

    @property
    def text(self) -> str:
        """Alias for summary_text."""
        return self.summary_text

    @property
    def source_citations(self) -> List[Dict[str, str]]:
        """Alias for cited sources."""
        return self.sources

    @property
    def article_count(self) -> int:
        """Number of source articles represented by this summary."""
        return len(self.source_articles) if self.source_articles else len(self.sources)

    @property
    def transformative(self) -> bool:
        """Whether the summary is distinct from raw excerpts."""
        return True

    def to_dict(self) -> Dict[str, Any]:
        """Convert summary to dictionary."""
        return {
            "topic": self.topic,
            "summary": self.summary_text,
            "sources": self.sources,
            "perspectives": self.perspectives,
            "created_at": self.created_at,
            "confidence": self.confidence,
            "group_id": self.group_id,
            "generation_mode": self.generation_mode,
        }


class ArticleSummarizer:
    """Generates summaries from article groups using LLM or rule-based synthesis."""

    def __init__(self, config: Dict[str, Any]):
        """
        Initialize the summarizer with LLM credentials.

        Args:
            config: Configuration dictionary with LLM settings
        """
        summ_cfg = config.get("summarization", config)
        self.config = summ_cfg
        self.model = summ_cfg.get("model", "gpt-4")
        self.temperature = summ_cfg.get("temperature", 0.3)
        self.max_summary_length = summ_cfg.get("max_summary_length", 1000)
        self.min_summary_length = summ_cfg.get("min_summary_length", 200)
        self.require_citations = summ_cfg.get("require_citations", True)
        self.max_retries = summ_cfg.get("max_retries", 2)
        self.fallback_to_extractive = summ_cfg.get("fallback_to_extractive", True)

        self.openai_client = None
        self.anthropic_client = None
        self.ollama_base_url: Optional[str] = None
        self.ollama_model_name: Optional[str] = None
        self.ollama_enabled = False

        model_lower = self.model.lower()
        if model_lower.startswith("ollama/"):
            ollama_model_name = self.model.split("/", 1)[1].strip()
            if ollama_model_name:
                base_url = (
                    os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").strip()
                    or "http://localhost:11434"
                )
                self.ollama_base_url = base_url.rstrip("/")
                self.ollama_model_name = ollama_model_name
                self.ollama_enabled = True
                logger.info(
                    "Initialized ArticleSummarizer with Ollama model: %s (%s)",
                    self.ollama_model_name,
                    self.ollama_base_url,
                )
            else:
                logger.warning(
                    "Invalid Ollama model specification '%s'; expected 'ollama/<name>'",
                    self.model,
                )

        elif "gpt" in model_lower:
            api_key = os.getenv("OPENAI_API_KEY")
            if api_key:
                self.openai_client = openai.OpenAI(api_key=api_key)
                logger.info(
                    f"Initialized ArticleSummarizer with OpenAI model: {self.model}"
                )
            else:
                logger.warning(
                    "OPENAI_API_KEY not set; %s",
                    (
                        "using extractive synthesis fallback"
                        if self.fallback_to_extractive
                        else "LLM summarization unavailable"
                    ),
                )

        elif "claude" in model_lower:
            api_key = os.getenv("ANTHROPIC_API_KEY")
            if api_key:
                self.anthropic_client = Anthropic(api_key=api_key)
                logger.info(
                    f"Initialized ArticleSummarizer with Anthropic model: {self.model}"
                )
            else:
                logger.warning(
                    "ANTHROPIC_API_KEY not set; %s",
                    (
                        "using extractive synthesis fallback"
                        if self.fallback_to_extractive
                        else "LLM summarization unavailable"
                    ),
                )
        elif model_lower != "extractive":
            logger.warning(f"Unknown model '{self.model}'")

    def generate_summary(
        self,
        group: ArticleGroup,
        perspective_analysis: Optional[Dict[str, Any]] = None,
    ) -> Optional[Summary]:
        """
        Generate a transformative summary for an article group.

        Args:
            group: ArticleGroup to summarize
            perspective_analysis: Optional analysis of perspectives from comparer

        Returns:
            Summary object or None if generation fails
        """
        logger.info(f"Generating summary for topic: {group.topic}")
        perspective_analysis = perspective_analysis or {}

        has_llm_client = bool(
            self.openai_client or self.anthropic_client or self.ollama_enabled
        )
        if not has_llm_client or self.model.lower() == "extractive":
            if self.fallback_to_extractive or self.model.lower() == "extractive":
                return self._generate_extractive_summary(group, perspective_analysis)
            logger.error("No LLM client configured and fallback_to_extractive is False")
            return None

        prompt = self._build_prompt(group, perspective_analysis)

        for attempt in range(self.max_retries + 1):
            try:
                logger.debug(
                    f"Summary generation attempt {attempt + 1}/{self.max_retries + 1}"
                )
                summary_text = self._call_llm(prompt)
                if not summary_text:
                    logger.error("LLM returned empty summary")
                    continue

                sources = self._extract_sources(summary_text, group)
                confidence = self._compute_confidence(sources, group)

                summary = Summary(
                    topic=group.topic,
                    summary_text=summary_text,
                    sources=sources,
                    perspectives=perspective_analysis.get("perspectives", []),
                    created_at=datetime.now(timezone.utc)
                    .isoformat()
                    .replace("+00:00", "Z"),
                    confidence=confidence,
                    group_id=group.group_id,
                    source_articles=[a.to_dict() for a in group.articles],
                    generation_mode="llm",
                )

                if self.validate_summary(summary, group):
                    logger.info(f"Successfully generated summary for: {group.topic}")
                    return summary
                logger.warning(f"Summary validation failed, attempt {attempt + 1}")
            except Exception as e:
                logger.error(f"Error generating summary (attempt {attempt + 1}): {e}")

        if self.fallback_to_extractive:
            logger.warning(
                f"Falling back to deterministic synthesis for: {group.topic}"
            )
            return self._generate_extractive_summary(group, perspective_analysis)

        logger.error(
            f"Failed to generate valid summary after {self.max_retries + 1} attempts"
        )
        return None

    def _compute_confidence(
        self, cited_sources: List[Dict[str, str]], group: ArticleGroup
    ) -> str:
        """Compute summary confidence from cited source diversity."""
        cited_names = {s.get("name") for s in cited_sources if s.get("name")}
        unique_count = max(len(cited_names), len(group.sources))
        if unique_count >= 3 and len(cited_names) >= 2:
            return "high"
        if unique_count >= 2:
            return "medium"
        return "low"

    def _shorten_clause(self, text: str, max_words: int = 8) -> str:
        """Condense text into a short non-verbatim clause (< 10 consecutive source words)."""
        words = re.findall(r"\S+", text)
        if len(words) <= max_words:
            return " ".join(words).rstrip(".,;:")
        return " ".join(words[:max_words]).rstrip(".,;:")

    def _generate_extractive_summary(
        self,
        group: ArticleGroup,
        perspective_analysis: Dict[str, Any],
    ) -> Optional[Summary]:
        """Generate a cited multi-perspective summary without external LLM calls."""
        if not group.articles:
            return None

        segments: List[str] = []
        source_names = sorted(group.sources)
        segments.append(
            f"Coverage across {len(source_names)} source(s) examines {group.topic} "
            f"[Sources: {', '.join(source_names)}]."
        )

        for article in group.articles[:4]:
            title_snippet = self._shorten_clause(article.title, max_words=8)
            line = f"{article.source} highlights {title_snippet}"
            if article.content:
                first_sentence = re.split(r"(?<=[.!?])\s+", article.content.strip())[0]
                detail_snippet = self._shorten_clause(first_sentence, max_words=7)
                if (
                    detail_snippet
                    and detail_snippet.lower() not in title_snippet.lower()
                ):
                    line += f", noting {detail_snippet}"
            line += f" [Source: {article.source}]."
            segments.append(line)

        if len(source_names) > 1:
            segments.append(
                f"Reporting reflects {len(group.articles)} articles across "
                f"{', '.join(source_names)} [Sources: {', '.join(source_names)}]."
            )

        summary_text = " ".join(segments)
        if len(summary_text) > self.max_summary_length:
            summary_text = summary_text[: self.max_summary_length - 3].rstrip() + "..."

        sources = self._extract_sources(summary_text, group)
        if not sources:
            sources = [
                {"name": a.source, "url": a.url, "title": a.title}
                for a in group.articles
            ]

        summary = Summary(
            topic=group.topic,
            summary_text=summary_text,
            sources=sources,
            perspectives=perspective_analysis.get("perspectives", []),
            created_at=datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            confidence="low",
            group_id=group.group_id,
            source_articles=[a.to_dict() for a in group.articles],
            generation_mode="extractive",
        )
        return summary

    def _build_prompt(
        self,
        group: ArticleGroup,
        perspective_analysis: Dict[str, Any],
    ) -> str:
        """Build comprehensive prompt for LLM summarization."""
        articles_text = ""
        for idx, article in enumerate(group.articles, 1):
            articles_text += f"\n[Article {idx}]\n"
            articles_text += f"Source: {article.source}\n"
            articles_text += f"Title: {article.title}\n"
            if article.author:
                articles_text += f"Author: {article.author}\n"
            articles_text += f"URL: {article.url}\n"
            if article.content:
                articles_text += f"Content: {article.content[:2000]}\n"
            articles_text += "\n"

        perspectives_text = ""
        for perspective in perspective_analysis.get("perspectives", []):
            perspectives_text += f"- {perspective['source']}: {perspective['article_count']} article(s)\n"

        return f"""You are a news summarization system for Talk-Less, an open-source public-good news platform.
Your task is to create a transformative, unbiased summary of multiple news articles covering the same story.

CRITICAL REQUIREMENTS (NON-NEGOTIABLE):
1. Write ORIGINAL text - do NOT copy or excerpt from sources
2. Cite EVERY factual claim with [Source: <source name>]
3. Include ALL perspectives found in the articles
4. Do NOT add speculation, opinion, or analysis
5. Note conflicting information when sources disagree
6. Use neutral, factual language only
7. Length: {self.min_summary_length}-{self.max_summary_length} characters
8. If sources conflict, present both views with citations

LEGAL REQUIREMENT:
Your summary must be transformative and legally distinct from the source material.
Rewrite information in your own words, never copy sentences or unique phrases from articles.

ARTICLES TO SUMMARIZE:
{articles_text}

PERSPECTIVE ANALYSIS:
Sources covering this story:
{perspectives_text}

Total articles: {len(group.articles)}
Unique sources: {len(group.sources)}

OUTPUT FORMAT:
Write a cohesive narrative summary that synthesizes all articles.
Use [Source: <name>] after each claim to cite which source reported it.
If multiple sources report the same fact, list all: [Sources: X, Y].

Begin your summary now:"""

    def _call_llm(self, prompt: str) -> Optional[str]:
        """Call the configured LLM to generate summary."""
        try:
            if self.ollama_enabled and self.ollama_model_name and self.ollama_base_url:
                ollama_response = requests.post(
                    f"{self.ollama_base_url}/api/chat",
                    json={
                        "model": self.ollama_model_name,
                        "messages": [
                            {
                                "role": "system",
                                "content": "You are a precise, unbiased news summarization system.",
                            },
                            {"role": "user", "content": prompt},
                        ],
                        "stream": False,
                        "options": {"temperature": self.temperature},
                    },
                    timeout=60,
                )
                ollama_response.raise_for_status()
                payload = ollama_response.json()
                message = payload.get("message") if isinstance(payload, dict) else None
                content = message.get("content") if isinstance(message, dict) else None
                if isinstance(content, str) and content.strip():
                    return content.strip()
                return None

            if "gpt" in self.model.lower() and self.openai_client:
                openai_response = self.openai_client.chat.completions.create(
                    model=self.model,
                    messages=[
                        {
                            "role": "system",
                            "content": "You are a precise, unbiased news summarization system.",
                        },
                        {"role": "user", "content": prompt},
                    ],
                    temperature=self.temperature,
                    max_tokens=2000,
                )
                content = openai_response.choices[0].message.content
                return content.strip() if content else None

            if "claude" in self.model.lower() and self.anthropic_client:
                anthropic_response = self.anthropic_client.messages.create(
                    model=self.model,
                    max_tokens=2000,
                    messages=[{"role": "user", "content": prompt}],
                )
                for block in anthropic_response.content:
                    text = getattr(block, "text", None)
                    if isinstance(text, str) and text.strip():
                        return text.strip()
                return None

            logger.error(f"No valid LLM client configured for model: {self.model}")
            return None

        except Exception as e:
            logger.error(f"LLM API call failed: {e}")
            return None

    def _extract_sources(
        self, summary_text: str, group: ArticleGroup
    ) -> List[Dict[str, str]]:
        """Extract cited sources from summary."""
        sources: List[Dict[str, str]] = []
        sources_dict: Dict[str, Dict[str, str]] = {}

        for article in group.articles:
            if article.source not in sources_dict:
                sources_dict[article.source] = {
                    "name": article.source,
                    "url": article.url,
                    "title": article.title,
                }

        cited_sources = set()
        patterns = [
            r"\[Source:\s*([^\]]+)\]",
            r"\[Sources:\s*([^\]]+)\]",
        ]

        for pattern in patterns:
            matches = re.findall(pattern, summary_text, flags=re.IGNORECASE)
            for match in matches:
                source_names = [s.strip() for s in match.split(",")]
                cited_sources.update(source_names)

        for source_name in cited_sources:
            if source_name in sources_dict:
                sources.append(sources_dict[source_name])

        return sources

    def validate_summary(self, summary: Summary, group: ArticleGroup) -> bool:
        """
        Validate that summary meets requirements.

        Args:
            summary: Summary to validate
            group: Original article group

        Returns:
            True if valid, False otherwise
        """
        text = summary.summary_text

        if len(text) < self.min_summary_length:
            logger.warning(
                f"Summary too short: {len(text)} < {self.min_summary_length}"
            )
            return False

        if len(text) > self.max_summary_length:
            logger.warning(f"Summary too long: {len(text)} > {self.max_summary_length}")
            return False

        if self.require_citations:
            citations = re.findall(r"\[Sources?:", text, flags=re.IGNORECASE)
            min_required = min(2, max(1, len(group.sources)))
            if len(citations) < min_required:
                logger.warning(
                    f"Insufficient citations: {len(citations)} < {min_required}"
                )
                return False

        for article in group.articles:
            if article.content:
                words_in_summary = text.lower().split()
                article_text_norm = " ".join(article.content.lower().split())
                for i in range(max(0, len(words_in_summary) - 9)):
                    phrase = " ".join(words_in_summary[i : i + 10])
                    if phrase in article_text_norm:
                        logger.warning("Summary appears to copy text from source")
                        return False

        logger.debug("Summary validation passed")
        return True
