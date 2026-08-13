"""Tests for ChoreCalendarCoordinator."""

from __future__ import annotations

import asyncio
from datetime import datetime, time, timedelta, timezone
from unittest.mock import AsyncMock, patch

import pytest

from custom_components.chore_calendar.const import EVENT_STATUS_CHANGED, ChoreEventSource, ChoreStatus, ChoreType
from custom_components.chore_calendar.coordinator import ChoreCalendarCoordinator
from custom_components.chore_calendar.models import IntervalChore, OneshotChore, ScheduledChore
from custom_components.chore_calendar.store import ChoreStore
from homeassistant.core import ServiceRegistry

TZ = timezone(timedelta(hours=-5))


async def _setup_coordinator(hass, store: ChoreStore) -> ChoreCalendarCoordinator:
    """Create and do first refresh of a coordinator."""
    coordinator = ChoreCalendarCoordinator(hass, store)
    await coordinator.async_refresh()
    return coordinator


@pytest.mark.usefixtures("enable_custom_integrations")
async def test_coordinator_returns_chores(hass):
    """Coordinator data contains all chores from the store."""
    store = ChoreStore(hass, "test")
    await store.async_load()

    chore = IntervalChore(
        uid="test_chore",
        chore_name="Test",
        chore_type=ChoreType.INTERVAL,
        freq="daily",
        interval=1,
    )
    await store.async_create_chore(chore)

    coordinator = await _setup_coordinator(hass, store)

    assert "test_chore" in coordinator.data
    assert coordinator.data["test_chore"].chore_name == "Test"


@pytest.mark.usefixtures("enable_custom_integrations")
async def test_coordinator_fires_event_on_status_change(hass):
    """Coordinator fires a status change event when a chore's status transitions."""
    store = ChoreStore(hass, "test")
    await store.async_load()

    # Create a chore that is currently COMPLETED (completed this morning).
    chore = ScheduledChore(
        uid="medicine",
        chore_name="Medicine",
        chore_type=ChoreType.SCHEDULED,
        time=time(8, 0),
        pending_period=timedelta(hours=3),
        grace_period=timedelta(hours=1),
        last_completed=datetime(2026, 3, 30, 7, 0, tzinfo=TZ),
    )
    await store.async_create_chore(chore)

    # First refresh at 07:30 — status is COMPLETED, establishes baseline.
    with patch("homeassistant.util.dt.now", return_value=datetime(2026, 3, 30, 7, 30, tzinfo=TZ)):
        coordinator = await _setup_coordinator(hass, store)

    events: list = []
    hass.bus.async_listen(EVENT_STATUS_CHANGED, events.append)

    # Time advances to next day's due window (08:30) — status transitions to DUE.
    with patch("homeassistant.util.dt.now", return_value=datetime(2026, 3, 31, 8, 30, tzinfo=TZ)):
        await coordinator.async_refresh()
    await hass.async_block_till_done()

    assert len(events) == 1
    assert events[0].data["uid"] == "medicine"
    assert events[0].data["from_status"] == "completed"
    assert events[0].data["to_status"] == "due"


@pytest.mark.usefixtures("enable_custom_integrations")
async def test_coordinator_no_event_when_status_unchanged(hass):
    """No event fires when the chore status does not change between refreshes."""
    store = ChoreStore(hass, "test")
    await store.async_load()

    chore = IntervalChore(
        uid="test",
        chore_name="Test",
        chore_type=ChoreType.INTERVAL,
        freq="daily",
        interval=30,
    )
    await store.async_create_chore(chore)

    coordinator = await _setup_coordinator(hass, store)

    events: list = []
    hass.bus.async_listen(EVENT_STATUS_CHANGED, events.append)

    await coordinator.async_refresh()
    await hass.async_block_till_done()

    assert len(events) == 0


@pytest.mark.usefixtures("enable_custom_integrations")
async def test_coordinator_cleans_up_deleted_chores(hass):
    """Deleting a chore removes it from coordinator data and does not fire stale events."""
    store = ChoreStore(hass, "test")
    await store.async_load()

    chore = IntervalChore(
        uid="temp",
        chore_name="Temp",
        chore_type=ChoreType.INTERVAL,
        freq="daily",
        interval=1,
    )
    await store.async_create_chore(chore)
    coordinator = await _setup_coordinator(hass, store)

    assert "temp" in coordinator.data

    events: list = []
    hass.bus.async_listen(EVENT_STATUS_CHANGED, events.append)

    await store.async_delete_chore("temp")
    await coordinator.async_refresh()
    await hass.async_block_till_done()

    assert "temp" not in coordinator.data
    # No spurious events for the deleted chore.
    assert len(events) == 0


@pytest.mark.usefixtures("enable_custom_integrations")
async def test_coordinator_source_marker_consumed_once(hass):
    """A pending source is consumed exactly once and falls back to schedule."""
    store = ChoreStore(hass, "test")
    await store.async_load()

    chore = ScheduledChore(
        uid="medicine",
        chore_name="Medicine",
        chore_type=ChoreType.SCHEDULED,
        time=time(8, 0),
        pending_period=timedelta(hours=3),
        grace_period=timedelta(hours=1),
        last_completed=datetime(2026, 3, 30, 7, 0, tzinfo=TZ),
    )
    await store.async_create_chore(chore)

    # Baseline refresh at 07:30 — status COMPLETED.
    with patch("homeassistant.util.dt.now", return_value=datetime(2026, 3, 30, 7, 30, tzinfo=TZ)):
        coordinator = await _setup_coordinator(hass, store)

    # Simulate an uncomplete: revert and tag the uid with source=uncomplete.
    stored = store.get_chore("medicine")
    assert stored is not None
    stored.revert_completion()
    await store.async_update_chore(stored)
    coordinator.mark_source("medicine", ChoreEventSource.UNCOMPLETE)

    events: list = []
    hass.bus.async_listen(EVENT_STATUS_CHANGED, events.append)

    with patch("homeassistant.util.dt.now", return_value=datetime(2026, 3, 30, 7, 30, tzinfo=TZ)):
        await coordinator.async_refresh()
    await hass.async_block_till_done()

    assert len(events) == 1
    assert events[0].data["uid"] == "medicine"
    assert events[0].data["source"] == ChoreEventSource.UNCOMPLETE

    # Marker is consumed — a subsequent natural transition falls back to "schedule".
    events.clear()
    with patch("homeassistant.util.dt.now", return_value=datetime(2026, 3, 31, 8, 30, tzinfo=TZ)):
        await coordinator.async_refresh()
    await hass.async_block_till_done()

    assert events[0].data["source"] == ChoreEventSource.SCHEDULE


# ---------------------------------------------------------------------------
# One-shot automatic actions
# ---------------------------------------------------------------------------
@pytest.mark.usefixtures("enable_custom_integrations")
async def test_oneshot_execute_actions_with_no_actions_returns_true(hass):
    """A one-shot without actions succeeds without making service calls."""
    store = ChoreStore(hass, "test")
    await store.async_load()

    coordinator = ChoreCalendarCoordinator(hass, store)

    chore = OneshotChore(
        uid="test",
        chore_name="Test",
        chore_type=ChoreType.ONESHOT,
        actions=[],
    )

    with patch.object(ServiceRegistry, "async_call", new=AsyncMock()) as async_call:
        result = await coordinator._execute_actions(chore)  # noqa: SLF001

    assert result is True
    async_call.assert_not_awaited()


@pytest.mark.usefixtures("enable_custom_integrations")
async def test_oneshot_execute_single_action(hass):
    """A single action is executed with the expected service data and target."""
    store = ChoreStore(hass, "test")
    await store.async_load()

    coordinator = ChoreCalendarCoordinator(hass, store)

    chore = OneshotChore(
        uid="test",
        chore_name="Test",
        chore_type=ChoreType.ONESHOT,
        actions=[
            {
                "action": "light.turn_on",
                "target": {
                    "entity_id": "light.soggiorno",
                },
                "data": {
                    "brightness_pct": 70,
                },
            }
        ],
    )

    with patch.object(ServiceRegistry, "async_call", new=AsyncMock()) as async_call:
        result = await coordinator._execute_actions(chore)  # noqa: SLF001

    assert result is True
    async_call.assert_awaited_once_with(
        "light",
        "turn_on",
        service_data={"brightness_pct": 70},
        target={"entity_id": "light.soggiorno"},
        blocking=True,
    )


@pytest.mark.usefixtures("enable_custom_integrations")
async def test_oneshot_execute_multiple_actions_in_order(hass):
    """All actions are executed in the configured order."""
    store = ChoreStore(hass, "test")
    await store.async_load()

    coordinator = ChoreCalendarCoordinator(hass, store)

    chore = OneshotChore(
        uid="test",
        chore_name="Test",
        chore_type=ChoreType.ONESHOT,
        actions=[
            {
                "action": "light.turn_on",
                "target": {
                    "entity_id": "light.soggiorno",
                },
            },
            {
                "action": "vacuum.start",
                "target": {
                    "entity_id": "vacuum.roomba",
                },
            },
            {
                "action": "notify.mobile_app_phone",
                "data": {
                    "message": "Pulizia avviata",
                },
            },
        ],
    )

    with patch.object(
        ServiceRegistry,
        "async_call",
        new=AsyncMock(),
    ) as async_call:
        result = await coordinator._execute_actions(chore)  # noqa: SLF001

    assert result is True
    assert async_call.await_count == 3

    assert async_call.await_args_list[0].args == ("light", "turn_on")
    assert async_call.await_args_list[1].args == ("vacuum", "start")
    assert async_call.await_args_list[2].args == ("notify", "mobile_app_phone")


@pytest.mark.usefixtures("enable_custom_integrations")
async def test_oneshot_execute_actions_continues_after_failure(hass):
    """A failed action does not prevent subsequent actions from running."""
    store = ChoreStore(hass, "test")
    await store.async_load()

    coordinator = ChoreCalendarCoordinator(hass, store)

    chore = OneshotChore(
        uid="test",
        chore_name="Test",
        chore_type=ChoreType.ONESHOT,
        actions=[
            {
                "action": "light.turn_on",
                "target": {
                    "entity_id": "light.soggiorno",
                },
            },
            {
                "action": "vacuum.start",
                "target": {
                    "entity_id": "vacuum.roomba",
                },
            },
            {
                "action": "notify.mobile_app_phone",
                "data": {
                    "message": "Pulizia avviata",
                },
            },
        ],
    )

    async_call = AsyncMock(
        side_effect=[
            None,
            RuntimeError("Roomba unavailable"),
            None,
        ]
    )

    with patch.object(ServiceRegistry, "async_call", new=async_call):
        result = await coordinator._execute_actions(chore)  # noqa: SLF001

    assert result is False
    assert async_call.await_count == 3


@pytest.mark.usefixtures("enable_custom_integrations")
async def test_oneshot_execute_actions_continues_after_multiple_failures(hass):
    """All actions are attempted even when multiple actions fail."""
    store = ChoreStore(hass, "test")
    await store.async_load()

    coordinator = ChoreCalendarCoordinator(hass, store)

    chore = OneshotChore(
        uid="test",
        chore_name="Test",
        chore_type=ChoreType.ONESHOT,
        actions=[
            {
                "action": "light.turn_on",
            },
            {
                "action": "vacuum.start",
            },
            {
                "action": "notify.mobile_app_phone",
            },
        ],
    )

    async_call = AsyncMock(
        side_effect=[
            RuntimeError("Light unavailable"),
            None,
            RuntimeError("Notification failed"),
        ]
    )

    with patch.object(ServiceRegistry, "async_call", new=async_call):
        result = await coordinator._execute_actions(chore)  # noqa: SLF001

    assert result is False
    assert async_call.await_count == 3


@pytest.mark.usefixtures("enable_custom_integrations")
async def test_oneshot_actions_success_completes_chore(hass):
    """Successful automatic actions complete a due one-shot chore."""
    store = ChoreStore(hass, "test")
    await store.async_load()

    chore = OneshotChore(
        uid="roomba",
        chore_name="Pulire il pavimento",
        chore_type=ChoreType.ONESHOT,
        due_datetime=datetime(2026, 4, 15, 12, 0, tzinfo=TZ),
        actions=[
            {
                "action": "vacuum.start",
                "target": {"entity_id": "vacuum.roomba"},
            },
            {
                "action": "notify.mobile_app_phone",
                "data": {"message": "Pulizia avviata"},
            },
        ],
    )
    await store.async_create_chore(chore)

    # First refresh before the due time establishes the baseline.
    with patch(
        "homeassistant.util.dt.now",
        return_value=datetime(2026, 4, 15, 11, 59, tzinfo=TZ),
    ):
        coordinator = await _setup_coordinator(hass, store)

    events: list = []
    hass.bus.async_listen(EVENT_STATUS_CHANGED, events.append)

    async_call = AsyncMock()

    # Second refresh reaches the due time and executes the actions.
    with (
        patch(
            "homeassistant.util.dt.now",
            return_value=datetime(2026, 4, 15, 12, 0, tzinfo=TZ),
        ),
        patch.object(
            ServiceRegistry,
            "async_call",
            new=async_call,
        ),
    ):
        await coordinator.async_refresh()

    await hass.async_block_till_done()

    stored = store.get_chore("roomba")
    assert stored is not None
    assert stored.terminal is True
    assert stored.compute_status(datetime(2026, 4, 15, 12, 0, tzinfo=TZ)) == ChoreStatus.COMPLETED
    assert stored.actions_running is False
    assert stored.actions_failed is False
    assert async_call.await_count == 2

    assert len(events) == 1
    assert events[0].data["uid"] == "roomba"
    assert events[0].data["from_status"] == str(ChoreStatus.PENDING)
    assert events[0].data["to_status"] == str(ChoreStatus.COMPLETED)
    assert events[0].data["source"] == str(ChoreEventSource.ACTION)


@pytest.mark.usefixtures("enable_custom_integrations")
async def test_oneshot_actions_failure_marks_chore_overdue(hass):
    """Failed automatic actions leave the one-shot overdue."""
    store = ChoreStore(hass, "test")
    await store.async_load()

    chore = OneshotChore(
        uid="roomba",
        chore_name="Pulire il pavimento",
        chore_type=ChoreType.ONESHOT,
        due_datetime=datetime(2026, 4, 15, 12, 0, tzinfo=TZ),
        actions=[
            {
                "action": "light.turn_on",
                "target": {"entity_id": "light.soggiorno"},
            },
            {
                "action": "vacuum.start",
                "target": {"entity_id": "vacuum.roomba"},
            },
            {
                "action": "notify.mobile_app_phone",
                "data": {"message": "Pulizia avviata"},
            },
        ],
    )
    await store.async_create_chore(chore)

    coordinator = ChoreCalendarCoordinator(hass, store)

    async_call = AsyncMock(
        side_effect=[
            None,
            RuntimeError("Roomba unavailable"),
            None,
        ]
    )

    with (
        patch("homeassistant.util.dt.now", return_value=datetime(2026, 4, 15, 12, 0, tzinfo=TZ)),
        patch.object(
            ServiceRegistry,
            "async_call",
            new=async_call,
        ),
    ):
        await coordinator.async_refresh()

    stored = store.get_chore("roomba")
    assert stored is not None
    assert stored.terminal is False
    assert stored.actions_running is False
    assert stored.actions_failed is True
    assert stored.compute_status(datetime(2026, 4, 15, 12, 0, tzinfo=TZ)) == ChoreStatus.OVERDUE
    assert async_call.await_count == 3

    # A subsequent coordinator refresh must not retry failed actions.
    with patch(
        "homeassistant.util.dt.now",
        return_value=datetime(2026, 4, 15, 12, 1, tzinfo=TZ),
    ):
        await coordinator.async_refresh()

    assert async_call.await_count == 3


@pytest.mark.usefixtures("enable_custom_integrations")
async def test_oneshot_without_actions_remains_due(hass):
    """A manual one-shot without actions remains due until manually completed."""
    store = ChoreStore(hass, "test")
    await store.async_load()

    chore = OneshotChore(
        uid="manual",
        chore_name="Pulire il filtro della lavatrice",
        chore_type=ChoreType.ONESHOT,
        due_datetime=datetime(2026, 4, 15, 12, 0, tzinfo=TZ),
    )
    await store.async_create_chore(chore)

    coordinator = ChoreCalendarCoordinator(hass, store)

    async_call = AsyncMock()

    with (
        patch("homeassistant.util.dt.now", return_value=datetime(2026, 4, 15, 12, 0, tzinfo=TZ)),
        patch.object(
            ServiceRegistry,
            "async_call",
            new=async_call,
        ),
    ):
        await coordinator.async_refresh()

    stored = store.get_chore("manual")
    assert stored is not None
    assert stored.terminal is False
    assert stored.actions_running is False
    assert stored.actions_failed is False
    assert stored.compute_status(datetime(2026, 4, 15, 12, 0, tzinfo=TZ)) == ChoreStatus.DUE
    async_call.assert_not_awaited()


@pytest.mark.usefixtures("enable_custom_integrations")
async def test_oneshot_actions_is_running_while_actions_execute(hass):
    """A one-shot is RUNNING while its automatic actions are executing."""
    store = ChoreStore(hass, "test")
    await store.async_load()

    chore = OneshotChore(
        uid="roomba",
        chore_name="Pulire il pavimento",
        chore_type=ChoreType.ONESHOT,
        due_datetime=datetime(2026, 4, 15, 12, 0, tzinfo=TZ),
        actions=[
            {
                "action": "vacuum.start",
                "target": {"entity_id": "vacuum.roomba"},
            }
        ],
    )
    await store.async_create_chore(chore)

    with patch(
        "homeassistant.util.dt.now",
        return_value=datetime(2026, 4, 15, 11, 59, tzinfo=TZ),
    ):
        coordinator = await _setup_coordinator(hass, store)

    started = asyncio.Event()
    release = asyncio.Event()

    async def blocking_call(*args, **kwargs):
        started.set()
        await release.wait()

    with (
        patch(
            "homeassistant.util.dt.now",
            return_value=datetime(2026, 4, 15, 12, 0, tzinfo=TZ),
        ),
        patch.object(
            ServiceRegistry,
            "async_call",
            side_effect=blocking_call,
        ),
    ):
        refresh_task = asyncio.create_task(coordinator.async_refresh())

        await started.wait()

        stored = store.get_chore("roomba")
        assert stored is not None
        assert stored.actions_running is True
        assert stored.compute_status(datetime(2026, 4, 15, 12, 0, tzinfo=TZ)) == ChoreStatus.RUNNING

        release.set()
        await refresh_task


@pytest.mark.usefixtures("enable_custom_integrations")
async def test_oneshot_running_chore_is_not_reexecuted(hass):
    """A one-shot already running is not executed again."""
    store = ChoreStore(hass, "test")
    await store.async_load()

    chore = OneshotChore(
        uid="roomba",
        chore_name="Pulire il pavimento",
        chore_type=ChoreType.ONESHOT,
        due_datetime=datetime(2026, 4, 15, 12, 0, tzinfo=TZ),
        actions=[{"action": "vacuum.start"}],
        actions_running=True,
    )
    await store.async_create_chore(chore)

    coordinator = ChoreCalendarCoordinator(hass, store)

    async_call = AsyncMock()

    with (
        patch(
            "homeassistant.util.dt.now",
            return_value=datetime(2026, 4, 15, 12, 1, tzinfo=TZ),
        ),
        patch.object(
            ServiceRegistry,
            "async_call",
            new=async_call,
        ),
    ):
        await coordinator.async_refresh()

    assert async_call.await_count == 0
