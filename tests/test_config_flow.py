"""Config flow and subentry flow tests."""

from __future__ import annotations

from http import HTTPStatus

import pytest
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMockResponse
from yarl import URL as YURL

from homeassistant import config_entries
from homeassistant.const import CONF_NAME, CONF_URL
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er

from custom_components.uhrturm_oepnv.const import (
    LOGIC_AND,
    LOGIC_OR,
    ACTIVATION_ALWAYS,
    ACTIVATION_ENTITY,
    ACTIVATION_SCHEDULE,
    CONF_ACTIVATION,
    CONF_ACTIVATION_LOGIC,
    CONF_COUNT,
    CONF_DELAY_THRESHOLD,
    CONF_DESTINATION,
    CONF_END_TIME,
    CONF_LINES,
    CONF_MIN_MINUTES,
    CONF_REF,
    CONF_REQUESTOR_REF,
    CONF_SCAN_INTERVAL,
    CONF_SENSOR_COUNT,
    CONF_START_TIME,
    CONF_STATIONS,
    CONF_STOP_REF,
    CONF_TOWARDS_NAME,
    CONF_TOWARDS_QUERY,
    CONF_TOWARDS_REF,
    CONF_TRIGGER_ENTITY,
    CONF_WALK_MIN,
    CONF_WEEKDAYS,
    DOMAIN,
    SUBENTRY_BOARD,
    SUBENTRY_COMMUTE,
)

from .conftest import NOW, URL, setup_entry

pytestmark = pytest.mark.freeze_time(NOW)


async def test_user_flow(hass: HomeAssistant, mock_trias) -> None:
    """Create the endpoint entry."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_URL: URL, CONF_REQUESTOR_REF: "key"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "trias.example.org"
    assert result["data"] == {CONF_URL: URL, CONF_REQUESTOR_REF: "key"}
    sent = mock_trias.mock_calls[-1][2].decode()
    assert "<siri:RequestorRef>key</siri:RequestorRef>" in sent


@pytest.mark.parametrize(
    ("response", "error"),
    [
        ({"status": HTTPStatus.FORBIDDEN}, "invalid_auth"),
        ({"status": HTTPStatus.NOT_FOUND, "text": "nope"}, "cannot_connect"),
        ({"text": "<html>not trias</html>"}, "invalid_response"),
    ],
)
async def test_user_flow_errors(
    hass: HomeAssistant, mock_trias, trias_router, response, error
) -> None:
    """Errors are shown and the flow can recover."""
    trias_router["location"] = lambda body: AiohttpClientMockResponse("post", YURL(URL), **response)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_URL: URL, CONF_REQUESTOR_REF: "key"}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": error}

    del trias_router["location"]
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_URL: URL, CONF_REQUESTOR_REF: "key"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_user_flow_duplicate(hass: HomeAssistant, config_entry, mock_trias) -> None:
    """Same URL and key -> abort."""
    config_entry.add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_URL: URL, CONF_REQUESTOR_REF: "secret-key"}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_reauth(hass: HomeAssistant, config_entry, mock_trias) -> None:
    """New key via reauth."""
    await setup_entry(hass, config_entry)
    result = await config_entry.start_reauth_flow(hass)
    assert result["step_id"] == "reauth_confirm"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_REQUESTOR_REF: "new-key"}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert config_entry.data[CONF_REQUESTOR_REF] == "new-key"
    await hass.async_block_till_done()  # let the entry reload finish


async def test_reconfigure(hass: HomeAssistant, config_entry, mock_trias) -> None:
    """Change URL."""
    await setup_entry(hass, config_entry)
    result = await config_entry.start_reconfigure_flow(hass)
    assert result["step_id"] == "reconfigure"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_URL: URL, CONF_REQUESTOR_REF: "other"}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert config_entry.data[CONF_REQUESTOR_REF] == "other"
    await hass.async_block_till_done()  # let the entry reload finish


async def _start_subflow(hass: HomeAssistant, entry, subentry_type: str):
    return await hass.config_entries.subentries.async_init(
        (entry.entry_id, subentry_type), context={"source": config_entries.SOURCE_USER}
    )


async def test_board_subentry(hass: HomeAssistant, config_entry, mock_trias) -> None:
    """Add a departure board: search, select, filters, direction."""
    await setup_entry(hass, config_entry)
    result = await _start_subflow(hass, config_entry, SUBENTRY_BOARD)
    assert result["step_id"] == "user"
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {"query": "Krenngasse"}
    )
    assert result["step_id"] == "select_stop"
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {CONF_STOP_REF: "at:46:5001"}
    )
    assert result["step_id"] == "filters"
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Zum Hbf",
            CONF_TOWARDS_QUERY: "Jakominiplatz",
            CONF_LINES: "58, 63",
            CONF_ACTIVATION: [ACTIVATION_ALWAYS],
            CONF_COUNT: 4,
            CONF_MIN_MINUTES: 2,
            CONF_DELAY_THRESHOLD: 5,
            CONF_SCAN_INTERVAL: 60,
        },
    )
    assert result["step_id"] == "select_towards"
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {CONF_TOWARDS_REF: "at:46:5002"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    sub = next(s for s in config_entry.subentries.values() if s.title == "Zum Hbf")
    assert sub.data[CONF_STOP_REF] == "at:46:5001"
    assert sub.data[CONF_LINES] == ["58", "63"]
    assert sub.data[CONF_TOWARDS_REF] == "at:46:5002"
    assert sub.data[CONF_TOWARDS_NAME] == "Jakominiplatz"
    assert sub.data[CONF_COUNT] == 4
    assert sub.data[CONF_ACTIVATION] == [ACTIVATION_ALWAYS]
    assert CONF_WEEKDAYS not in sub.data

    # reconfigure: direction by name match, no lines, both restrictions
    result = await config_entry.start_subentry_reconfigure_flow(hass, sub.subentry_id)
    assert result["step_id"] == "filters"
    filters = {
        CONF_NAME: "Zum Hbf",
        CONF_TOWARDS_QUERY: "Hauptbahnhof",
        CONF_ACTIVATION: [ACTIVATION_ALWAYS, ACTIVATION_ENTITY],
        CONF_COUNT: 4,
        CONF_MIN_MINUTES: 0,
        CONF_DELAY_THRESHOLD: 5,
        CONF_SCAN_INTERVAL: 60,
    }
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], filters)
    assert result["errors"] == {CONF_ACTIVATION: "always_exclusive"}

    filters[CONF_ACTIVATION] = [ACTIVATION_SCHEDULE, ACTIVATION_ENTITY]
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], filters)
    assert result["step_id"] == "select_towards"
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {CONF_TOWARDS_REF: "__name__"}
    )
    assert result["step_id"] == "schedule"
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        {CONF_WEEKDAYS: ["sat", "sun"], CONF_START_TIME: "08:00:00", CONF_END_TIME: "20:00:00"},
    )
    assert result["step_id"] == "trigger"
    key = next(k for k in result["data_schema"].schema if k == CONF_ACTIVATION_LOGIC)
    assert key.description == {"suggested_value": LOGIC_AND}
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        {CONF_TRIGGER_ENTITY: "binary_sensor.someone_home", CONF_ACTIVATION_LOGIC: LOGIC_AND},
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    sub = config_entry.subentries[sub.subentry_id]
    assert sub.data[CONF_TOWARDS_REF] is None
    assert sub.data[CONF_TOWARDS_NAME] == "Hauptbahnhof"
    assert sub.data[CONF_LINES] == []
    assert sub.data[CONF_ACTIVATION] == [ACTIVATION_SCHEDULE, ACTIVATION_ENTITY]
    assert sub.data[CONF_WEEKDAYS] == ["sat", "sun"]
    assert sub.data[CONF_TRIGGER_ENTITY] == "binary_sensor.someone_home"
    assert sub.data[CONF_ACTIVATION_LOGIC] == LOGIC_AND

    # back to all the time (same direction, so no direction step): details are dropped
    result = await config_entry.start_subentry_reconfigure_flow(hass, sub.subentry_id)
    key = next(k for k in result["data_schema"].schema if k == CONF_ACTIVATION)
    assert key.description == {"suggested_value": [ACTIVATION_SCHEDULE, ACTIVATION_ENTITY]}
    filters[CONF_ACTIVATION] = [ACTIVATION_ALWAYS]
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], filters)
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    sub = config_entry.subentries[sub.subentry_id]
    assert sub.data[CONF_ACTIVATION] == [ACTIVATION_ALWAYS]
    for key in (CONF_WEEKDAYS, CONF_START_TIME, CONF_END_TIME, CONF_TRIGGER_ENTITY):
        assert key not in sub.data


async def test_board_reconfigure_old_board(hass: HomeAssistant, config_entry, mock_trias) -> None:
    """Boards saved before the option existed are polled all the time."""
    await setup_entry(hass, config_entry)
    sub = next(s for s in config_entry.subentries.values() if s.subentry_type == SUBENTRY_BOARD)
    assert CONF_ACTIVATION not in sub.data
    result = await config_entry.start_subentry_reconfigure_flow(hass, sub.subentry_id)
    key = next(k for k in result["data_schema"].schema if k == CONF_ACTIVATION)
    assert key.description == {"suggested_value": [ACTIVATION_ALWAYS]}


async def test_board_subentry_no_results(
    hass: HomeAssistant, config_entry, mock_trias, trias_router
) -> None:
    """Empty search -> field error."""
    await setup_entry(hass, config_entry)
    from .conftest import fixture

    trias_router["location"] = lambda body: fixture("error_no_results.xml").replace(
        "StopEventResponse", "LocationInformationResponse"
    )
    result = await _start_subflow(hass, config_entry, SUBENTRY_BOARD)
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {"query": "xyz"}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"query": "no_stops_found"}


async def test_commute_subentry(hass: HomeAssistant, config_entry, mock_trias) -> None:
    """Add a commute with two home stations."""
    await setup_entry(hass, config_entry)
    result = await _start_subflow(hass, config_entry, SUBENTRY_COMMUTE)
    assert result["step_id"] == "station_search"

    for ref, walk in (("at:46:5001", 4), ("at:46:5002", 8)):
        result = await hass.config_entries.subentries.async_configure(
            result["flow_id"], {"query": "Krenngasse"}
        )
        assert result["step_id"] == "station_select"
        result = await hass.config_entries.subentries.async_configure(
            result["flow_id"], {CONF_REF: ref, CONF_WALK_MIN: walk}
        )
        assert result["type"] is FlowResultType.MENU
        if ref == "at:46:5001":
            result = await hass.config_entries.subentries.async_configure(
                result["flow_id"], {"next_step_id": "station_search"}
            )

    # picking a station again updates its walking time instead of duplicating it
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {"next_step_id": "station_search"}
    )
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {"query": "Krenngasse"}
    )
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {CONF_REF: "at:46:5001", CONF_WALK_MIN: 1}
    )
    assert result["type"] is FlowResultType.MENU
    assert result["description_placeholders"]["stations"] == (
        "Krenngasse (1 min), Jakominiplatz (8 min)"
    )


async def test_commute_subentry_full(hass: HomeAssistant, config_entry, mock_trias) -> None:
    """Station -> destination -> settings -> entry; then reconfigure."""
    await setup_entry(hass, config_entry)
    result = await _start_subflow(hass, config_entry, SUBENTRY_COMMUTE)
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {"query": "Krenngasse"}
    )
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {CONF_REF: "at:46:5001", CONF_WALK_MIN: 4}
    )
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {"next_step_id": "destination_search"}
    )
    assert result["step_id"] == "destination_search"
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {"query": "Krenngasse"}
    )
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {CONF_REF: "at:46:5002", CONF_WALK_MIN: 2}
    )
    assert result["step_id"] == "settings"

    settings = {
        CONF_NAME: "Arbeit",
        CONF_ACTIVATION: [],
        CONF_SCAN_INTERVAL: 2,
        CONF_COUNT: 3,
        CONF_SENSOR_COUNT: 4,
        CONF_DELAY_THRESHOLD: 4,
    }
    # the sensor-count field exists only in the commute settings
    assert CONF_SENSOR_COUNT in result["data_schema"].schema
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], settings)
    assert result["errors"] == {CONF_ACTIVATION: "no_activation"}

    # "always" excludes the restrictions
    settings[CONF_ACTIVATION] = [ACTIVATION_ALWAYS, ACTIVATION_SCHEDULE]
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], settings)
    assert result["errors"] == {CONF_ACTIVATION: "always_exclusive"}

    settings[CONF_ACTIVATION] = [ACTIVATION_SCHEDULE]
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], settings)
    assert result["errors"] == {CONF_SENSOR_COUNT: "sensor_count_too_high"}

    settings[CONF_SENSOR_COUNT] = 2
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], settings)
    assert result["step_id"] == "schedule"

    schedule = {CONF_WEEKDAYS: [], CONF_START_TIME: "06:00:00", CONF_END_TIME: "06:00:00"}
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], schedule)
    assert result["errors"] == {CONF_WEEKDAYS: "no_weekdays"}

    schedule[CONF_WEEKDAYS] = ["fri", "mon"]
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], schedule)
    assert result["errors"] == {CONF_END_TIME: "empty_window"}

    schedule[CONF_END_TIME] = "08:30:00"
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], schedule)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    sub = next(s for s in config_entry.subentries.values() if s.title == "Arbeit")
    assert sub.data[CONF_ACTIVATION] == [ACTIVATION_SCHEDULE]
    assert sub.data[CONF_WEEKDAYS] == ["mon", "fri"]
    assert sub.data[CONF_COUNT] == 3
    assert sub.data[CONF_SENSOR_COUNT] == 2
    assert sub.data[CONF_STATIONS] == [
        {CONF_REF: "at:46:5001", "name": "Krenngasse", CONF_WALK_MIN: 4}
    ]
    assert sub.data[CONF_DESTINATION][CONF_REF] == "at:46:5002"

    result = await config_entry.start_subentry_reconfigure_flow(hass, sub.subentry_id)
    assert result["step_id"] == "settings"
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], settings)
    assert result["step_id"] == "schedule"
    schedule[CONF_END_TIME] = "09:30:00"
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], schedule)
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    sub = config_entry.subentries[sub.subentry_id]
    assert sub.data[CONF_END_TIME] == "09:30:00"
    assert sub.data[CONF_STATIONS][0][CONF_REF] == "at:46:5001"

    # switch to an entity trigger: the schedule is dropped
    result = await config_entry.start_subentry_reconfigure_flow(hass, sub.subentry_id)
    settings[CONF_ACTIVATION] = [ACTIVATION_ENTITY]
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], settings)
    assert result["step_id"] == "trigger"
    assert CONF_ACTIVATION_LOGIC not in result["data_schema"].schema  # entity only
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {CONF_TRIGGER_ENTITY: "input_boolean.commute"}
    )
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    sub = config_entry.subentries[sub.subentry_id]
    assert sub.data[CONF_ACTIVATION] == [ACTIVATION_ENTITY]
    assert sub.data[CONF_TRIGGER_ENTITY] == "input_boolean.commute"
    assert CONF_WEEKDAYS not in sub.data
    assert CONF_ACTIVATION_LOGIC not in sub.data
    assert sub.data[CONF_COUNT] == 3

    # both restrictions: schedule, then entity (suggested from before)
    result = await config_entry.start_subentry_reconfigure_flow(hass, sub.subentry_id)
    settings[CONF_ACTIVATION] = [ACTIVATION_ENTITY, ACTIVATION_SCHEDULE]
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], settings)
    assert result["step_id"] == "schedule"
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], schedule)
    assert result["step_id"] == "trigger"
    key = next(k for k in result["data_schema"].schema if k == CONF_TRIGGER_ENTITY)
    assert key.description == {"suggested_value": "input_boolean.commute"}
    key = next(k for k in result["data_schema"].schema if k == CONF_ACTIVATION_LOGIC)
    assert key.description == {"suggested_value": LOGIC_AND}
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        {CONF_TRIGGER_ENTITY: "input_boolean.commute", CONF_ACTIVATION_LOGIC: LOGIC_OR},
    )
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    sub = config_entry.subentries[sub.subentry_id]
    assert sub.data[CONF_ACTIVATION] == [ACTIVATION_SCHEDULE, ACTIVATION_ENTITY]
    assert sub.data[CONF_WEEKDAYS] == ["mon", "fri"]
    assert sub.data[CONF_TRIGGER_ENTITY] == "input_boolean.commute"
    assert sub.data[CONF_ACTIVATION_LOGIC] == LOGIC_OR

    # all the time: no further step, schedule and entity are dropped
    result = await config_entry.start_subentry_reconfigure_flow(hass, sub.subentry_id)
    key = next(k for k in result["data_schema"].schema if k == CONF_ACTIVATION)
    assert key.description == {"suggested_value": [ACTIVATION_SCHEDULE, ACTIVATION_ENTITY]}
    settings[CONF_ACTIVATION] = [ACTIVATION_ALWAYS]
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], settings)
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    sub = config_entry.subentries[sub.subentry_id]
    assert sub.data[CONF_ACTIVATION] == [ACTIVATION_ALWAYS]
    assert CONF_WEEKDAYS not in sub.data
    assert CONF_TRIGGER_ENTITY not in sub.data
    assert CONF_ACTIVATION_LOGIC not in sub.data


@pytest.mark.parametrize(
    ("stored", "suggested"),
    [
        (None, [ACTIVATION_SCHEDULE]),  # before the option existed
        (ACTIVATION_ENTITY, [ACTIVATION_ENTITY]),  # single choice of 0.4.0
        ([ACTIVATION_ALWAYS], [ACTIVATION_ALWAYS]),
    ],
)
async def test_commute_reconfigure_old_activation(
    hass: HomeAssistant, config_entry, mock_trias, stored, suggested
) -> None:
    """Older stored activations are shown in the new form."""
    sub = next(s for s in config_entry.subentries.values() if s.subentry_type == SUBENTRY_COMMUTE)
    config_entry.add_to_hass(hass)
    data = {k: v for k, v in sub.data.items() if k != CONF_ACTIVATION}
    if stored is not None:
        data[CONF_ACTIVATION] = stored
    hass.config_entries.async_update_subentry(config_entry, sub, data=data)
    await setup_entry(hass, config_entry)

    result = await config_entry.start_subentry_reconfigure_flow(hass, sub.subentry_id)
    key = next(k for k in result["data_schema"].schema if k == CONF_ACTIVATION)
    assert key.description == {"suggested_value": suggested}


async def test_commute_subentry_addresses(hass: HomeAssistant, config_entry, mock_trias) -> None:
    """Start and destination can be addresses; the planner does the walking."""
    await setup_entry(hass, config_entry)
    result = await _start_subflow(hass, config_entry, SUBENTRY_COMMUTE)
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {"query": "Krenngasse 12"}
    )
    assert "<Type>address</Type>" in mock_trias.mock_calls[-1][2].decode()
    assert result["step_id"] == "station_select"
    labels = [o["label"] for o in result["data_schema"].schema[CONF_REF].config["options"]]
    assert "🏠 Krenngasse 12 (Graz)" in labels
    assert "Krenngasse (Graz) [at:46:5001]" in labels

    # the walking time is ignored for addresses
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {CONF_REF: "geo:47.0651,15.4592", CONF_WALK_MIN: 5}
    )
    assert result["description_placeholders"]["stations"] == "Krenngasse 12 (0 min)"
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {"next_step_id": "destination_search"}
    )
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {"query": "Krenngasse 14"}
    )
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {CONF_REF: "geo:47.0653,15.4594", CONF_WALK_MIN: 3}
    )
    assert result["step_id"] == "settings"
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Tür zu Tür",
            CONF_ACTIVATION: [ACTIVATION_SCHEDULE],
            CONF_SCAN_INTERVAL: 2,
            CONF_COUNT: 3,
            CONF_SENSOR_COUNT: 1,
            CONF_DELAY_THRESHOLD: 5,
        },
    )
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        {CONF_WEEKDAYS: ["mon"], CONF_START_TIME: "06:00:00", CONF_END_TIME: "09:00:00"},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    sub = next(s for s in config_entry.subentries.values() if s.title == "Tür zu Tür")
    assert sub.data[CONF_STATIONS] == [
        {CONF_REF: "geo:47.0651,15.4592", "name": "Krenngasse 12", CONF_WALK_MIN: 0}
    ]
    assert sub.data[CONF_DESTINATION] == {
        CONF_REF: "geo:47.0653,15.4594",
        "name": "Krenngasse 14",
        CONF_WALK_MIN: 0,
    }

    # the new commute is planned from the coordinates: leave = trip start (05:32Z)
    entity_id = er.async_get(hass).async_get_entity_id(
        "sensor", DOMAIN, f"{sub.subentry_id}_leave_at"
    )
    state = hass.states.get(entity_id)
    assert state.state == "2026-11-16T05:32:00+00:00"
    assert state.attributes["station"] == "Krenngasse 12"
    assert state.attributes["board_stop"] == "Krenngasse"
    # from an address, the boarding stop differs from the configured station
    board_id = er.async_get(hass).async_get_entity_id(
        "sensor", DOMAIN, f"{sub.subentry_id}_board_stop"
    )
    assert hass.states.get(board_id).state == "Krenngasse"


async def test_subentry_requires_loaded_entry(hass: HomeAssistant, config_entry) -> None:
    """Subentries can only be added to a loaded entry."""
    config_entry.add_to_hass(hass)
    result = await _start_subflow(hass, config_entry, SUBENTRY_BOARD)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "entry_not_loaded"
