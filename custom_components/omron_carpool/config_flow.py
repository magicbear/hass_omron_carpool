"""Config flow for the Omron HostLink carpool-door integration."""
from __future__ import annotations

import asyncio
from functools import reduce
from operator import xor
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigFlow, FlowResult
from homeassistant.const import CONF_HOST, CONF_NAME, CONF_PORT

from .const import DEFAULT_PORT, DOMAIN

_STEP_USER_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_NAME): str,
        vol.Required(CONF_HOST): str,
        vol.Required(CONF_PORT, default=DEFAULT_PORT): vol.Coerce(int),
    }
)


def _test_frame() -> bytes:
    message = "@00TSTEST"
    fcs = format(reduce(xor, (ord(c) for c in message)), "X")
    return f"{message}{fcs}*\r".encode("utf-8")


async def _can_connect(host: str, port: int) -> str | None:
    try:
        reader, writer = await asyncio.wait_for(asyncio.open_connection(host, port), timeout=5)
    except (OSError, asyncio.TimeoutError):
        return "cannot_connect"
    try:
        frame = _test_frame()
        writer.write(frame)
        await writer.drain()
        try:
            buf = await asyncio.wait_for(reader.read(1024), timeout=2)
        except asyncio.TimeoutError:
            return "no_response"
        if buf != frame:
            return "unexpected_response"
    finally:
        writer.close()
        try:
            await writer.wait_closed()
        except OSError:
            pass
    return None


class OmronCarpoolConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            self._async_abort_entries_match({CONF_HOST: user_input[CONF_HOST], CONF_PORT: user_input[CONF_PORT]})
            error = await _can_connect(user_input[CONF_HOST], user_input[CONF_PORT])
            if error:
                errors["base"] = error
            else:
                return self.async_create_entry(title=user_input[CONF_NAME], data=user_input)
        return self.async_show_form(step_id="user", data_schema=_STEP_USER_SCHEMA, errors=errors)
