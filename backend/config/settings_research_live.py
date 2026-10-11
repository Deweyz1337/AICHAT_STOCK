"""Opt-in internal R4; own state/auth DB, read-only warehouse, own provider config."""
import json
import os
from .settings_research_internal import *  # noqa: F401,F403
RESEARCH_ENABLED = os.environ.get("R4_LIVE_ENABLED") == "true"
RESEARCH_LIVE_MODE = RESEARCH_ENABLED
RESEARCH_SOURCE_ONLY_MODE = False
_model_file = R4_LOCAL_ROOT / "provider.json"
RESEARCH_MODEL_CONFIG = json.loads(_model_file.read_text(encoding="utf-8")) if _model_file.exists() else {}
