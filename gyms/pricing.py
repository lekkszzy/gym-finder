"""
Typical monthly prices and websites for the big gym chains in Dublin.

OpenStreetMap has no prices, and many OSM gyms have no website, so those fields
arrive empty. Chains publish one starting price for every branch, so a gym whose
name matches a chain gets that chain's "from" price and, if it has no website,
the chain's website. Independent gyms stay "Price not listed" because we have
no source for them.

Prices are starting monthly prices (no contract / cheapest standard plan),
checked in December 2026. They change over time, so each one keeps its source.
"""
import re
from decimal import Decimal

CHAINS = [
    {
        "pattern": r"\bfly\s?e\s?fit\b",
        "price": Decimal("35.00"),
        "source": "flyefit.ie - membership from EUR 35/month",
        "website": "https://www.flyefit.ie/",
    },
    {
        "pattern": r"\b[eé]nergie\b",
        "price": Decimal("35.99"),
        "source": "energiefitness.com - Classic plan from EUR 35.99/month",
        "website": "https://www.energiefitness.com/",
    },
    {
        "pattern": r"\bsnap\s?fitness\b",
        "price": Decimal("39.99"),
        "source": "snapfitness.com/ie - month-to-month EUR 39.99",
        "website": "https://www.snapfitness.com/ie/",
    },
    {
        "pattern": r"\bben\s+dunne\b",
        "price": Decimal("29.95"),
        "source": "Dublin Live gym price guide - EUR 29.95/month",
        "website": "https://www.bendunnegyms.com/",
    },
    {
        "pattern": r"\bymca\b",
        "price": Decimal("30.00"),
        "source": "Dublin Live gym price guide - EUR 30/month gym only",
        "website": "https://www.ymca.ie/",
    },
]

_COMPILED = [(re.compile(chain["pattern"], re.IGNORECASE), chain) for chain in CHAINS]


def find_chain(name):
    """Return the chain dict this gym name belongs to, or None."""
    for pattern, chain in _COMPILED:
        if pattern.search(name or ""):
            return chain
    return None


def chain_price(name):
    """Return (price, source) for the chain this gym name belongs to, or None."""
    chain = find_chain(name)
    return (chain["price"], chain["source"]) if chain else None
