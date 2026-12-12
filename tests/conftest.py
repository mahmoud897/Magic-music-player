from __future__ import annotations

import tempfile
from pathlib import Path

import mmp.config as _mmp_config
import mmp.logging_config as _mmp_logging

# Isolate pytest runs from the user's live .mmp_config/ directory without overriding monkeypatchable APP_DIR.
_TEST_CFG_DIR = Path(tempfile.mkdtemp(prefix="mmp_pytest_cfg_"))
_mmp_config.APP_DIR = _TEST_CFG_DIR
_mmp_logging.APP_DIR = _TEST_CFG_DIR
