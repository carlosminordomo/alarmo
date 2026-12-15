# Added by Minordomo, 2026: tests for allow_open as Alarmo starts
"""Test a motion sensor with allow_open detecting as Alarmo starts with the alarm armed.

Alarmo starts at a Home Assistant restart and at a reload of its entry. A motion
sensor with allow_open detecting then, or first known detecting within the start
window, is taken as at arming: ignored until it clears, then new motion triggers.
A door still triggers, and a motion sensor that drops out and comes back after
it was known, as a Zigbee sensor rejoining, triggers as live.
"""

from typing import Any

import pytest
from homeassistant.core import State
from pytest_homeassistant_custom_component.common import mock_restore_cache

from tests.helpers import (
    advance_time,
    cleanup_timers,
    assert_alarm_state,
    setup_alarmo_entry,
    patch_alarmo_integration_dependencies,
)
from tests.factories import AreaFactory, SensorFactory
from custom_components.alarmo.sensors import START_WINDOW

ALARM_ENTITY = "alarm_control_panel.test_area_1"
MOTION = "binary_sensor.generic_area_1_motion_sensor"
DOOR = "binary_sensor.generic_area_1_door_sensor"


@pytest.fixture(autouse=True)
def expected_lingering_timers():
    """Fix expected lingering timers for tests."""
    return True


def _setup(hass: Any):
    area = AreaFactory.create_area(
        area_id="area_1", modes=["armed_away"], armed_away_exit_time=0
    )
    sensors = [
        SensorFactory.create_motion_sensor(
            entity_id=MOTION,
            modes=["armed_away"],
            allow_open=True,
            use_entry_delay=False,
        ),
        SensorFactory.create_door_sensor(
            entity_id=DOOR,
            modes=["armed_away"],
            allow_open=True,
            use_entry_delay=False,
        ),
    ]
    return setup_alarmo_entry(
        hass, areas=[area], sensors=sensors, entry_id="test_allow_open_at_start"
    )


async def _set(hass: Any, entity_id: str, state: str) -> None:
    hass.states.async_set(entity_id, state)
    await hass.async_block_till_done()


async def _start(hass: Any, entry: Any, sensors: dict[str, str]) -> None:
    for entity_id, state in sensors.items():
        await _set(hass, entity_id, state)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def _restart(hass: Any, entry: Any, sensors: dict[str, str]) -> None:
    """Alarmo starting with the alarm restored armed, the sensors as given."""
    mock_restore_cache(
        hass, [State(ALARM_ENTITY, "armed_away", {"arm_mode": "armed_away"})]
    )
    await _start(hass, entry, sensors)


async def _reload(hass: Any, entry: Any, sensors: dict[str, str]) -> None:
    """Alarmo armed past the sensors with allow_open as given, then reloaded."""
    await _start(hass, entry, sensors)
    await hass.services.async_call(
        "alarmo",
        "arm",
        {"entity_id": ALARM_ENTITY, "code": "1234", "mode": "away"},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert_alarm_state(hass, ALARM_ENTITY, "armed_away")
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()


STARTS = [pytest.param(_restart, id="restart"), pytest.param(_reload, id="reload")]


@pytest.mark.asyncio
@pytest.mark.parametrize("start", STARTS)
async def test_a_motion_sensor_detecting_as_alarmo_starts_triggers_once_it_clears(
    hass: Any, enable_custom_integrations: Any, start: Any
) -> None:
    """A motion sensor detecting as Alarmo starts is ignored until it clears."""
    storage, entry = _setup(hass)
    with patch_alarmo_integration_dependencies(storage):
        await start(hass, entry, {MOTION: "on", DOOR: "off"})
        await advance_time(hass, 1)
        assert_alarm_state(hass, ALARM_ENTITY, "armed_away")

        await _set(hass, MOTION, "off")
        await _set(hass, MOTION, "on")
        await advance_time(hass, 1)
        assert_alarm_state(hass, ALARM_ENTITY, "triggered")
        await cleanup_timers(hass)


@pytest.mark.asyncio
@pytest.mark.parametrize("first", ["unknown", "unavailable"])
async def test_a_motion_sensor_first_known_detecting_as_alarmo_starts_waits(
    hass: Any, enable_custom_integrations: Any, first: str
) -> None:
    """A motion sensor first known detecting after a restart waits until it clears."""
    storage, entry = _setup(hass)
    with patch_alarmo_integration_dependencies(storage):
        await _restart(hass, entry, {MOTION: first, DOOR: "off"})
        await advance_time(hass, 1)

        await _set(hass, MOTION, "on")
        await advance_time(hass, 1)
        assert_alarm_state(hass, ALARM_ENTITY, "armed_away")

        await _set(hass, MOTION, "off")
        await _set(hass, MOTION, "on")
        await advance_time(hass, 1)
        assert_alarm_state(hass, ALARM_ENTITY, "triggered")
        await cleanup_timers(hass)


@pytest.mark.asyncio
@pytest.mark.parametrize("start", STARTS)
async def test_a_door_open_as_alarmo_starts_still_triggers(
    hass: Any, enable_custom_integrations: Any, start: Any
) -> None:
    """A door with allow_open open as Alarmo starts with the alarm armed triggers."""
    storage, entry = _setup(hass)
    with patch_alarmo_integration_dependencies(storage):
        await start(hass, entry, {MOTION: "off", DOOR: "on"})
        await advance_time(hass, 1)
        assert_alarm_state(hass, ALARM_ENTITY, "triggered")
        await cleanup_timers(hass)


@pytest.mark.asyncio
@pytest.mark.parametrize("start", STARTS)
async def test_a_motion_sensor_rejoining_after_the_start_triggers(
    hass: Any, enable_custom_integrations: Any, start: Any
) -> None:
    """A motion sensor known at the start that drops out and comes back triggers."""
    storage, entry = _setup(hass)
    with patch_alarmo_integration_dependencies(storage):
        await start(hass, entry, {MOTION: "off", DOOR: "off"})
        await advance_time(hass, 1)
        assert_alarm_state(hass, ALARM_ENTITY, "armed_away")

        await _set(hass, MOTION, "unavailable")
        await _set(hass, MOTION, "on")
        await advance_time(hass, 1)
        assert_alarm_state(hass, ALARM_ENTITY, "triggered")
        await cleanup_timers(hass)


@pytest.mark.asyncio
async def test_a_motion_sensor_first_known_after_the_start_window_triggers(
    hass: Any, enable_custom_integrations: Any
) -> None:
    """A motion sensor unknown until the start window ends is live: it triggers."""
    storage, entry = _setup(hass)
    with patch_alarmo_integration_dependencies(storage):
        await _restart(hass, entry, {MOTION: "unknown", DOOR: "off"})
        await advance_time(hass, START_WINDOW + 1)
        assert_alarm_state(hass, ALARM_ENTITY, "armed_away")

        await _set(hass, MOTION, "on")
        await advance_time(hass, 1)
        assert_alarm_state(hass, ALARM_ENTITY, "triggered")
        await cleanup_timers(hass)
