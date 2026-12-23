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
Shared Configuration Loader for Talk-Less.
"""

import logging
import os
from pathlib import Path
from typing import Any, Dict

import yaml

logger = logging.getLogger(__name__)

DEFAULT_CONFIG_DIR = Path(__file__).resolve().parent / "config"


def load_configs(config_dir: Path = DEFAULT_CONFIG_DIR) -> Dict[str, Dict[str, Any]]:
    """
    Load YAML configuration files, honoring environment variable path overrides.
    """
    config_paths = {
        "sources": Path(
            os.getenv("SOURCES_CONFIG_PATH", str(config_dir / "sources.yaml"))
        ),
        "bias_indicators": Path(
            os.getenv("BIAS_CONFIG_PATH", str(config_dir / "bias_indicators.yaml"))
        ),
        "pipeline": Path(
            os.getenv("PIPELINE_CONFIG_PATH", str(config_dir / "pipeline_config.yaml"))
        ),
    }

    configs: Dict[str, Dict[str, Any]] = {}
    for key, path in config_paths.items():
        if path.exists():
            with open(path, "r", encoding="utf-8") as f:
                configs[key] = yaml.safe_load(f) or {}
            logger.debug(f"Loaded config '{key}' from {path}")
        else:
            logger.warning(f"Config file not found for '{key}': {path}")
            configs[key] = {}

    return configs


def build_source_metadata_map(
    sources_config: Dict[str, Any],
) -> Dict[str, Dict[str, Any]]:
    """Build a lookup map from source name to source configuration metadata."""
    sources = sources_config.get("sources", [])
    if not isinstance(sources, list):
        return {}
    return {
        src["name"]: src for src in sources if isinstance(src, dict) and src.get("name")
    }
