"""Panel tariff updates on a real Home Assistant event bus."""

import asyncio
from contextlib import ExitStack
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

pytest.importorskip("homeassistant")
from homeassistant.const import EVENT_CORE_CONFIG_UPDATE
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect

from custom_components import drive_energy_doc as integration


def test_panel_tracks_changes_and_stops_on_unload(tmp_path):
    async def exercise():
        hass = HomeAssistant(str(tmp_path))
        hass.config.currency = "GBP"
        changes = []
        entity_id = "sensor.test_electricity_rate"

        @callback
        def panel_event(event):
            changes.append(event["event"])

        with ExitStack() as settings:
            settings.callback(async_dispatcher_connect(hass, integration.PANEL_SIGNAL, panel_event))
            entry = SimpleNamespace(data={"electric_price": "0.30"}, options={"electric_price": entity_id}, async_on_unload=settings.callback)
            integration._track_panel_tariff(hass, entry)
            root = hass.data[integration.DOMAIN]
            assert root["current_electric_price"] is None

            async def set_rate(value, unit, **attributes):
                hass.states.async_set(entity_id, value, {"unit_of_measurement": unit, **attributes})
                await hass.async_block_till_done()

            await set_rate("0.075", "GBP/kWh")
            assert root["current_electric_price"] == 0.075
            await set_rate("7.5", "GBp/kWh", friendly_name="New name")
            assert changes == ["changed", "changed"]
            await set_rate("0", "p/kWh")
            assert root["current_electric_price"] == 0
            await set_rate("-5", "p/kWh")
            assert root["current_electric_price"] == -0.05
            hass.config.currency = "EUR"
            hass.bus.async_fire(EVENT_CORE_CONFIG_UPDATE)
            await hass.async_block_till_done()
            assert root["current_electric_price"] is None
            await set_rate("unavailable", "p/kWh")
            assert changes.count("changed") == 5

        await set_rate("0.25", "EUR/kWh")
        assert "current_electric_price" not in root

    asyncio.run(exercise())


def test_fixed_free_tariff_and_empty_configuration(tmp_path):
    async def exercise():
        hass = HomeAssistant(str(tmp_path))
        with ExitStack() as settings:
            entry = SimpleNamespace(data={}, options={"electric_price": 0}, async_on_unload=settings.callback)
            integration._track_panel_tariff(hass, entry)
            assert hass.data[integration.DOMAIN]["current_electric_price"] == 0
        with ExitStack() as settings:
            entry = SimpleNamespace(data={}, options={}, async_on_unload=settings.callback)
            integration._track_panel_tariff(hass, entry)
            assert "current_electric_price" not in hass.data[integration.DOMAIN]

    asyncio.run(exercise())


def test_vehicle_list_keeps_current_and_recorded_prices_separate(tmp_path, monkeypatch):
    stored = {"quantity": 20, "unit_price": 0.075, "total": 1.50}

    def vehicle(energy, phev=False):
        return SimpleNamespace(
            name="Test", electric=energy == "electric", phev=phev, energy=energy,
            unit="kWh" if energy == "electric" else "l", units={}, plate="",
            image_file=None, image_entity=lambda: None, vehicle_type=lambda: "car",
            plate_country=lambda: "GB", summary=dict, entries_with_stats=lambda: [stored.copy()],
        )

    async def exercise():
        hass = HomeAssistant(str(tmp_path))
        root = hass.data[integration.DOMAIN] = {
            "vehicles": {"ev": vehicle("electric"), "phev": vehicle("e5", True), "fuel": vehicle("e5")},
            "current_electric_price": 0.3651,
        }
        monkeypatch.setattr(integration, "_signed", lambda hass, path, minutes: path)
        connection = Mock()
        integration.ws_list(hass, connection, {"id": 1})
        await hass.async_block_till_done()
        rows = {row["id"]: row for row in connection.send_result.call_args.args[1]}
        for name in ("ev", "phev"):
            assert rows[name]["current_electric_price"] == 0.3651
            assert rows[name]["entries"][0]["unit_price"] == 0.075
            assert rows[name]["entries"][0]["total"] == 1.50
        assert "current_electric_price" not in rows["fuel"]
        del root["current_electric_price"]
        integration.ws_list(hass, connection, {"id": 2})
        await hass.async_block_till_done()
        assert all("current_electric_price" not in row for row in connection.send_result.call_args.args[1])

    asyncio.run(exercise())
