"""Electricity tariff currency conversion and charge-cost tests."""
import importlib
import math
import pathlib
import sys
import types

base = pathlib.Path(__file__).parent.parent
pkg_dir = base / "custom_components" / "drive_energy_doc"
pkg = types.ModuleType("drive_energy_doc")
pkg.__path__ = [str(pkg_dir)]
sys.modules["drive_energy_doc"] = pkg
tariff = importlib.import_module("drive_energy_doc.tariff")


class State:
    def __init__(self, value, unit=None):
        self.state = str(value)
        self.attributes = {}
        if unit is not None:
            self.attributes["unit_of_measurement"] = unit


class States:
    def __init__(self, items):
        self._items = items

    def get(self, entity_id):
        return self._items.get(entity_id)


class HomeAssistant:
    def __init__(self, currency="GBP", entities=None):
        self.config = types.SimpleNamespace(currency=currency)
        self.states = States(entities or {})


def test_literal_and_unitless_helper_are_home_currency_per_kwh():
    hass = HomeAssistant(entities={"sensor.price": State("0.247")})
    assert tariff.read_rate(hass, 0.25) == 0.25
    assert tariff.read_rate(hass, "0.25") == 0.25
    assert tariff.read_rate(hass, "sensor.price") == 0.247


def test_pound_per_kwh_units():
    for unit in ("GBP/kWh", "£/kWh"):
        hass = HomeAssistant(entities={"sensor.price": State("0.287", unit)})
        assert tariff.read_rate(hass, "sensor.price") == 0.287


def test_pence_per_kwh_units_convert_to_home_pounds():
    for unit in ("p/kWh", "GBp/kWh", "GBX/kWh"):
        hass = HomeAssistant(entities={"sensor.price": State("28.7", unit)})
        assert math.isclose(tariff.read_rate(hass, "sensor.price"), 0.287)


def test_euro_per_kwh_remains_euros_on_euro_installation():
    hass = HomeAssistant(currency="EUR", entities={"sensor.price": State("0.31", "EUR/kWh")})
    assert tariff.read_rate(hass, "sensor.price") == 0.31


def test_currency_mismatch_and_wrong_energy_denominator_are_rejected():
    units = ("EUR/kWh", "USD/kWh", "GBP/MWh", "p/MWh", "£/MWh", "kWh")
    for unit in units:
        hass = HomeAssistant(entities={"sensor.price": State("25", unit)})
        assert tariff.read_rate(hass, "sensor.price") is None, unit


def test_zero_and_negative_rates_are_preserved():
    hass = HomeAssistant(entities={
        "sensor.free": State("0", "GBP/kWh"),
        "sensor.credit": State("-0.04", "GBP/kWh"),
        "sensor.free_pence": State("0", "p/kWh"),
        "sensor.credit_pence": State("-4", "GBp/kWh"),
    })
    assert tariff.read_rate(hass, "sensor.free") == 0.0
    assert tariff.read_rate(hass, "sensor.credit") == -0.04
    assert tariff.read_rate(hass, "sensor.free_pence") == 0.0
    assert tariff.read_rate(hass, "sensor.credit_pence") == -0.04


def test_missing_unavailable_unknown_and_nonfinite_rates_are_rejected():
    hass = HomeAssistant(entities={
        "sensor.unknown": State("unknown", "GBP/kWh"),
        "sensor.unavailable": State("unavailable", "GBP/kWh"),
        "sensor.nan": State("nan", "GBP/kWh"),
        "sensor.positive_infinity": State("inf", "GBP/kWh"),
        "sensor.negative_infinity": State("-inf", "GBP/kWh"),
    })
    for source in (None, "", " ", "sensor.missing", "sensor.unknown", "sensor.unavailable",
                   "sensor.nan", "sensor.positive_infinity", "sensor.negative_infinity",
                   float("nan"), float("inf"), float("-inf")):
        assert tariff.read_rate(hass, source) is None, source


def test_signed_half_up_costs_round_to_pennies():
    assert tariff.cost(1, 1.005) == 1.01
    assert tariff.cost(1, -1.005) == -1.01
    assert tariff.cost(10, 0) == 0.0
    assert tariff.cost(0, 0.287) == 0.0


def test_missing_cost_inputs_remain_missing():
    assert tariff.cost(None, 0.287) is None
    assert tariff.cost(10, None) is None


for name, test in list(globals().items()):
    if name.startswith("test_"):
        test()
        print("ok", name)
