"""Constants for the Omron HostLink carpool-door integration.

This replaces HomePanel's daemon-side `HP_PYADAPTER` device (config
entries `18`/`19` in HomePanel's data/config.yaml, both defaulting to
`include/cli-pgm/omron-carpool.py`) -- rather than HomePanel/its Python
daemon owning the PLC TCP connection, it's migrated to be managed
directly by Home Assistant, with HomePanel (if it still wants to see it)
reading it back out of Home Assistant via the existing HP_HomeAssistant
bridge.
"""
from __future__ import annotations

DOMAIN = "omron_carpool"
MANUFACTURER = "Omron"

DEFAULT_PORT = 23
DEFAULT_POLL_INTERVAL = 1.0

SIGNAL_UPDATE = f"{DOMAIN}_update"
