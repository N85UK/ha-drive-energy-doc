"""Electricity prices in the Home Assistant currency per kWh."""

from __future__ import annotations

import math
import re
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from .receipt import currency_symbol, home_currency


def source_entity(source: str | float | None) -> str | None:
    """Return the tariff entity to watch, or None for a fixed price."""
    if isinstance(source, str):
        name = source.strip()
        if re.fullmatch(r"[a-z][a-z0-9_]*\.[a-z0-9_]+", name):
            return name
    return None


def read_rate(hass, source: str | float | None) -> float | None:
    """Read a fixed price or a tariff entity. Unitless prices use major currency units."""
    if source is None:
        return None
    raw = str(source).strip()
    unit = ""
    if entity_id := source_entity(source):
        state = hass.states.get(entity_id)
        if state is None:
            return None
        raw = str(state.state)
        unit = "".join(str(state.attributes.get("unit_of_measurement") or "").split())
    try:
        value = float(raw.replace(",", "."))
    except ValueError:
        return None
    if not math.isfinite(value):
        return None
    if not unit:
        return value

    denomination, slash, denominator = unit.partition("/")
    if slash and denominator.lower() != "kwh":
        return None
    currency = home_currency(hass)
    # GBp is pence, GBP is pounds. Preserve the case before comparing ISO codes.
    if denomination == "GBp" or denomination.lower() in {"p", "pence", "gbx"}:
        return value / 100 if currency == "GBP" else None
    if currency == "EUR" and denomination.lower() in {"ct", "c€", "€ct"}:
        return value / 100
    if denomination.upper() == currency or denomination == currency_symbol(currency):
        return value
    return None


def cost(quantity: float | None, unit_price: float | None) -> float | None:
    """Price a known quantity, rounding once to pennies, including credits."""
    if quantity is None or unit_price is None:
        return None
    try:
        amount = Decimal(str(quantity)) * Decimal(str(unit_price))
        if amount.is_finite():
            return float(amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
        return None
    except InvalidOperation:
        return None
