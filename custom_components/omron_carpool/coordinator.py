"""Async TCP client for an Omron PLC's HostLink protocol, port of
HomePanel's `include/cli-pgm/omron-carpool.py` (itself the script
`HP_PYADAPTER`/`HP_ProcessBase` spawned as a subprocess and talked to
over stdin/stdout JSON lines). Reimplemented here as a native asyncio TCP
client talking directly to the PLC -- see that script for the original
sync socket/select-loop version this was ported from and how the bit
layout below was derived.

HostLink frame: `@{node}{cmd}{data}{fcs}*\\r` where `fcs` is the 2-hex-digit
XOR checksum of every character in `@{node}{cmd}{data}` (matching the
original's `compute_fcs`). Replies use the same envelope; the errno lives
at byte offset 5:7 and the payload at 7:-4 (stripping the trailing FCS +
`*\\r` terminator) regardless of which command produced it.

Two PLC registers matter: `RR 00000002` returns (status_input,
button_input) as two 4-hex-digit words; `RR 01000002` returns
(control_output, error_code). Commands are executed by writing a computed
bit pattern back to the button register (`WR 0001{value}`) -- the exact
bit sequences for open/close/stop/reset are reproduced unchanged from the
original script, which itself encodes real button-panel semantics (e.g.
"if currently running, send an explicit stop sequence before the new
command" for open/close) that aren't independently documented anywhere
else, so they're preserved as opaque magic rather than re-derived.
"""
from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from functools import reduce
from operator import xor
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.dispatcher import async_dispatcher_send

from .const import SIGNAL_UPDATE

_LOGGER = logging.getLogger(__name__)

_ERROR_CODE_MAP = {
    1: "Emergency Stop",
    2: "Over height protected",
    3: "Over length protected",
    4: "Human/Car passthrough protected",
    5: "Phase error protected",
    6: "Lost chain protected",
    7: "Magnet confirm protected",
    8: "Hot relay protected",
    9: "Up/Down Timeout",
    10: "Up/Down over limit",
    11: "Limit sw error",
    12: "Contacter error",
}

_HOSTLINK_ERRORS = {
    "00": "",
    "13": "FCS error",
    "14": "Format error",
    "15": "Entry number data error",
    "18": "Frame length error",
    "21": "Not executable due to CPU Unit CPU error",
    "A3": "Aborted due to FCS error in transmit data",
    "A4": "Aborted due to format error in transmit data",
    "A5": "Aborted due to entry number data error in transmit data",
    "A8": "Aborted due to frame length error in transmit data",
}


class HostLinkError(Exception):
    pass


def _build_frame(cmd: str, data: str, node: str = "00") -> bytes:
    message = f"@{node}{cmd}{data}"
    fcs = format(reduce(xor, (ord(c) for c in message)), "X")
    return f"{message}{fcs}*\r".encode("utf-8")


def _parse_frame(buf: bytes) -> tuple[str, str]:
    text = buf.decode("utf-8")
    errno = text[5:7]
    return errno, text[7:-4]


@dataclass
class CarpoolDoorState:
    connected: bool = False
    opened: bool = False
    closed: bool = False
    on_position: bool = False
    error_code: int = 0
    error_status_str: str = ""
    raw: dict[str, Any] = field(default_factory=dict)
    last_update: float = field(default_factory=time.time)


class OmronCarpoolCoordinator:
    def __init__(self, hass: HomeAssistant, host: str, port: int, entry_id: str) -> None:
        self.hass = hass
        self.host = host
        self.port = port
        self.entry_id = entry_id
        self.state = CarpoolDoorState()
        self._reader: asyncio.StreamReader | None = None
        self._writer: asyncio.StreamWriter | None = None
        self._lock = asyncio.Lock()
        self._poll_task: asyncio.Task | None = None
        self._stopped = False

    # ---- lifecycle ----

    async def async_start(self) -> None:
        await self._async_connect()
        self._poll_task = self.hass.loop.create_task(self._poll_loop())

    async def async_stop(self) -> None:
        self._stopped = True
        if self._poll_task is not None:
            self._poll_task.cancel()
            self._poll_task = None
        await self._async_disconnect()

    async def _async_connect(self) -> None:
        self._reader, self._writer = await asyncio.open_connection(self.host, self.port)
        self.state.connected = True

    async def _async_disconnect(self) -> None:
        if self._writer is not None:
            self._writer.close()
            try:
                await self._writer.wait_closed()
            except OSError:
                pass
        self._reader = None
        self._writer = None
        self.state.connected = False

    async def _poll_loop(self) -> None:
        while not self._stopped:
            try:
                await self._async_poll_once()
            except (OSError, HostLinkError, asyncio.IncompleteReadError) as exc:
                _LOGGER.warning("Omron carpool %s poll failed: %s", self.host, exc)
                self.state.connected = False
                async_dispatcher_send(self.hass, f"{SIGNAL_UPDATE}_{self.entry_id}")
                await self._async_disconnect()
                await asyncio.sleep(5)
                try:
                    await self._async_connect()
                except OSError:
                    continue
            await asyncio.sleep(1.0)

    # ---- wire ----

    async def _transact(self, cmd: str, data: str) -> str:
        if self._writer is None or self._reader is None:
            raise HostLinkError("not connected")
        frame = _build_frame(cmd, data)
        self._writer.write(frame)
        await self._writer.drain()
        buf = await asyncio.wait_for(self._reader.read(1024), timeout=2)
        if not buf:
            raise HostLinkError("connection closed by peer")
        errno, payload = _parse_frame(buf)
        if errno != "00":
            _LOGGER.warning(
                "Omron carpool %s: %s %s", self.host, errno, _HOSTLINK_ERRORS.get(errno, f"Unknown error {errno}")
            )
        return payload

    async def _read_status_button(self) -> tuple[int, int]:
        data = await self._transact("RR", "00000002")
        return int(data[0:4], 16), int(data[4:8], 16)

    async def _read_control_error(self) -> tuple[int, int]:
        data = await self._transact("RR", "01000002")
        return int(data[0:4], 16), int(data[4:8], 16)

    async def _write_button(self, value: int) -> None:
        await self._transact("WR", "0001%04X" % (value & 0xFFFF))

    async def _write_status(self, value: int) -> None:
        await self._transact("WR", "0000%04X" % (value & 0xFFFF))

    # ---- status decode ----

    def _decode_status(self, status_input: int, button_input: int, control_output: int, error_code: int) -> dict[str, Any]:
        status: dict[str, Any] = {}
        status["KM_MAG"] = control_output & 0x1
        status["KM_UP"] = (control_output & 0x2) >> 1
        status["KM_DN"] = (control_output & 0x4) >> 2
        status["KM3"] = (control_output & 0x8) >> 3
        status["WARNING_LIGHT"] = (control_output & 0x20) >> 5
        status["WARNING_SOUND"] = (control_output & 0x40) >> 6

        status["actor"] = button_input & 0x1
        status["heat_contact"] = (button_input & 0x2) >> 1
        status["btn_key"] = (button_input & 0x4) >> 2
        status["btn_reset"] = (button_input & 0x10) >> 4
        status["btn_tick2"] = (button_input & 0x20) >> 5
        status["emergency"] = (button_input & 0x40) >> 6

        status["LS1"] = status_input & 0x1
        status["LS2"] = (status_input & 0x2) >> 1
        status["SL"] = (status_input & 0x10) >> 4
        status["LSC"] = (status_input & 0x20) >> 5
        status["DCT"] = (status_input & 0x40) >> 6
        status["KA"] = (status_input & 0x80) >> 7
        phl = [(status_input & bit) >> (8 + i) for i, bit in enumerate((0x100, 0x200, 0x400, 0x800))]
        status["PHL"] = phl
        status["IRProtect"] = bool(reduce(lambda a, b: a & b, phl)) and status["KM_UP"] == 0 and status["KM_DN"] == 0

        status["opened"] = status["LS1"] == 0
        status["closed"] = status["LS2"] == 0
        status["error_status"] = error_code
        status["on_position"] = bool(status["LS1"] ^ status["LS2"])
        status["error_status_str"] = _ERROR_CODE_MAP.get(error_code, f"ERR {error_code}")
        return status

    async def _async_poll_once(self) -> None:
        async with self._lock:
            control_output, error_code = await self._read_control_error()
            status_input, button_input = await self._read_status_button()
        self._apply_status(status_input, button_input, control_output, error_code)

    def _apply_status(self, status_input: int, button_input: int, control_output: int, error_code: int) -> None:
        raw = self._decode_status(status_input, button_input, control_output, error_code)
        self.state.connected = True
        self.state.opened = raw["opened"]
        self.state.closed = raw["closed"]
        self.state.on_position = raw["on_position"]
        self.state.error_code = error_code
        self.state.error_status_str = raw["error_status_str"]
        self.state.raw = raw
        self.state.last_update = time.time()
        async_dispatcher_send(self.hass, f"{SIGNAL_UPDATE}_{self.entry_id}")

    # ---- commands ----

    async def async_send_command(self, cmd: str) -> None:
        async with self._lock:
            status_input, button_input = await self._read_status_button()
            control_output, error_code = await self._read_control_error()

            seq: list[int] = []
            if cmd in ("open", "close"):
                if error_code in (2, 3) or (button_input & 0x1) == 0:
                    seq = [
                        button_input & 0xFFBF,
                        button_input & 0xFFFB | 0x04,
                        button_input & 0xFFFB,
                        button_input & 0xFFFB | 0x04,
                    ]
                elif (status_input & 0x3) == 3:
                    seq = [button_input & 0xFFFB | 0x04, button_input & 0xFFFB, button_input & 0xFFFB | 0x04]
                elif cmd == "open":
                    seq = [button_input | 0x20 | 0x04]
                else:
                    seq = [button_input | 0x10 | 0x04]
            elif cmd == "force_open":
                await self._write_status(status_input & 0xFFFD)
                seq = [button_input | 0x20 | 0x04]
            elif cmd == "force_close":
                await self._write_status(status_input & 0xFFFE)
                seq = [button_input | 0x10 | 0x04]
            elif cmd == "stop":
                seq = [
                    button_input & 0xFFBF,
                    button_input & 0xFFFB | 0x04,
                    button_input & 0xFFFB,
                    button_input & 0xFFFB | 0x04,
                ]
            elif cmd == "reset":
                seq = [button_input & 0xFFFB | 0x04, button_input & 0xFFFB, button_input & 0xFFFB | 0x04]
            else:
                raise ValueError(f"unknown command: {cmd}")

            for value in seq:
                await self._write_button(value)

            control_output, error_code = await self._read_control_error()
            status_input, button_input = await self._read_status_button()

        self._apply_status(status_input, button_input, control_output, error_code)
