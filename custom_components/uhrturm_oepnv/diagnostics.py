"""Diagnostics for TRIAS."""

from __future__ import annotations

import re
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from .const import CONF_DESTINATION, CONF_REF, CONF_REQUESTOR_REF, CONF_STATIONS
from .coordinator import BoardCoordinator, CommuteCoordinator, TriasConfigEntry

TO_REDACT = {CONF_REQUESTOR_REF}
MAX_XML = 50_000
REDACTED = "**REDACTED**"
_GEO_XML = re.compile(r"<((?:\w+:)?GeoPosition)>.*?</\1>", re.DOTALL)


def _private_values(entry: TriasConfigEntry) -> set[str]:
    """Refs and names of configured addresses (e.g. home), to keep them out of dumps."""
    values: set[str] = set()
    for subentry in entry.subentries.values():
        places = [*subentry.data.get(CONF_STATIONS, []), subentry.data.get(CONF_DESTINATION)]
        for place in places:
            if place and str(place.get(CONF_REF, "")).startswith("geo:"):
                values.update(v for v in (place[CONF_REF], place.get("name")) if v)
    return {v for v in values if len(v) >= 4}


def _scrub(obj: Any, values: set[str]) -> Any:
    if isinstance(obj, str):
        for value in values:
            obj = obj.replace(value, REDACTED)
        return obj
    if isinstance(obj, dict):
        return {k: _scrub(v, values) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_scrub(v, values) for v in obj]
    return obj


def _coordinator_diag(coordinator: BoardCoordinator | CommuteCoordinator) -> dict[str, Any]:
    diag: dict[str, Any] = {
        "type": coordinator.subentry.subentry_type,
        "title": coordinator.subentry.title,
        "data": dict(coordinator.subentry.data),
        "last_update_success": coordinator.last_update_success,
        "last_exception": repr(coordinator.last_exception) if coordinator.last_exception else None,
        "update_interval": str(coordinator.update_interval),
    }
    data = coordinator.data
    if isinstance(coordinator, BoardCoordinator) and data is not None:
        diag["result"] = {
            "fetched_at": data.fetched_at.isoformat(),
            "active": data.active,
            "messages": data.messages,
            "departures": [d.as_dict() for d in data.departures],
        }
    elif isinstance(coordinator, CommuteCoordinator) and data is not None:
        diag["result"] = {
            "fetched_at": data.fetched_at.isoformat(),
            "active": data.active,
            "messages": data.messages,
            "options": [o.as_dict() for o in data.options],
        }
    return diag


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: TriasConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry."""
    runtime = entry.runtime_data
    client = runtime.client
    diag = {
        "entry": async_redact_data(entry.as_dict(), TO_REDACT),
        "coordinators": {sid: _coordinator_diag(c) for sid, c in runtime.coordinators.items()},
        "last_request": _GEO_XML.sub(REDACTED, client.last_request or ""),
        "last_response": _GEO_XML.sub(REDACTED, (client.last_response or "")[:MAX_XML]),
        "last_warnings": client.last_warnings,
    }
    return _scrub(diag, _private_values(entry))
