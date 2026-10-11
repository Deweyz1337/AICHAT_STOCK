"""Provider-free R4 page/API. Dedicated opt-in; never loads provider credentials."""
import os
from .settings_research_internal import *  # noqa: F401,F403

RESEARCH_ENABLED = os.environ.get("R4_SOURCES_ENABLED") == "true"
RESEARCH_LIVE_MODE = RESEARCH_ENABLED
RESEARCH_SOURCE_ONLY_MODE = True
RESEARCH_MODEL_CONFIG = {}
