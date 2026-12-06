"""Sensors for TRIAS departure boards and commutes."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.const import Platform, UnitOfTime
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import CONF_STOP_NAME, SUBENTRY_BOARD, SUBENTRY_COMMUTE
from .coordinator import BoardCoordinator, CommuteCoordinator, TriasConfigEntry
from .entity import BoardEntity, CommuteEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: TriasConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up sensors, grouped by subentry."""
    ent_reg = er.async_get(hass)
    for subentry_id, coordinator in entry.runtime_data.coordinators.items():
        entities: list[SensorEntity] = []
        if coordinator.subentry.subentry_type == SUBENTRY_BOARD:
            assert isinstance(coordinator, BoardCoordinator)
            entities = [DepartureSensor(coordinator, index) for index in range(coordinator.count)]
            _remove_surplus(ent_reg, entry, [f"{subentry_id}_departure_"], coordinator.count)
        elif coordinator.subentry.subentry_type == SUBENTRY_COMMUTE:
            assert isinstance(coordinator, CommuteCoordinator)
            # one full set of sensors per connection: station, route and times differ
            entities = [
                cls(coordinator, key, index)
                for index in range(coordinator.sensor_count)
                for key, cls in _COMMUTE_SENSORS.items()
            ]
            _remove_surplus(
                ent_reg,
                entry,
                [f"{subentry_id}_{key}_" for key in _COMMUTE_SENSORS],
                coordinator.sensor_count,
            )
        async_add_entities(entities, config_subentry_id=subentry_id)


# --------------------------------------------------------------------------- board


def _departure_key(index: int) -> str:
    """Unique-id suffix of the departure sensor at 0-based `index`."""
    return f"departure_{index + 1}"


@callback
def _remove_surplus(
    ent_reg: er.EntityRegistry, entry: TriasConfigEntry, prefixes: list[str], count: int
) -> None:
    """Drop numbered sensors (``<prefix><n>``) left over from a higher configured count."""
    for reg_entry in er.async_entries_for_config_entry(ent_reg, entry.entry_id):
        if reg_entry.domain != Platform.SENSOR:
            continue
        for prefix in prefixes:
            if not reg_entry.unique_id.startswith(prefix):
                continue
            suffix = reg_entry.unique_id.removeprefix(prefix)
            if suffix.isdigit() and int(suffix) > count:
                ent_reg.async_remove(reg_entry.entity_id)
            break


class DepartureSensor(BoardEntity, SensorEntity):
    """N-th upcoming (not cancelled) departure as timestamp."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _unrecorded_attributes = frozenset({"departures"})

    def __init__(self, coordinator: BoardCoordinator, index: int) -> None:
        """Initialize."""
        super().__init__(coordinator, _departure_key(index))
        self._attr_translation_key = "board_departure"
        self._attr_translation_placeholders = {"index": str(index + 1)}
        self._index = index

    @property
    def native_value(self) -> datetime | None:
        """Expected departure time."""
        dep = self.next_running(self._index)
        return dep.call.time if dep else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Details; the first sensor also carries the full list."""
        dep = self.next_running(self._index)
        data = self.coordinator.data
        attrs: dict[str, Any] = {
            "index": self._index + 1,
            "active": bool(data and data.active),
            "stop": self.coordinator.subentry.data.get(CONF_STOP_NAME),
            "line": dep.service.line if dep else None,
            "destination": dep.service.destination if dep else None,
            "planned": dep.call.timetabled.isoformat() if dep and dep.call.timetabled else None,
            "delay": dep.call.delay_min if dep else None,
            "realtime": dep.call.estimated is not None if dep else None,
            "platform": dep.call.bay if dep else None,
        }
        if self._index == 0:
            attrs["departures"] = [d.as_dict() for d in self.upcoming()]
        return attrs


# --------------------------------------------------------------------------- commute


class LeaveAtSensor(CommuteEntity, SensorEntity):
    """When to leave home for the n-th connection."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _unrecorded_attributes = frozenset({"connections"})

    @property
    def native_value(self) -> datetime | None:
        """Leave-home time."""
        opt = self.option()
        return opt.leave if opt else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Details of the connection; the first sensor also carries the full list."""
        opt = self.option()
        data = self.coordinator.data
        attrs: dict[str, Any] = {
            "index": self._index + 1,
            "active": bool(data and data.active),
            "station": opt.station if opt else None,
            "board_stop": opt.board_stop if opt else None,
            "lines": opt.lines if opt else None,
            "departure": opt.departure.isoformat() if opt else None,
            "arrival": opt.arrive.isoformat() if opt else None,
            "changes": opt.trip.interchanges if opt else None,
            "delay": opt.delay_min if opt else None,
        }
        if self._index == 0:
            attrs["connections"] = [o.as_dict() for o in self.connections()]
        return attrs


class StationSensor(CommuteEntity, SensorEntity):
    """Which home station to walk to."""

    _attr_device_class = SensorDeviceClass.ENUM

    def __init__(self, coordinator: CommuteCoordinator, key: str, index: int = 0) -> None:
        """Initialize."""
        super().__init__(coordinator, key, index)
        self._attr_options = list(dict.fromkeys(s.name for s in coordinator.stations))

    @property
    def native_value(self) -> str | None:
        """Station name."""
        opt = self.option()
        return opt.station if opt else None


class BoardStopSensor(CommuteEntity, SensorEntity):
    """Stop where the first vehicle is boarded (may differ from the station)."""

    @property
    def native_value(self) -> str | None:
        """Stop name."""
        opt = self.option()
        return opt.board_stop if opt else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """What to board there."""
        opt = self.option()
        first = opt.trip.pt_legs[0] if opt else None
        return {
            "line": first.service.line if first and first.service else None,
            "destination": first.service.destination if first and first.service else None,
            "platform": first.board.bay if first and first.board else None,
            "departure": opt.departure.isoformat() if opt else None,
        }


class RouteSensor(CommuteEntity, SensorEntity):
    """Lines of the connection, e.g. ``63 → 1 → 31E``."""

    @property
    def native_value(self) -> str | None:
        """Lines joined with arrows."""
        opt = self.option()
        return opt.route if opt else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Lines and the vehicle legs with stops and times."""
        opt = self.option()
        return {
            "lines": opt.lines if opt else None,
            "changes": opt.trip.interchanges if opt else None,
            "legs": [leg.as_dict() for leg in opt.trip.pt_legs] if opt else None,
        }


class CommuteDepartureSensor(CommuteEntity, SensorEntity):
    """Departure of the first vehicle of the connection."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP

    @property
    def native_value(self) -> datetime | None:
        """Departure time."""
        opt = self.option()
        return opt.departure if opt else None


class ArrivalSensor(CommuteEntity, SensorEntity):
    """Arrival at work of the connection."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP

    @property
    def native_value(self) -> datetime | None:
        """Arrival time incl. walk from the work stop."""
        opt = self.option()
        return opt.arrive if opt else None


class CommuteDelaySensor(CommuteEntity, SensorEntity):
    """Delay of the first vehicle of the connection."""

    _attr_device_class = SensorDeviceClass.DURATION
    _attr_native_unit_of_measurement = UnitOfTime.MINUTES

    @property
    def native_value(self) -> int | None:
        """Delay in minutes (None without real-time data)."""
        opt = self.option()
        return opt.delay_min if opt else None


_COMMUTE_SENSORS: dict[str, Callable[[CommuteCoordinator, str, int], SensorEntity]] = {
    "leave_at": LeaveAtSensor,
    "station": StationSensor,
    "board_stop": BoardStopSensor,
    "route": RouteSensor,
    "departure": CommuteDepartureSensor,
    "arrival": ArrivalSensor,
    "delay": CommuteDelaySensor,
}
