"""Unit tests for expanded bias detection rules and heuristics."""

import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import pytest
import yaml

from backend.pipeline.bias_detection import BiasDetector, BiasIndicator
from backend.pipeline.comparison import ArticleGroup
from backend.pipeline.ingestion import Article

RULES_PATH = Path("backend/config/bias_indicators.yaml")


def _make_article(title: str, content: str, source: str = "Source A") -> Article:
    return Article(
        title=title,
        url=f"https://example.com/{abs(hash((title, source))) % 100000}",
        source=source,
        published_at=datetime(2026, 12, 23, 12, 0, 0, tzinfo=timezone.utc),
        content=content,
    )


@pytest.fixture
def detector() -> BiasDetector:
    return BiasDetector({"enabled": True, "min_confidence": "low"}, str(RULES_PATH))


class TestRulesSchema:
    """Validate structure and transparency metadata of bias_indicators.yaml."""

    def test_all_sections_have_category_and_rationale(self):
        rules = yaml.safe_load(RULES_PATH.read_text(encoding="utf-8"))
        assert rules.get("version")
        assert "settings" in rules

        for section in (
            "loaded_words",
            "attribution_issues",
            "framing_patterns",
            "omission_flags",
        ):
            entries = rules.get(section)
            assert entries, f"{section} must not be empty"
            for entry in entries:
                category = entry.get("category")
                rationale = entry.get("rationale")
                assert (
                    category and len(category) <= 100
                ), f"Invalid category in {section}: {entry}"
                assert rationale, f"Missing rationale in {section}: {entry}"

        loaded_categories = {r["category"] for r in rules["loaded_words"]}
        assert {
            "emotional_verb",
            "emotional_noun",
            "emotional_adjective",
            "sensationalist",
            "partisan_intensifier",
        }.issubset(loaded_categories)

        attr_categories = {r["category"] for r in rules["attribution_issues"]}
        assert {
            "anonymous_sources",
            "vague_group",
            "vague_attribution",
            "unattributed_claim",
        }.issubset(attr_categories)

    def test_no_duplicate_rules_or_regex_alternatives(self):
        rules = yaml.safe_load(RULES_PATH.read_text(encoding="utf-8"))
        section_keys = (
            ("loaded_words", "word"),
            ("attribution_issues", "pattern"),
            ("framing_patterns", "indicator"),
            ("omission_flags", "indicator"),
        )

        for section, key in section_keys:
            entries = rules.get(section, [])
            values = [str(entry.get(key, "")).strip().lower() for entry in entries]
            assert all(values), f"Empty {key} found in {section}"
            duplicates = [val for val, count in Counter(values).items() if count > 1]
            assert not duplicates, f"Duplicate {key} entries in {section}: {duplicates}"

            for entry in entries:
                rule_name = entry.get(key)
                for raw_pattern in entry.get("exclude_context") or []:
                    re.compile(raw_pattern)
                    groups = re.findall(r"\(\?:([^()]+)\)", raw_pattern)
                    candidates = (
                        groups
                        if groups
                        else ([raw_pattern] if "|" in raw_pattern else [])
                    )
                    for group in candidates:
                        alts = [a.strip().lower() for a in group.split("|")]
                        dup_alts = [a for a, c in Counter(alts).items() if c > 1]
                        assert not dup_alts, (
                            f"Duplicate exclude_context alternative(s) in "
                            f"{section} '{rule_name}': {dup_alts}"
                        )

                for field, value in entry.items():
                    if (
                        field != "exclude_context"
                        and isinstance(value, list)
                        and all(isinstance(item, str) for item in value)
                    ):
                        norm = [item.strip().lower() for item in value]
                        dup_items = [x for x, c in Counter(norm).items() if c > 1]
                        assert not dup_items, (
                            f"Duplicate items in {section} '{rule_name}'.{field}: "
                            f"{dup_items}"
                        )

                for pair in entry.get("camp_pairs") or []:
                    for side in ("side_a", "side_b"):
                        side_vals = [
                            str(item).strip().lower() for item in pair.get(side) or []
                        ]
                        dup_side = [x for x, c in Counter(side_vals).items() if c > 1]
                        assert not dup_side, (
                            f"Duplicate items in {section} '{rule_name}'."
                            f"{side}: {dup_side}"
                        )


class TestLoadedLanguage:
    """Tests for loaded language rules and literal-context exclusions."""

    @pytest.mark.parametrize(
        "text,expected_category",
        [
            ("The senator slammed the new budget proposal.", "emotional_verb"),
            ("The decision sparked nationwide outrage.", "emotional_noun"),
            (
                "Lawmakers described an appalling oversight failure.",
                "emotional_adjective",
            ),
            ("A bombshell report surfaced late Tuesday.", "sensationalist"),
            ("Pundits called the measure a draconian policy.", "partisan_intensifier"),
        ],
    )
    def test_detects_each_loaded_language_category(
        self, detector: BiasDetector, text: str, expected_category: str
    ):
        article = _make_article("News update", text)
        indicators = detector.detect_bias(article)
        matched = [
            i
            for i in indicators
            if i.indicator_type == "loaded_language" and i.category == expected_category
        ]
        assert matched, f"Expected category {expected_category} in {indicators}"
        assert matched[0].rationale

    @pytest.mark.parametrize(
        "text",
        [
            "The research director approved the grant after reviewing the warrant.",
            "Historians studied feudal land systems for decades.",
            "An earthquake destroyed 200 homes and a highway bridge.",
            "The rocket blasted off from the coastal launch pad.",
            "Police neutralized an explosive device near the station.",
            "A volcano erupted on the island, forcing evacuations.",
            "Firefighters monitored the risk of a nuclear meltdown at the plant.",
            "Temperatures rose during the blistering heat wave.",
            "Prosecutors charged the driver with reckless driving.",
        ],
    )
    def test_word_boundaries_and_literal_exclusions_prevent_false_positives(
        self, detector: BiasDetector, text: str
    ):
        article = _make_article("Neutral report", text)
        loaded = [
            i
            for i in detector.detect_bias(article)
            if i.indicator_type == "loaded_language"
        ]
        assert loaded == []


class TestAttributionIssues:
    """Tests for anonymous, vague, and unattributed claim rules."""

    @pytest.mark.parametrize(
        "text,expected_category",
        [
            ("Senior officials said talks stalled overnight.", "anonymous_sources"),
            ("Analysts say export volumes may soften.", "vague_group"),
            ("It is widely believed the bill will pass.", "vague_attribution"),
            ("The minister reportedly delayed the meeting.", "unattributed_claim"),
        ],
    )
    def test_detects_each_attribution_category(
        self, detector: BiasDetector, text: str, expected_category: str
    ):
        article = _make_article("Policy report", text)
        matched = [
            i
            for i in detector.detect_bias(article)
            if i.indicator_type == "attribution_issue"
            and i.category == expected_category
        ]
        assert matched

    def test_attribution_uses_word_boundaries(self, detector: BiasDetector):
        article = _make_article(
            "Parliament hearing",
            "Critics saying little during the session left the chair silent.",
        )
        attr = [
            i
            for i in detector.detect_bias(article)
            if i.indicator_type == "attribution_issue"
        ]
        assert attr == []


class TestFramingPatterns:
    """Tests for executable framing_patterns heuristics."""

    def test_misleading_headline_mismatch(self, detector: BiasDetector):
        article = _make_article(
            "Shocking verdict issued in city hall case",
            "A federal jury returned a guilty verdict Tuesday after three days of deliberation.",
        )
        cats = {
            i.category
            for i in detector.detect_bias(article)
            if i.indicator_type == "framing_issue"
        }
        assert "headline_framing" in cats

    def test_sensational_headline_clickbait_and_all_caps(self, detector: BiasDetector):
        cue_article = _make_article(
            "Here's why tax bills are changing next year",
            "Congress adjusted several standard deduction brackets for 2027.",
        )
        caps_article = _make_article(
            "MASSIVE CHAOS erupts at downtown hearing",
            "Several attendees shouted during the zoning meeting.",
        )
        assert any(
            i.category == "sensational_headline"
            for i in detector.detect_bias(cue_article)
        )
        assert any(
            i.category == "sensational_headline"
            for i in detector.detect_bias(caps_article)
        )

    def test_sensational_headline_ignores_acronyms(self, detector: BiasDetector):
        article = _make_article(
            "US NATO EU UN officials meet on trade",
            "Delegations reviewed maritime shipping rules on Monday.",
        )
        assert not any(
            i.category == "sensational_headline" for i in detector.detect_bias(article)
        )

    def test_one_sided_quotes_and_balance_guardrail(self, detector: BiasDetector):
        one_sided_body = (
            "Democrats argued the funding bill expands rural clinics and lowers "
            "prescription costs for families across several states. Lawmakers "
            "reviewed committee estimates ahead of the vote scheduled next week "
            "while governors prepared regional implementation timelines for the "
            "updated Medicaid reimbursement schedules expected later this year "
            "across participating county hospitals and clinics."
        )
        balanced_body = (
            one_sided_body + " However, Republicans said the plan raises taxes."
        )

        one_sided = _make_article("Health bill debate", one_sided_body)
        balanced = _make_article("Health bill debate", balanced_body)

        assert any(
            i.category == "one_sided_framing" for i in detector.detect_bias(one_sided)
        )
        assert not any(
            i.category == "one_sided_framing" for i in detector.detect_bias(balanced)
        )

    def test_opinion_in_news_ignores_direct_quotes(self, detector: BiasDetector):
        narrator = _make_article(
            "Budget update",
            "Clearly this legislation leaves taxpayers footing the bill.",
        )
        quoted = _make_article(
            "Trade update",
            'Sacks wrote, "Obviously all smuggling is bad and should be stopped."',
        )
        assert any(
            i.category == "opinion_framing" for i in detector.detect_bias(narrator)
        )
        assert not any(
            i.category == "opinion_framing" for i in detector.detect_bias(quoted)
        )

    @pytest.mark.parametrize(
        "content,expected_category",
        [
            (
                "Officials called the transit plan a total disaster.",
                "absolutist_language",
            ),
            (
                "The mayor insisted there is no middle ground on zoning.",
                "binary_framing",
            ),
            ("The so-called reform failed to pass committee.", "evaluative_framing"),
        ],
    )
    def test_other_framing_heuristics(
        self, detector: BiasDetector, content: str, expected_category: str
    ):
        article = _make_article("City update", content)
        assert any(
            i.category == expected_category for i in detector.detect_bias(article)
        )


class TestOmissionFlags:
    """Tests for executable omission_flags heuristics and guardrails."""

    def test_missing_context_fires_and_respects_baselines(self, detector: BiasDetector):
        no_ctx = _make_article(
            "Inflation report",
            "Food prices climbed 18% during the quarter according to retailers.",
        )
        with_ctx = _make_article(
            "Inflation report",
            "Food prices climbed 18% compared to last year, up from 12% baseline.",
        )
        poll_no_ctx = _make_article(
            "Election poll",
            "A new poll finds that a majority of voters prioritize housing costs.",
        )
        assert any(
            i.category == "missing_context" for i in detector.detect_bias(no_ctx)
        )
        assert not any(
            i.category == "missing_context" for i in detector.detect_bias(with_ctx)
        )
        assert any(
            i.category == "missing_context" for i in detector.detect_bias(poll_no_ctx)
        )

    def test_missing_counterargument_and_guardrails(self, detector: BiasDetector):
        base_text = (
            "The new municipal ordinance represents a reckless plan that would reshape "
            "neighborhood taxation rules across the metro area during the upcoming "
            "fiscal cycle, affecting homeowners, small businesses, public schools, "
            "transit agencies, and regional utility boards throughout the county."
        )
        strong_no_counter = _make_article("Policy review", base_text)
        strong_with_counter = _make_article(
            "Policy review",
            base_text + " However, supporters defended the measure as necessary.",
        )
        short_blurb = _make_article("Policy review", "A reckless plan passed today.")

        assert any(
            i.category == "missing_counterargument"
            for i in detector.detect_bias(strong_no_counter)
        )
        assert not any(
            i.category == "missing_counterargument"
            for i in detector.detect_bias(strong_with_counter)
        )
        assert not any(
            i.category == "missing_counterargument"
            for i in detector.detect_bias(short_blurb)
        )

    def test_missing_outcome_and_guardrail(self, detector: BiasDetector):
        no_outcome = _make_article(
            "Energy pledge",
            "The utility pledged to replace all coal boilers by 2024 in its roadmap.",
        )
        with_outcome = _make_article(
            "Energy pledge",
            "The utility pledged to replace all coal boilers by 2024, though it fell short.",
        )
        assert any(
            i.category == "missing_outcome" for i in detector.detect_bias(no_outcome)
        )
        assert not any(
            i.category == "missing_outcome" for i in detector.detect_bias(with_outcome)
        )

    def test_missing_right_of_reply_and_guardrails(self, detector: BiasDetector):
        base = (
            "Prosecutors alleged that the contractor misled municipal inspectors "
            "about safety materials delivered to three downtown construction sites "
            "between January and October, prompting city auditors to review billing "
            "records, procurement contracts, engineering logs, and vendor invoices "
            "across the city infrastructure department."
        )
        no_reply = _make_article("Contract probe", base)
        with_reply = _make_article(
            "Contract probe", base + " The contractor denied the allegation."
        )
        unknown_suspect = _make_article(
            "Crime appeal",
            "Police appealed for information about an unknown suspect accused of "
            "stealing equipment from a downtown community center early Tuesday "
            "morning before fleeing east along Market Street toward the transit "
            "station where surveillance cameras captured brief footage of the scene.",
        )
        assert any(
            i.category == "missing_right_of_reply"
            for i in detector.detect_bias(no_reply)
        )
        assert not any(
            i.category == "missing_right_of_reply"
            for i in detector.detect_bias(with_reply)
        )
        assert not any(
            i.category == "missing_right_of_reply"
            for i in detector.detect_bias(unknown_suspect)
        )


class TestOverridesAndReporting:
    """Tests for rules_override, confidence filtering, grouping, and reports."""

    def test_rules_override_loaded_and_sections(self, detector: BiasDetector):
        article = _make_article(
            "Custom headline",
            "An extraordinary claim surfaced; insiders whispered about a 40% jump.",
        )
        loaded_only = detector.detect_bias(
            article,
            rules_override={
                "loaded_words": [
                    {
                        "word": "extraordinary",
                        "category": "custom_loaded",
                        "rationale": "Custom test rule",
                    }
                ]
            },
        )
        assert [i.category for i in loaded_only] == ["custom_loaded"]

        attr_override = detector.detect_bias(
            article,
            rules_override={
                "attribution_issues": [
                    {
                        "pattern": "insiders whispered",
                        "category": "custom_attr",
                        "rationale": "Custom attribution rule",
                    }
                ]
            },
        )
        assert [i.category for i in attr_override] == ["custom_attr"]

        framing_override = detector.detect_bias(
            article,
            rules_override={
                "framing_patterns": [
                    {
                        "indicator": "custom_frame",
                        "category": "custom_framing",
                        "rationale": "Custom framing rule",
                        "patterns": ["extraordinary claim"],
                    }
                ]
            },
        )
        assert [i.category for i in framing_override] == ["custom_framing"]

        omission_override = detector.detect_bias(
            article,
            rules_override={
                "omission_flags": [
                    {
                        "indicator": "missing_context",
                        "category": "missing_context",
                        "rationale": "Custom omission rule",
                    }
                ]
            },
        )
        assert [i.category for i in omission_override] == ["missing_context"]

    def test_min_confidence_and_disabled(self):
        article = _make_article("Headline", "The policy was slammed by opponents.")
        disabled = BiasDetector({"enabled": False}, str(RULES_PATH))
        assert disabled.detect_bias(article) == []

        high_only = BiasDetector(
            {"enabled": True, "min_confidence": "high"}, str(RULES_PATH)
        )
        assert high_only.detect_bias(article) == []

    def test_summarize_group_bias_and_transparency_report(self, detector: BiasDetector):
        a1 = _make_article("Story 1", "Content 1", source="BBC News (World)")
        a2 = _make_article("Story 2", "Content 2", source="Fox News (Latest)")
        group = ArticleGroup("Test Topic", [a1, a2])

        per_article = {
            a1.article_id: [
                BiasIndicator(
                    "loaded_language", "loaded", "medium", ["ex"], "emotional_verb"
                ),
                BiasIndicator(
                    "attribution_issue", "attr", "medium", ["ex"], "vague_group"
                ),
            ],
            a2.article_id: [
                BiasIndicator(
                    "framing_issue", "frame", "low", ["ex"], "headline_framing"
                ),
                BiasIndicator(
                    "omission_flag", "omit", "low", ["ex"], "missing_context"
                ),
            ],
        }
        source_metadata = {
            "BBC News (World)": {"documented_lean": "center"},
            "Fox News (Latest)": {"documented_lean": "right"},
        }

        summary = detector.summarize_group_bias(group, per_article, source_metadata)
        assert summary["loaded_language_count"] == 1
        assert summary["unsupported_claims_count"] == 2
        assert summary["framing_issues_count"] == 1
        assert summary["perspective_balance"] == {"center": 1, "right": 1}
        assert summary["source_diversity_score"] == 1.0
        assert any("loaded language" in f for f in summary["flags"])
        assert any("attribution/context" in f for f in summary["flags"])
        assert any("headline framing" in f for f in summary["flags"])

        single_group = ArticleGroup("Solo", [a1])
        solo_summary = detector.summarize_group_bias(single_group, {}, source_metadata)
        assert "Single-source coverage" in solo_summary["flags"]
        assert "Limited perspective diversity" in solo_summary["flags"]

        empty_summary = detector.summarize_group_bias(
            ArticleGroup("Empty", []), {}, source_metadata
        )
        assert empty_summary["source_diversity_score"] == 0.0

        report = detector.generate_transparency_report([a1, a2], per_article)
        assert report["total_articles"] == 2
        assert report["articles_with_indicators"] == 2
        assert report["total_indicators"] == 4
        assert report["rules_version"] == "0.2.0"
        assert report["indicator_types"]["loaded_language"] == 1
        assert report["indicator_categories"]["missing_context"] == 1
        assert report["source_breakdown"]["BBC News (World)"]["total_indicators"] == 2
