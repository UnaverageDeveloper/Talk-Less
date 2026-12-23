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
Database Connection and Session Management

This module provides database connection utilities.
"""

import logging
import os
from contextlib import contextmanager
from typing import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

logger = logging.getLogger(__name__)

DEFAULT_DATABASE_URL = "sqlite:///./talkless.db"

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    DEFAULT_DATABASE_URL,
)


def _create_engine_for_url(database_url: str):
    """Create a SQLAlchemy engine for the given database URL."""
    if database_url.startswith("sqlite"):
        return create_engine(
            database_url,
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
    return create_engine(database_url, pool_pre_ping=True)


engine = _create_engine_for_url(DATABASE_URL)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
_db_initialized = False


def configure_database(database_url: str) -> None:
    """Reconfigure the active database engine and session factory (primarily for tests)."""
    global DATABASE_URL, engine, SessionLocal, _db_initialized
    engine.dispose()
    DATABASE_URL = database_url
    engine = _create_engine_for_url(database_url)
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    _db_initialized = False


def init_db() -> None:
    """Initialize database tables idempotently."""
    global _db_initialized
    from .models import Base

    logger.info("Creating database tables...")
    Base.metadata.create_all(bind=engine)
    _db_initialized = True
    logger.info("Database tables created successfully")


def ensure_db_initialized() -> None:
    """Initialize database tables on first access if not yet initialized."""
    if not _db_initialized:
        init_db()


@contextmanager
def get_db_session() -> Generator[Session, None, None]:
    """Get a transactional database session as a context manager."""
    ensure_db_initialized()
    session = SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency that yields a database session."""
    ensure_db_initialized()
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
