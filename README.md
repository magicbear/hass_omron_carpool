# Omron HostLink Carpool Door

Home Assistant custom integration for a mechanical car-lift/parking-platform
door controlled by an Omron PLC over the HostLink protocol (plain TCP,
port 23 by default).

This replaces HomePanel's generic `HP_PYADAPTER` co-process wrapper around
`include/cli-pgm/omron-carpool.py` -- the PLC HostLink client (register
reads/writes, FCS checksums, the button/status bit layout) is reimplemented
here as a native asyncio TCP client so Home Assistant talks to the PLC
directly, with no separate Python subprocess.

Each door shows up as one `cover` entity (`open`/`close`/`stop`) plus three
`button` entities for the maintenance-only commands the original script
also exposed (`force_open`, `force_close`, `reset`). The cover entity's
extra state attributes carry the full raw status bitfield (limit switches,
contactors, warning light/sound, error code) for diagnostics.

## Install

Via HACS (custom repository), or manually copy
`custom_components/omron_carpool` into your Home Assistant
`config/custom_components/`.

Then **Settings → Devices & Services → Add Integration → Omron HostLink
Carpool Door**, enter the PLC's IP/port and a name for the door.
