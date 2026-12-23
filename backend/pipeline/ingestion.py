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
Article Ingestion Module

Responsible for:
- Fetching articles from configured news sources
- Rate limiting and caching
- Respecting robots.txt
- Normalizing article data
"""

import calendar
import hashlib
import json
import logging
import os
import re
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import feedparser
import redis
import requests
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)


def _utc_now() -> datetime:
    """Return current UTC time as a naive datetime (matches SQLAlchemy DateTime columns)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _normalize_utc(dt: datetime) -> datetime:
    """Normalize a datetime to naive UTC."""
    if dt.tzinfo is not None:
        return dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


def _clean_html(raw_text: Optional[str]) -> Optional[str]:
    """Strip HTML tags and normalize whitespace."""
    if not raw_text:
        return raw_text
    soup = BeautifulSoup(raw_text, "html.parser")
    return soup.get_text(separator=" ", strip=True)


def _resolve_env_placeholders(value: str) -> str:
    """Resolve ${ENV_VAR} placeholders in config strings."""
    return re.sub(
        r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}",
        lambda match: os.getenv(match.group(1), ""),
        value,
    )


class RateLimiter:
    """Simple rate limiter to respect source server limits."""

    def __init__(self, requests_per_minute: int = 10):
        self.requests_per_minute = max(1, requests_per_minute)
        self.min_interval = 60.0 / self.requests_per_minute
        self.last_request_time: Dict[str, float] = {}

    def wait_if_needed(
        self, source: str, requests_per_minute: Optional[int] = None
    ) -> None:
        """Wait if necessary to respect rate limit for a source."""
        rpm = requests_per_minute or self.requests_per_minute
        if rpm <= 0:
            return
        min_interval = 60.0 / rpm
        current_time = time.time()
        if source in self.last_request_time:
            elapsed = current_time - self.last_request_time[source]
            if elapsed < min_interval:
                wait_time = min_interval - elapsed
                logger.debug(f"Rate limiting: waiting {wait_time:.2f}s for {source}")
                time.sleep(wait_time)

        self.last_request_time[source] = time.time()


class ArticleCache:
    """Redis-based cache for fetched articles."""

    def __init__(self, redis_url: str = "redis://localhost:6379/0", ttl: int = 300):
        self.ttl = ttl
        self.redis_client: Optional[redis.Redis] = None
        try:
            self.redis_client = redis.from_url(
                redis_url,
                decode_responses=True,
                socket_connect_timeout=0.5,
                socket_timeout=0.5,
            )
            self.redis_client.ping()
            self.enabled = True
            logger.info(f"Redis cache connected: {redis_url}")
        except (redis.ConnectionError, redis.RedisError, TimeoutError) as e:
            logger.warning(f"Redis cache unavailable: {e}. Caching disabled.")
            self.redis_client = None
            self.enabled = False

    def get(self, key: str) -> Optional[str]:
        """Get value from cache."""
        if not self.enabled or not self.redis_client:
            return None
        try:
            return self.redis_client.get(key)
        except redis.RedisError as e:
            logger.error(f"Redis get error: {e}")
            return None

    def set(self, key: str, value: str) -> None:
        """Set value in cache with TTL."""
        if not self.enabled or not self.redis_client:
            return
        try:
            self.redis_client.setex(key, self.ttl, value)
        except redis.RedisError as e:
            logger.error(f"Redis set error: {e}")

    def cache_key(self, url: str) -> str:
        """Generate cache key for URL."""
        digest = hashlib.md5(url.encode(), usedforsecurity=False).hexdigest()
        return f"article:{digest}"


class Article:
    """Represents a news article with metadata."""

    def __init__(
        self,
        title: str,
        url: str,
        source: str,
        published_at: datetime,
        content: Optional[str] = None,
        author: Optional[str] = None,
        summary: Optional[str] = None,
    ):
        self.title = title
        self.url = url
        self.source = source
        self.published_at = _normalize_utc(published_at)
        self.content = content
        self.author = author
        self.summary = summary
        self.article_id = self._generate_id()

    def _generate_id(self) -> str:
        """Generate a deterministic ID for the article."""
        content = f"{self.url}|{self.published_at.isoformat()}"
        return hashlib.sha256(content.encode()).hexdigest()[:16]

    def to_dict(self) -> Dict[str, Any]:
        """Convert article to dictionary."""
        return {
            "article_id": self.article_id,
            "title": self.title,
            "url": self.url,
            "source": self.source,
            "published_at": self.published_at.isoformat(),
            "content": self.content,
            "author": self.author,
            "summary": self.summary,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Article":
        """Reconstruct an Article from a serialized dictionary."""
        published_raw = data.get("published_at")
        if published_raw:
            published_at = _normalize_utc(
                datetime.fromisoformat(str(published_raw).replace("Z", "+00:00"))
            )
        else:
            published_at = _utc_now()
        return cls(
            title=data.get("title", "No Title"),
            url=data.get("url", ""),
            source=data.get("source", "Unknown"),
            published_at=published_at,
            content=data.get("content"),
            author=data.get("author"),
            summary=data.get("summary"),
        )


class ArticleIngester:
    """Fetches and normalizes articles from news sources."""

    def __init__(self, config: Dict[str, Any]):
        """
        Initialize the ingester.

        Args:
            config: Configuration dictionary with source definitions and optional ingestion settings
        """
        self.config = config
        self.sources = config.get("sources", [])
        ingestion_cfg = config.get("ingestion", {})
        selection_rules = config.get("selection_rules", {})

        # Initialize rate limiter
        self.rate_limiter = RateLimiter(
            requests_per_minute=ingestion_cfg.get("rate_limit", 10)
        )

        # Initialize cache
        cache_url = os.getenv(
            "REDIS_URL",
            ingestion_cfg.get("redis_url", "redis://localhost:6379/0"),
        )
        cache_ttl = ingestion_cfg.get("cache_ttl_seconds", 300)
        self.cache = ArticleCache(redis_url=cache_url, ttl=cache_ttl)

        # Configuration
        self.max_article_age_hours = ingestion_cfg.get(
            "max_article_age_hours",
            selection_rules.get("max_article_age_hours", 48),
        )
        self.fetch_timeout = ingestion_cfg.get("fetch_timeout_seconds", 30)
        self.max_retries = ingestion_cfg.get("max_retries", 3)
        self.retry_delay = ingestion_cfg.get("retry_delay_seconds", 2)
        self.respect_robots_txt = ingestion_cfg.get("respect_robots_txt", True)
        self.user_agent = ingestion_cfg.get(
            "user_agent",
            "TalkLess-Bot/0.1 (https://github.com/UnaverageDeveloper/Talk-Less; open-source news aggregator)",
        )
        self._robots_cache: Dict[str, Optional[RobotFileParser]] = {}

        logger.info(f"Initialized ArticleIngester with {len(self.sources)} sources")

    def _is_allowed_by_robots(self, url: str) -> bool:
        """Check robots.txt permission for the target URL if enabled."""
        if not self.respect_robots_txt:
            return True

        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            return True

        origin = f"{parsed.scheme}://{parsed.netloc}"
        if origin not in self._robots_cache:
            robots_url = f"{origin}/robots.txt"
            parser = RobotFileParser()
            try:
                response = requests.get(
                    robots_url,
                    headers={"User-Agent": self.user_agent},
                    timeout=5,
                )
                if response.status_code == 200:
                    parser.parse(response.text.splitlines())
                    self._robots_cache[origin] = parser
                else:
                    # 404/403/5xx on robots.txt does not block fetching by default
                    self._robots_cache[origin] = None
            except requests.RequestException as e:
                logger.debug(f"Could not fetch robots.txt for {origin}: {e}")
                self._robots_cache[origin] = None

        cached_parser = self._robots_cache[origin]
        if cached_parser is None:
            return True
        return cached_parser.can_fetch(self.user_agent, url)

    def _http_get_with_retries(
        self, url: str, headers: Optional[Dict[str, str]] = None
    ) -> requests.Response:
        """Perform an HTTP GET request with configured timeout and retries."""
        request_headers = {"User-Agent": self.user_agent}
        if headers:
            request_headers.update(headers)

        last_error: Optional[Exception] = None
        attempts = max(1, self.max_retries)
        for attempt in range(attempts):
            try:
                response = requests.get(
                    url,
                    headers=request_headers,
                    timeout=self.fetch_timeout,
                )
                response.raise_for_status()
                return response
            except requests.RequestException as exc:
                last_error = exc
                if attempt + 1 < attempts:
                    time.sleep(min(self.retry_delay, 5))

        assert last_error is not None
        raise last_error

    def fetch_from_source(self, source_config: Dict[str, Any]) -> List[Article]:
        """
        Fetch articles from a single source.

        Args:
            source_config: Source configuration dictionary

        Returns:
            List of Article objects
        """
        source_name = source_config.get("name", "Unknown")
        source_url = source_config.get("url", "")
        source_type = source_config.get("type", "rss")

        if not source_url:
            logger.warning(f"Skipping source {source_name}: empty URL")
            return []

        logger.info(f"Fetching from {source_name} ({source_type})")

        # Check cache first before hitting source server
        cache_key = self.cache.cache_key(source_url)
        cached_data = self.cache.get(cache_key)
        if cached_data:
            try:
                cached_items = json.loads(cached_data)
                cached_articles = [Article.from_dict(item) for item in cached_items]
                logger.debug(
                    f"Cache hit for {source_name}: {len(cached_articles)} articles"
                )
                return cached_articles
            except (ValueError, TypeError) as e:
                logger.warning(f"Invalid cache entry for {source_name}: {e}")

        if not self._is_allowed_by_robots(source_url):
            logger.warning(f"Blocked by robots.txt: {source_url} ({source_name})")
            return []

        # Apply per-source or global rate limiting
        per_source_rpm = None
        rate_cfg = source_config.get("rate_limit")
        if isinstance(rate_cfg, dict):
            per_source_rpm = rate_cfg.get("requests_per_minute")
        self.rate_limiter.wait_if_needed(
            source_name, requests_per_minute=per_source_rpm
        )

        articles: List[Article] = []

        try:
            if source_type == "rss":
                articles = self._fetch_rss(source_url, source_name)
            elif source_type == "api":
                articles = self._fetch_api(source_url, source_name, source_config)
            else:
                logger.warning(f"Unknown source type: {source_type} for {source_name}")

            # Cache serialized articles on non-empty fetch
            if articles:
                payload = json.dumps([article.to_dict() for article in articles])
                self.cache.set(cache_key, payload)

        except Exception as e:
            logger.error(f"Error fetching from {source_name}: {e}")

        return articles

    def _fetch_rss(self, url: str, source_name: str) -> List[Article]:
        """
        Fetch articles from RSS/Atom feed.

        Args:
            url: RSS feed URL
            source_name: Name of the source

        Returns:
            List of Article objects
        """
        articles: List[Article] = []

        try:
            logger.debug(f"Parsing RSS feed: {url}")
            parsed = urlparse(url)
            if parsed.scheme in ("http", "https"):
                response = self._http_get_with_retries(url)
                feed = feedparser.parse(response.content)
            else:
                feed = feedparser.parse(url)

            if getattr(feed, "bozo", False):
                logger.warning(
                    f"RSS feed has errors ({source_name}): {feed.bozo_exception}"
                )

            now = _utc_now()
            max_age = timedelta(hours=self.max_article_age_hours)

            for entry in getattr(feed, "entries", []):
                try:
                    # Extract published date in UTC
                    if getattr(entry, "published_parsed", None):
                        published_at = datetime.fromtimestamp(
                            calendar.timegm(entry.published_parsed), tz=timezone.utc
                        ).replace(tzinfo=None)
                    elif getattr(entry, "updated_parsed", None):
                        published_at = datetime.fromtimestamp(
                            calendar.timegm(entry.updated_parsed), tz=timezone.utc
                        ).replace(tzinfo=None)
                    else:
                        published_at = now

                    # Filter by age
                    if now - published_at > max_age:
                        logger.debug(
                            f"Skipping old article: {entry.get('title', 'N/A')}"
                        )
                        continue

                    title = (entry.get("title") or "No Title").strip()
                    article_url = (entry.get("link") or "").strip()
                    if not article_url:
                        continue
                    author = entry.get("author")

                    content = None
                    if hasattr(entry, "content") and entry.content:
                        content = entry.content[0].get("value", "")
                    elif hasattr(entry, "summary"):
                        content = entry.summary
                    elif hasattr(entry, "description"):
                        content = entry.description

                    content = _clean_html(content)

                    articles.append(
                        Article(
                            title=title,
                            url=article_url,
                            source=source_name,
                            published_at=published_at,
                            content=content,
                            author=author,
                        )
                    )

                except Exception as e:
                    logger.error(f"Error parsing RSS entry from {source_name}: {e}")
                    continue

            logger.info(f"Fetched {len(articles)} articles from {source_name}")

        except Exception as e:
            logger.error(f"Error fetching RSS from {source_name}: {e}")

        return articles

    def _fetch_api(
        self, url: str, source_name: str, config: Dict[str, Any]
    ) -> List[Article]:
        """
        Fetch articles from API endpoint.

        Args:
            url: API endpoint URL
            source_name: Name of the source
            config: Source configuration

        Returns:
            List of Article objects
        """
        articles: List[Article] = []

        try:
            headers: Dict[str, str] = {}
            api_key = config.get("api_key")
            if isinstance(api_key, str):
                api_key = _resolve_env_placeholders(api_key)
                if api_key:
                    headers["Authorization"] = f"Bearer {api_key}"

            response = self._http_get_with_retries(url, headers=headers)
            data = response.json()

            items = data.get("articles") or data.get("items") or []
            now = _utc_now()
            max_age = timedelta(hours=self.max_article_age_hours)

            for item in items:
                try:
                    title = (item.get("title") or "No Title").strip()
                    article_url = (item.get("url") or item.get("link") or "").strip()
                    if not article_url:
                        continue
                    author = item.get("author")
                    raw_content = item.get("content") or item.get("description")
                    content = _clean_html(raw_content)

                    published_str = item.get("publishedAt") or item.get("published")
                    if published_str:
                        published_at = _normalize_utc(
                            datetime.fromisoformat(
                                str(published_str).replace("Z", "+00:00")
                            )
                        )
                    else:
                        published_at = now

                    if now - published_at > max_age:
                        continue

                    articles.append(
                        Article(
                            title=title,
                            url=article_url,
                            source=source_name,
                            published_at=published_at,
                            content=content,
                            author=author,
                        )
                    )

                except Exception as e:
                    logger.error(f"Error parsing API item from {source_name}: {e}")
                    continue

            logger.info(f"Fetched {len(articles)} articles from {source_name} API")

        except requests.RequestException as e:
            logger.error(f"Error fetching from {source_name} API: {e}")
        except Exception as e:
            logger.error(f"Error processing API response from {source_name}: {e}")

        return articles

    def fetch_all(self) -> List[Article]:
        """
        Fetch articles from all configured sources, deduplicated by URL.

        Returns:
            List of all fetched articles
        """
        all_articles: List[Article] = []
        seen_urls = set()

        for source_config in self.sources:
            try:
                articles = self.fetch_from_source(source_config)
                added = 0
                for article in articles:
                    if article.url and article.url not in seen_urls:
                        seen_urls.add(article.url)
                        all_articles.append(article)
                        added += 1
                logger.info(
                    f"Fetched {added} unique articles from {source_config.get('name')}"
                )
            except Exception as e:
                logger.error(f"Error fetching from {source_config.get('name')}: {e}")

        logger.info(f"Total articles fetched: {len(all_articles)}")
        return all_articles

    def normalize_article(self, raw_data: Dict[str, Any], source: str) -> Article:
        """
        Normalize raw article data into Article object.

        Args:
            raw_data: Raw article data from source
            source: Source name

        Returns:
            Normalized Article object
        """
        title = raw_data.get("title", "No Title")
        url = raw_data.get("url", "") or raw_data.get("link", "")
        author = raw_data.get("author")
        content = _clean_html(raw_data.get("content") or raw_data.get("description"))

        published_str = raw_data.get("publishedAt") or raw_data.get("published")
        if published_str:
            try:
                published_at = _normalize_utc(
                    datetime.fromisoformat(str(published_str).replace("Z", "+00:00"))
                )
            except (ValueError, TypeError):
                published_at = _utc_now()
        else:
            published_at = _utc_now()

        return Article(
            title=title,
            url=url,
            source=source,
            published_at=published_at,
            content=content,
            author=author,
        )
