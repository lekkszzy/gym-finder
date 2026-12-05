"""
Typical monthly prices for the big gym chains in Dublin.

OpenStreetMap has no prices, so the OSM gyms arrive with monthly_price empty.
Chains publish one starting price for every branch, so a gym whose name matches
a chain gets that chain's "from" price. Independent gyms stay "Price not listed"
because we have no source for them.

Prices are starting monthly prices (no contract / cheapest standard plan),
checked in December 2026. They change over time, so each one keeps its source.
"""
import re
from decimal import Decimal

# (pattern matched against the gym name, price in euro, where the price came from)
CHAIN_PRICES = [
    (r"\bfly\s?e\s?fit\b", Decimal("35.00"), "flyefit.ie - membership from EUR 35/month"),
    (r"\b[eé]nergie\b", Decimal("35.99"), "energiefitness.com - Classic plan from EUR 35.99/month"),
    (r"\bsnap\s?fitness\b", Decimal("39.99"), "snapfitness.com/ie - month-to-month EUR 39.99"),
    (r"\bben\s+dunne\b", Decimal("29.95"), "Dublin Live gym price guide - EUR 29.95/month"),
    (r"\bymca\b", Decimal("30.00"), "Dublin Live gym price guide - EUR 30/month gym only"),
]

_COMPILED = [(re.compile(pattern, re.IGNORECASE), price, source) for pattern, price, source in CHAIN_PRICES]


def chain_price(name):
    """Return (price, source) for the chain this gym name belongs to, or None."""
    for pattern, price, source in _COMPILED:
        if pattern.search(name or ""):
            return price, source
    return None
