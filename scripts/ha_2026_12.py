"""Import bridge for pytest-homeassistant-custom-component 0.13.375 only."""

from homeassistant.components import logger
from homeassistant.components.logger.helpers import _clear_logger_overwrites
from homeassistant.const import __version__

if __version__ != "2026.12.3":
    raise RuntimeError("Recheck the logger import before changing HA versions")

# Upstream moved this helper. The plugin imports the previous path at startup.
logger._clear_logger_overwrites = _clear_logger_overwrites
