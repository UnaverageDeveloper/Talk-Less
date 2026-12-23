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
from typing import Any, Dict, List, Optional, Pattern, Sequence, Set, Tuple

import yaml

from .comparison import ArticleGroup
from .ingestion import Article

logger = logging.getLogger(__name__)

_CONFIDENCE_RANK = {"none": 0, "low": 1, "medium": 2, "high": 3}

_DEFAULT_STRONG_WORDS = (
    "shocking",
    "stunning",
    "outrage",
    "bombshell",
    "explosive",
)

_DEFAULT_CONTEXT_MARKERS = (
    "compared to",
    "baseline",
    "previous",
    "last year",
    "up from",
    "down from",
    "average",
)

_STAT_CLAIM_RE = re.compile(
    r"\b\d+(?:\.\d+)?\s*(?:%|percent\b)"
    r"|\b(?:poll|survey)\s+(?:finds|found|shows|showed|indicates|indicated)\b"
    r"|\b(?:doubled|tripled|quadrupled|halved|skyrocketed|plummeted|surged|plunged)\s+(?:by|to|in)\b"
    r"|\b\d+(?:\.\d+)?\s*times\s+(?:more|less|higher|lower|likely|larger|smaller|greater)\b",
    re.IGNORECASE,
)


def _phrase_pattern(phrase: str) -> Pattern[str]:
    """Compile a case-insensitive word-boundary pattern for a literal phrase."""
    escaped = re.escape(phrase.strip())
    return re.compile(rf"(?<!\w){escaped}(?!\w)", re.IGNORECASE)


def _any_phrase_in_text(phrases: Sequence[str], text: str) -> bool:
    """Return True if any literal phrase matches with word boundaries in text."""
    return any(_phrase_pattern(p).search(text) for p in phrases if p and p.strip())


def _mask_double_quoted_text(text: str) -> str:
    """Replace double-quoted spans with spaces of equal length to keep indices aligned."""
    return re.sub(
        r'["\u201c][^"\u201d]{1,400}["\u201d]',
        lambda match: " " * len(match.group(0)),
        text,
    )


def _is_excluded_context(
    text: str,
    start: int,
    end: int,
    exclude_patterns: Sequence[str],
    window_chars: int = 80,
) -> bool:
    """Return True if match neighborhood triggers any literal-use exclusion regex."""
    if not exclude_patterns:
        return False
    ctx_start = max(0, start - window_chars)
    ctx_end = min(len(text), end + window_chars)
    snippet = text[ctx_start:ctx_end]
    for raw_pat in exclude_patterns:
        try:
            if re.search(raw_pat, snippet, re.IGNORECASE):
                return True
        except re.error as exc:
            logger.warning(f"Invalid exclude_context regex '{raw_pat}': {exc}")
    return False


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
            f"Initialized BiasDetector with {len(self.loaded_words)} loaded words, "
            f"{len(self.attribution_patterns)} attribution patterns, "
            f"{len(self.framing_patterns)} framing rules, and "
            f"{len(self.omission_flags)} omission flags"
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

    def _snippet(self, text: str, start: int, end: int) -> str:
        """Extract a short surrounding text snippet for transparency examples."""
        snip_start = max(0, start - self.context_window)
        snip_end = min(len(text), end + self.context_window)
        return f"...{text[snip_start:snip_end]}..."

    def _resolve_rules_override(
        self, rules_override: Optional[Dict[str, Any]]
    ) -> Optional[List[Dict[str, Any]]]:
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

    def _resolve_section_override(
        self,
        rules_override: Optional[Dict[str, Any]],
        key: str,
        default_rules: List[Dict[str, Any]],
    ) -> Optional[List[Dict[str, Any]]]:
        """Determine which rules to run for a non-loaded section under override."""
        if rules_override is None:
            return default_rules
        if key not in rules_override:
            return None
        value = rules_override[key]
        if isinstance(value, list):
            return value
        return default_rules if value else None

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

        attr_rules = self._resolve_section_override(
            rules_override, "attribution_issues", self.attribution_patterns
        )
        if attr_rules is not None:
            attribution_indicators = self._check_attribution(
                article, attribution_patterns=attr_rules
            )
            if attribution_indicators:
                indicators.extend(attribution_indicators)
                scores["attribution_issues"] = len(attribution_indicators)

        framing_rules = self._resolve_section_override(
            rules_override, "framing_patterns", self.framing_patterns
        )
        if framing_rules is not None:
            framing_indicators = self._check_framing(
                article, framing_patterns=framing_rules
            )
            if framing_indicators:
                indicators.extend(framing_indicators)
                scores["framing_patterns"] = len(framing_indicators)

        omission_rules = self._resolve_section_override(
            rules_override, "omission_flags", self.omission_flags
        )
        if omission_rules is not None:
            omission_indicators = self._check_omissions(
                article, omission_flags=omission_rules
            )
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
        loaded_words: Optional[List[Dict[str, Any]]] = None,
    ) -> List[BiasIndicator]:
        """Check for emotionally loaded language with word-boundary and context checks."""
        if not article.content and not article.title:
            return []

        words_to_check = self.loaded_words if loaded_words is None else loaded_words
        indicators: List[BiasIndicator] = []
        text = f"{article.title} {article.content or ''}".strip()

        for word_rule in words_to_check:
            word = str(word_rule.get("word", "")).strip()
            if not word:
                continue
            category = word_rule.get("category", "unknown")
            rationale = word_rule.get("rationale", "")
            exclude_context = word_rule.get("exclude_context") or []

            pattern = _phrase_pattern(word)
            matches = [
                m
                for m in pattern.finditer(text)
                if not _is_excluded_context(text, m.start(), m.end(), exclude_context)
            ]

            if matches:
                examples = [
                    self._snippet(text, m.start(), m.end()) for m in matches[:3]
                ]
                indicators.append(
                    BiasIndicator(
                        indicator_type="loaded_language",
                        description=f"Emotionally loaded word: '{word.lower()}'",
                        confidence="medium",
                        examples=examples,
                        category=category,
                        rationale=rationale,
                    )
                )

        return indicators

    def _check_attribution(
        self,
        article: Article,
        attribution_patterns: Optional[List[Dict[str, Any]]] = None,
    ) -> List[BiasIndicator]:
        """Check quality of source attribution using word-boundary matching."""
        if not article.content:
            return []

        rules_to_check = (
            self.attribution_patterns
            if attribution_patterns is None
            else attribution_patterns
        )
        indicators: List[BiasIndicator] = []
        text = article.content

        for attr_rule in rules_to_check:
            pattern = str(attr_rule.get("pattern", "")).strip()
            if not pattern:
                continue
            category = attr_rule.get("category") or attr_rule.get("issue", "")
            rationale = attr_rule.get("rationale", "")

            matches = list(_phrase_pattern(pattern).finditer(text))
            if matches:
                examples = [
                    self._snippet(text, m.start(), m.end()) for m in matches[:3]
                ]
                indicators.append(
                    BiasIndicator(
                        indicator_type="attribution_issue",
                        description=f"Weak attribution: '{pattern}' ({category})",
                        confidence="medium",
                        examples=examples,
                        category=category,
                        rationale=rationale,
                    )
                )

        return indicators

    def _find_pattern_examples(
        self, text: str, patterns: Sequence[str], limit: int = 3
    ) -> Tuple[List[str], List[str]]:
        """Collect matched phrases and snippets for word-boundary phrase patterns."""
        matched_phrases: List[str] = []
        examples: List[str] = []
        for phrase in patterns:
            if not phrase or not phrase.strip():
                continue
            match = _phrase_pattern(phrase).search(text)
            if match:
                matched_phrases.append(phrase)
                if len(examples) < limit:
                    examples.append(self._snippet(text, match.start(), match.end()))
        return matched_phrases, examples

    def _check_one_sided_quotes(
        self, article: Article, rule: Dict[str, Any]
    ) -> Optional[BiasIndicator]:
        """Flag substantive articles attributing stance claims to only one camp."""
        content = article.content or ""
        min_words = int(rule.get("min_words", 50))
        if len(content.split()) < min_words:
            return None

        camp_pairs = rule.get("camp_pairs") or []
        verbs = rule.get("attribution_verbs") or []
        balance_markers = rule.get("balance_markers") or []
        if not camp_pairs or not verbs:
            return None
        if _any_phrase_in_text(balance_markers, content):
            return None

        verb_group = "|".join(re.escape(v) for v in verbs if v)
        for pair in camp_pairs:
            side_a = pair.get("side_a") or []
            side_b = pair.get("side_b") or []
            if not side_a or not side_b:
                continue

            a_group = "|".join(re.escape(t) for t in side_a if t)
            b_group = "|".join(re.escape(t) for t in side_b if t)
            a_re = re.compile(
                rf"(?<!\w)(?:{a_group})\s+(?:{verb_group})(?!\w)", re.IGNORECASE
            )
            b_re = re.compile(
                rf"(?<!\w)(?:{b_group})\s+(?:{verb_group})(?!\w)", re.IGNORECASE
            )
            match_a = a_re.search(content)
            match_b = b_re.search(content)
            if bool(match_a) != bool(match_b):
                hit = match_a if match_a is not None else match_b
                assert hit is not None
                return BiasIndicator(
                    indicator_type="framing_issue",
                    description=(
                        f"One-sided stance attribution ('{hit.group(0)}') "
                        "without opposing camp or rebuttal markers"
                    ),
                    confidence=str(rule.get("confidence", "medium")),
                    examples=[self._snippet(content, hit.start(), hit.end())],
                    category=rule.get("category", "one_sided_framing"),
                    rationale=rule.get(
                        "rationale", "May indicate one-sided framing bias"
                    ),
                )
        return None

    def _check_framing(
        self,
        article: Article,
        framing_patterns: Optional[List[Dict[str, Any]]] = None,
    ) -> List[BiasIndicator]:
        """Check for biased framing using configured framing_patterns rules."""
        if not article.content and not article.title:
            return []

        rules_to_check = (
            self.framing_patterns if framing_patterns is None else framing_patterns
        )
        if not rules_to_check:
            return []

        indicators: List[BiasIndicator] = []
        title = article.title or ""
        content = article.content or ""
        full_text = f"{title} {content}".strip()

        for rule in rules_to_check:
            rule_id = rule.get("indicator", "")
            category = rule.get("category") or rule_id or "framing"
            rationale = rule.get("rationale", "")
            confidence = str(rule.get("confidence", "low"))

            if rule_id == "misleading_headline":
                if not title or not content:
                    continue
                opening_limit = int(rule.get("opening_words", 100))
                opening = " ".join(content.split()[:opening_limit])
                strong_words = rule.get("strong_words") or _DEFAULT_STRONG_WORDS
                title_hits = [
                    w for w in strong_words if _phrase_pattern(w).search(title)
                ]
                opening_hits = {
                    w for w in title_hits if _phrase_pattern(w).search(opening)
                }
                missing = [w for w in title_hits if w not in opening_hits]
                if missing:
                    indicators.append(
                        BiasIndicator(
                            indicator_type="framing_issue",
                            description=(
                                "Headline uses strong language not found in "
                                f"article opening: {', '.join(missing[:3])}"
                            ),
                            confidence=confidence,
                            examples=[title],
                            category=category,
                            rationale=rationale
                            or "May indicate clickbait or emphasis bias",
                        )
                    )

            elif rule_id == "sensational_headline":
                if not title:
                    continue
                patterns = rule.get("patterns") or []
                matched_phrases, _ = self._find_pattern_examples(title, patterns)
                allowlist: Set[str] = {
                    str(w).upper() for w in (rule.get("caps_allowlist") or [])
                }
                min_caps = int(rule.get("min_all_caps_words", 2))
                caps_words = [
                    tok
                    for tok in re.findall(r"\b[A-Z]{2,}\b", title)
                    if tok not in allowlist
                ]
                if matched_phrases or len(caps_words) >= min_caps:
                    reasons: List[str] = []
                    if matched_phrases:
                        reasons.append(f"cue '{matched_phrases[0]}'")
                    if len(caps_words) >= min_caps:
                        reasons.append(
                            f"ALL-CAPS emphasis ({', '.join(caps_words[:3])})"
                        )
                    indicators.append(
                        BiasIndicator(
                            indicator_type="framing_issue",
                            description=f"Sensational headline pattern: {'; '.join(reasons)}",
                            confidence=confidence,
                            examples=[title],
                            category=category,
                            rationale=rationale,
                        )
                    )

            elif rule_id == "one_sided_quotes":
                if content:
                    one_sided = self._check_one_sided_quotes(article, rule)
                    if one_sided:
                        indicators.append(one_sided)

            elif rule.get("patterns"):
                if rule_id == "opinion_in_news":
                    target_text = _mask_double_quoted_text(content)
                    snippet_source = content
                else:
                    target_text = full_text
                    snippet_source = full_text
                if not target_text:
                    continue
                matched_phrases, _ = self._find_pattern_examples(
                    target_text, rule["patterns"]
                )
                if matched_phrases:
                    examples: List[str] = []
                    for phrase in matched_phrases[:3]:
                        match = _phrase_pattern(phrase).search(target_text)
                        if match:
                            examples.append(
                                self._snippet(
                                    snippet_source, match.start(), match.end()
                                )
                            )
                    label = rule_id.replace("_", " ") if rule_id else category
                    indicators.append(
                        BiasIndicator(
                            indicator_type="framing_issue",
                            description=(
                                f"Framing pattern ({label}): '{matched_phrases[0]}'"
                            ),
                            confidence=confidence,
                            examples=examples,
                            category=category,
                            rationale=rationale,
                        )
                    )

        return indicators

    def _check_omissions(
        self,
        article: Article,
        omission_flags: Optional[List[Dict[str, Any]]] = None,
    ) -> List[BiasIndicator]:
        """Check omission heuristics configured in bias_indicators.yaml."""
        if not article.content:
            return []

        rules_to_check = (
            self.omission_flags if omission_flags is None else omission_flags
        )
        if not rules_to_check:
            return []

        indicators: List[BiasIndicator] = []
        text = article.content
        word_count = len(text.split())

        for rule in rules_to_check:
            rule_id = rule.get("indicator", "")
            category = rule.get("category") or rule_id or "omission"
            rationale = rule.get("rationale", "")
            confidence = str(rule.get("confidence", "low"))

            if rule_id == "missing_context":
                stat_match = _STAT_CLAIM_RE.search(text)
                if not stat_match:
                    continue
                context_markers = (
                    rule.get("context_markers") or _DEFAULT_CONTEXT_MARKERS
                )
                attr_markers = rule.get("attribution_markers") or ()
                has_context = _any_phrase_in_text(context_markers, text) or bool(
                    re.search(r"\bfrom\s+\d", text, re.IGNORECASE)
                )
                has_attr = (
                    _any_phrase_in_text(attr_markers, text) if attr_markers else True
                )
                if not has_context:
                    desc = (
                        "Statistical or polling claim without baseline or source context"
                        if not has_attr
                        else "Statistical or polling claim without baseline comparison"
                    )
                    indicators.append(
                        BiasIndicator(
                            indicator_type="omission_flag",
                            description=desc,
                            confidence=confidence,
                            examples=[
                                self._snippet(
                                    text, stat_match.start(), stat_match.end()
                                )
                            ],
                            category=category,
                            rationale=rationale
                            or "Statistical claims benefit from historical or baseline context",
                        )
                    )

            elif rule_id == "missing_counterargument":
                min_words = int(rule.get("min_words", 35))
                if word_count < min_words:
                    continue
                claim_markers = rule.get("claim_markers") or []
                counter_markers = rule.get("counter_markers") or []
                matched_claims, examples = self._find_pattern_examples(
                    text, claim_markers
                )
                if matched_claims and not _any_phrase_in_text(counter_markers, text):
                    indicators.append(
                        BiasIndicator(
                            indicator_type="omission_flag",
                            description=(
                                f"Strong claim ('{matched_claims[0]}') without "
                                "counter-perspective markers"
                            ),
                            confidence=confidence,
                            examples=examples,
                            category=category,
                            rationale=rationale,
                        )
                    )

            elif rule_id == "missing_outcome":
                pred_markers = rule.get("prediction_markers") or []
                past_markers = rule.get("past_markers") or []
                outcome_markers = rule.get("outcome_markers") or []
                matched_preds, examples = self._find_pattern_examples(
                    text, pred_markers
                )
                if (
                    matched_preds
                    and _any_phrase_in_text(past_markers, text)
                    and not _any_phrase_in_text(outcome_markers, text)
                ):
                    indicators.append(
                        BiasIndicator(
                            indicator_type="omission_flag",
                            description=(
                                f"Past pledge or forecast ('{matched_preds[0]}') "
                                "without outcome follow-up"
                            ),
                            confidence=confidence,
                            examples=examples,
                            category=category,
                            rationale=rationale,
                        )
                    )

            elif rule_id == "missing_right_of_reply":
                min_words = int(rule.get("min_words", 40))
                if word_count < min_words:
                    continue
                allegation_markers = rule.get("allegation_markers") or []
                reply_markers = rule.get("reply_markers") or []
                exclude_context = rule.get("exclude_context") or []
                filtered_allegations: List[str] = []
                filtered_examples: List[str] = []
                for phrase in allegation_markers:
                    if not phrase or not phrase.strip():
                        continue
                    match = _phrase_pattern(phrase).search(text)
                    if match and not _is_excluded_context(
                        text, match.start(), match.end(), exclude_context
                    ):
                        filtered_allegations.append(phrase)
                        if len(filtered_examples) < 3:
                            filtered_examples.append(
                                self._snippet(text, match.start(), match.end())
                            )
                if filtered_allegations and not _any_phrase_in_text(
                    reply_markers, text
                ):
                    indicators.append(
                        BiasIndicator(
                            indicator_type="omission_flag",
                            description=(
                                f"Allegation ('{filtered_allegations[0]}') without "
                                "noted response or comment attempt"
                            ),
                            confidence=confidence,
                            examples=filtered_examples,
                            category=category,
                            rationale=rationale,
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
