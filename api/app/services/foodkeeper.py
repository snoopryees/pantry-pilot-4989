"""Best-before estimates from USDA FoodKeeper shelf-life data.

Data: https://catalog.data.gov/dataset/fsis-foodkeeper-data
TODO: download the FoodKeeper JSON into api/data/, map Open Food Facts categories to FoodKeeper
products, and apply the household's learned adjustment from "tossed" logs.
"""

from datetime import date, timedelta

from app.models import Storage

# Placeholder shelf lives (days) until the FoodKeeper data is loaded.
DEFAULT_DAYS: dict[Storage, int] = {"fridge": 5, "freezer": 180, "pantry": 30}


def estimate_best_before(
    purchased: date,
    storage: Storage,
    opened: bool = False,
    package_date: date | None = None,
) -> date:
    """Package date wins when the user gives one; otherwise purchase date + shelf life."""
    if package_date is not None:
        return package_date
    days = DEFAULT_DAYS[storage]
    if opened:
        days = max(1, days // 2)
    return purchased + timedelta(days=days)
