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
Bias Detection Module

Responsible for:
- Detecting bias indicators in articles using configurable rules
- Documenting bias patterns (loaded language, attribution, framing, omission)
- Summarizing group-level bias transparency metrics
- Creating transparency reports
"""

import logging
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml

from .comparison import ArticleGroup
from .ingestion import Article

logger = logging.getLogger(__name__)

_CONFIDENCE_RANK = {"none": 0, "low": 1, "medium": 2, "high": 3}


class BiasIndicator:
    """Represents a detected bias indicator."""

    def __init__(
        self,
        indicator_type: str,
        description: str,
        confidence: str,
        examples: List[str],
        category: Optional[str] = None,
        rationale: Optional[str] = None,
        context: Optional[str] = None,
    ):
        self.indicator_type = indicator_type
        self.description = description
        self.confidence = confidence
        self.examples = examples
        self.category = category
        self.rationale = rationale
        self.context = (
            context if context is not None else (examples[0] if examples else "")
        )

    def to_dict(self) -> Dict[str, Any]:
        """Convert indicator to dictionary."""
        result: Dict[str, Any] = {
            "type": self.indicator_type,
            "description": self.description,
            "confidence": self.confidence,
            "examples": self.examples,
        }
        if self.category:
            result["category"] = self.category
        if self.rationale:
            result["rationale"] = self.rationale
        return result


class BiasDetector:
    """Detects and documents bias in articles using configurable rules."""

    def __init__(self, config: Dict[str, Any], rules_file: Optional[str] = None):
        """
        Initialize the bias detector with rules.

        Args:
            config: Configuration with bias detection settings
            rules_file: Path to bias_indicators.yaml file
        """
        bias_cfg = config.get("bias_detection", config)
        self.config = bias_cfg
        self.enabled = bias_cfg.get("enabled", True)
        self.min_confidence = bias_cfg.get("min_confidence", "low")
        self.context_window = 50

        if rules_file is None:
            rules_file = str(
                Path(__file__).parent.parent / "config" / "bias_indicators.yaml"
            )

        self.rules = self._load_rules(rules_file)
        self.loaded_words = self.rules.get("loaded_words", [])
        self.attribution_patterns = self.rules.get("attribution_issues", [])
        self.framing_patterns = self.rules.get("framing_patterns", [])
        self.omission_flags = self.rules.get("omission_flags", [])
        self.weights = self.rules.get("settings", {}).get("weights", {})

        logger.info(
            f"Initialized BiasDetector with {len(self.loaded_words)} loaded words "
            f"and {len(self.attribution_patterns)} attribution patterns"
        )

    def _load_rules(self, rules_file: str) -> Dict[str, Any]:
        """Load bias detection rules from YAML file."""
        try:
            with open(rules_file, "r", encoding="utf-8") as f:
                rules = yaml.safe_load(f) or {}
            logger.debug(f"Loaded bias rules from {rules_file}")
            return rules
        except Exception as e:
            logger.error(f"Failed to load bias rules: {e}")
            return {}

    def _resolve_rules_override(
        self, rules_override: Optional[Dict[str, Any]]
    ) -> Optional[List[Dict[str, str]]]:
        """Convert optional override dict into loaded_words list if provided."""
        if not rules_override:
            return None
        if "loaded_words" in rules_override:
            return rules_override["loaded_words"]
        indicators_cfg = rules_override.get("indicators", {})
        loaded_cfg = indicators_cfg.get("loaded_language", {})
        patterns = loaded_cfg.get("patterns", [])
        if not patterns:
            return []
        description = loaded_cfg.get(
            "description", "Configured loaded language pattern"
        )
        return [
            {
                "word": pattern,
                "category": "configured_pattern",
                "rationale": description,
            }
            for pattern in patterns
        ]

    def detect_bias(
        self,
        article: Article,
        rules_override: Optional[Dict[str, Any]] = None,
    ) -> List[BiasIndicator]:
        """
        Detect bias indicators in an article.

        Args:
            article: Article to analyze
            rules_override: Optional temporary rule overrides

        Returns:
            List of detected BiasIndicator objects
        """
        if not self.enabled:
            return []

        logger.debug(f"Detecting bias in article: {article.title}")

        override_loaded = self._resolve_rules_override(rules_override)
        indicators: List[BiasIndicator] = []
        scores: Dict[str, int] = {}

        loaded_indicators = self._check_loaded_language(
            article, loaded_words=override_loaded
        )
        if loaded_indicators:
            indicators.extend(loaded_indicators)
            scores["loaded_words"] = len(loaded_indicators)

        if rules_override is None or "attribution_issues" in rules_override:
            attribution_indicators = self._check_attribution(article)
            if attribution_indicators:
                indicators.extend(attribution_indicators)
                scores["attribution_issues"] = len(attribution_indicators)

            framing_indicators = self._check_framing(article)
            if framing_indicators:
                indicators.extend(framing_indicators)
                scores["framing_patterns"] = len(framing_indicators)

            omission_indicators = self._check_omissions(article)
            if omission_indicators:
                indicators.extend(omission_indicators)
                scores["omission_flags"] = len(omission_indicators)

        total_score = sum(
            count * self.weights.get(category, 1.0)
            for category, count in scores.items()
        )

        thresholds = self.rules.get("settings", {}).get("confidence_levels", {})
        high_threshold = thresholds.get("high", 3.0)
        medium_threshold = thresholds.get("medium", 1.5)
        low_threshold = thresholds.get("low", 0.5)

        if total_score >= high_threshold:
            overall_confidence = "high"
        elif total_score >= medium_threshold:
            overall_confidence = "medium"
        elif total_score >= low_threshold:
            overall_confidence = "low"
        else:
            overall_confidence = "none"

        min_rank = _CONFIDENCE_RANK.get(str(self.min_confidence).lower(), 1)
        overall_rank = _CONFIDENCE_RANK.get(overall_confidence, 0)
        if overall_confidence != "none" and overall_rank < min_rank:
            logger.debug(
                f"Filtered out indicators: {overall_confidence} < {self.min_confidence}"
            )
            return []

        logger.debug(
            f"Found {len(indicators)} bias indicators (score: {total_score:.1f}, "
            f"confidence: {overall_confidence})"
        )
        return indicators

    def _check_loaded_language(
        self,
        article: Article,
        loaded_words: Optional[List[Dict[str, str]]] = None,
    ) -> List[BiasIndicator]:
        """Check for emotionally loaded language."""
        if not article.content and not article.title:
            return []

        words_to_check = self.loaded_words if loaded_words is None else loaded_words
        indicators: List[BiasIndicator] = []
        text = f"{article.title} {article.content or ''}".strip()
        text_lower = text.lower()

        for word_rule in words_to_check:
            word = word_rule.get("word", "").lower().strip()
            if not word:
                continue
            category = word_rule.get("category", "unknown")
            rationale = word_rule.get("rationale", "")

            pattern = r"\b" + re.escape(word) + r"\b"
            matches = list(re.finditer(pattern, text_lower))

            if matches:
                examples = []
                for match in matches[:3]:
                    start = max(0, match.start() - self.context_window)
                    end = min(len(text), match.end() + self.context_window)
                    examples.append(f"...{text[start:end]}...")

                indicators.append(
                    BiasIndicator(
                        indicator_type="loaded_language",
                        description=f"Emotionally loaded word: '{word}'",
                        confidence="medium",
                        examples=examples,
                        category=category,
                        rationale=rationale,
                    )
                )

        return indicators

    def _check_attribution(self, article: Article) -> List[BiasIndicator]:
        """Check quality of source attribution."""
        if not article.content:
            return []

        indicators: List[BiasIndicator] = []
        text = article.content.lower()

        for attr_rule in self.attribution_patterns:
            pattern = attr_rule.get("pattern", "")
            if not pattern:
                continue
            issue = attr_rule.get("issue", "")
            rationale = attr_rule.get("rationale", "")

            matches = list(re.finditer(re.escape(pattern.lower()), text))
            if matches:
                examples = []
                for match in matches[:3]:
                    start = max(0, match.start() - self.context_window)
                    end = min(len(article.content), match.end() + self.context_window)
                    examples.append(f"...{article.content[start:end]}...")

                indicators.append(
                    BiasIndicator(
                        indicator_type="attribution_issue",
                        description=f"Weak attribution: '{pattern}' ({issue})",
                        confidence="medium",
                        examples=examples,
                        category=issue,
                        rationale=rationale,
                    )
                )

        return indicators

    def _check_framing(self, article: Article) -> List[BiasIndicator]:
        """Check for biased framing based on title-body mismatch and rule heuristics."""
        if not article.content or not article.title:
            return []

        indicators: List[BiasIndicator] = []
        title_words = set(re.findall(r"[a-z]+", article.title.lower()))
        content_words = set(re.findall(r"[a-z]+", article.content.lower())[:100])

        strong_words = {"shocking", "stunning", "outrage", "bombshell", "explosive"}
        title_strong = title_words & strong_words

        if title_strong and not (title_strong & content_words):
            indicators.append(
                BiasIndicator(
                    indicator_type="framing_issue",
                    description="Headline uses strong language not found in article opening",
                    confidence="low",
                    examples=[article.title],
                    category="headline_framing",
                    rationale="May indicate clickbait or emphasis bias",
                )
            )

        return indicators

    def _check_omissions(self, article: Article) -> List[BiasIndicator]:
        """Check omission heuristics configured in bias_indicators.yaml."""
        if not article.content or not self.omission_flags:
            return []

        indicators: List[BiasIndicator] = []
        text = article.content
        text_lower = text.lower()
        configured_ids = {flag.get("indicator") for flag in self.omission_flags}

        if "missing_context" in configured_ids:
            stat_match = re.search(r"\b\d+(?:\.\d+)?\s*(?:%|percent)\b", text_lower)
            context_markers = (
                "compared to",
                "baseline",
                "previous",
                "last year",
                "up from",
                "down from",
                "average",
            )
            if stat_match and not any(
                marker in text_lower for marker in context_markers
            ):
                start = max(0, stat_match.start() - self.context_window)
                end = min(len(text), stat_match.end() + self.context_window)
                indicators.append(
                    BiasIndicator(
                        indicator_type="omission_flag",
                        description="Statistical percentage claim without baseline comparison",
                        confidence="low",
                        examples=[f"...{text[start:end]}..."],
                        category="missing_context",
                        rationale="Statistical claims benefit from historical or baseline context",
                    )
                )

        return indicators

    def summarize_group_bias(
        self,
        group: ArticleGroup,
        indicators_per_article: Dict[str, List[BiasIndicator]],
        source_metadata: Optional[Dict[str, Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        """Aggregate bias and diversity metrics for a grouped story."""
        source_metadata = source_metadata or {}
        loaded_count = 0
        unsupported_count = 0
        framing_count = 0

        for article in group.articles:
            for ind in indicators_per_article.get(article.article_id, []):
                if ind.indicator_type == "loaded_language":
                    loaded_count += 1
                elif ind.indicator_type in ("attribution_issue", "omission_flag"):
                    unsupported_count += 1
                elif ind.indicator_type == "framing_issue":
                    framing_count += 1

        perspective_balance: Dict[str, int] = {}
        for article in group.articles:
            lean = source_metadata.get(article.source, {}).get(
                "documented_lean", article.source
            )
            perspective_balance[lean] = perspective_balance.get(lean, 0) + 1

        distinct_sources = len(group.sources)
        distinct_leans = len(perspective_balance)
        if not group.articles:
            diversity_score = 0.0
        else:
            source_ratio = distinct_sources / max(len(group.articles), 2)
            lean_ratio = distinct_leans / max(min(len(group.articles), 3), 1)
            diversity_score = round(min(1.0, (source_ratio + lean_ratio) / 2.0), 2)

        flags: List[str] = []
        if distinct_sources < 2:
            flags.append("Single-source coverage")
        if distinct_leans < 2:
            flags.append("Limited perspective diversity")
        if loaded_count > 0:
            flags.append(f"{loaded_count} loaded language indicator(s) detected")
        if unsupported_count > 0:
            flags.append(f"{unsupported_count} attribution/context flag(s) detected")
        if framing_count > 0:
            flags.append(f"{framing_count} headline framing flag(s) detected")

        return {
            "loaded_language_count": loaded_count,
            "unsupported_claims_count": unsupported_count,
            "framing_issues_count": framing_count,
            "source_diversity_score": diversity_score,
            "perspective_balance": perspective_balance,
            "flags": flags,
        }

    def generate_transparency_report(
        self,
        articles: List[Article],
        indicators_per_article: Dict[str, List[BiasIndicator]],
    ) -> Dict[str, Any]:
        """Generate a transparency report on detected bias."""
        logger.info("Generating bias transparency report")

        indicator_types: Dict[str, int] = {}
        indicator_categories: Dict[str, int] = {}
        source_breakdown: Dict[str, Dict[str, int]] = {}

        for article_id, indicators in indicators_per_article.items():
            article = next((a for a in articles if a.article_id == article_id), None)
            if not article:
                continue

            source = article.source
            if source not in source_breakdown:
                source_breakdown[source] = {
                    "articles_analyzed": 0,
                    "articles_with_indicators": 0,
                    "total_indicators": 0,
                }

            source_breakdown[source]["articles_analyzed"] += 1
            if indicators:
                source_breakdown[source]["articles_with_indicators"] += 1
                source_breakdown[source]["total_indicators"] += len(indicators)

                for indicator in indicators:
                    ind_type = indicator.indicator_type
                    indicator_types[ind_type] = indicator_types.get(ind_type, 0) + 1
                    if indicator.category:
                        indicator_categories[indicator.category] = (
                            indicator_categories.get(indicator.category, 0) + 1
                        )

        report = {
            "total_articles": len(articles),
            "articles_with_indicators": len(indicators_per_article),
            "total_indicators": sum(len(v) for v in indicators_per_article.values()),
            "indicator_types": indicator_types,
            "indicator_categories": indicator_categories,
            "source_breakdown": source_breakdown,
            "rules_version": self.rules.get("version", "unknown"),
            "detection_enabled": self.enabled,
            "min_confidence_threshold": self.min_confidence,
        }

        logger.info(
            f"Transparency report complete: {report['articles_with_indicators']}/"
            f"{report['total_articles']} articles with indicators"
        )
        return report
