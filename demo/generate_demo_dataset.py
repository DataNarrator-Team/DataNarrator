"""Generate the DataNarrator demo dataset: demo/najd_coffee_sales_2025.csv

The data is fictional ("Najd Coffee Co.", a coffee chain in Saudi Arabia).
A fixed random seed makes the file identical every time the script runs.

Planted data-quality issues (so every cleaning feature can be shown):
  - Missing values in branch, total_spend and customer_rating
  - total_spend written with a currency label ("SAR 125.50")
  - A few dates written as DD/MM/YYYY instead of YYYY-MM-DD
  - A few quantities written as words ("twelve")
  - A few exact duplicate rows

Planted stories (so every analysis type has a clear result):
  - Comparison: Riyadh customers spend the most, Makkah the least
  - Trend: sales rise in March (Ramadan) and December
  - Relationship: bigger discounts come with bigger quantities
  - Distribution: delivery days are mostly 1-3 days with a longer tail
  - Outliers: a few corporate bulk orders are much larger than usual
"""
import csv
import random
from datetime import date, timedelta
from pathlib import Path

random.seed(2025)

OUTPUT_FILE = Path(__file__).resolve().parent / "najd_coffee_sales_2025.csv"
ROW_COUNT = 600

BRANCHES = {"Riyadh": 1.25, "Jeddah": 1.10, "Dammam": 0.95, "Makkah": 0.80}
CATEGORIES = {"Coffee Beans": 48.0, "Brewing Equipment": 135.0, "Pastries": 14.0, "Cold Drinks": 19.0}
# Extra demand per month (Ramadan was in March 2025)
MONTH_DEMAND = {1: 0.9, 2: 0.95, 3: 1.5, 4: 1.0, 5: 0.95, 6: 0.9,
                7: 0.85, 8: 0.9, 9: 1.0, 10: 1.05, 11: 1.15, 12: 1.45}
NUMBER_WORDS = {2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 8: "eight", 12: "twelve"}


def random_order_date():
    """Pick a date in 2025, with more orders in busy months."""
    while True:
        day = date(2025, 1, 1) + timedelta(days=random.randint(0, 364))
        if random.random() < MONTH_DEMAND[day.month] / 1.5:
            return day


def build_order(number):
    """Build one clean order as a dictionary."""
    order_date = random_order_date()
    branch = random.choice(list(BRANCHES))
    category = random.choice(list(CATEGORIES))
    discount = random.choice([0, 0, 5, 10, 15, 20])
    # Bigger discounts lead to bigger quantities (the relationship story)
    quantity = max(1, round(1 + discount * 0.25 + random.gauss(1.5, 1.2)))
    unit_price = round(CATEGORIES[category] * random.uniform(0.9, 1.1), 2)
    spend = quantity * unit_price * (1 - discount / 100) * BRANCHES[branch] * MONTH_DEMAND[order_date.month]
    return {
        "order_id": f"ORD-{number:04d}",
        "order_date": order_date.isoformat(),
        "branch": branch,
        "product_category": category,
        "quantity": quantity,
        "unit_price": unit_price,
        "discount_pct": discount,
        "total_spend": round(spend, 2),
        "customer_rating": random.choice([3, 4, 4, 4, 5, 5]),
        "delivery_days": min(10, max(1, round(random.expovariate(0.6)) + 1)),
    }


def add_bulk_orders(orders):
    """Make a few corporate bulk orders (the outlier story)."""
    for position in (57, 211, 388, 512):
        order = orders[position]
        order["quantity"] = random.randint(40, 60)
        order["discount_pct"] = 20
        order["total_spend"] = round(order["quantity"] * order["unit_price"] * 0.8, 2)


def add_quality_issues(orders):
    """Plant the data-quality problems that the Cleaning Studio fixes."""
    for position, order in enumerate(orders):
        order["total_spend"] = f"SAR {order['total_spend']:.2f}"
        if position % 41 == 7:
            order["total_spend"] = ""
        if position % 53 == 11:
            order["branch"] = ""
        if position % 37 == 5:
            order["customer_rating"] = ""
        if position % 67 == 13:
            day = date.fromisoformat(order["order_date"])
            if day.day > 12:  # only unambiguous DD/MM/YYYY dates
                order["order_date"] = day.strftime("%d/%m/%Y")
        if position % 89 == 17 and order["quantity"] in NUMBER_WORDS:
            order["quantity"] = NUMBER_WORDS[order["quantity"]]


def main():
    orders = [build_order(number) for number in range(1, ROW_COUNT + 1)]
    add_bulk_orders(orders)
    add_quality_issues(orders)
    # Exact duplicate rows (copied orders)
    duplicates = [dict(orders[position]) for position in (24, 150, 333, 470)]
    orders.extend(duplicates)

    with OUTPUT_FILE.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=list(orders[0]))
        writer.writeheader()
        writer.writerows(orders)
    print(f"Wrote {len(orders)} rows to {OUTPUT_FILE}")


if __name__ == "__main__":
    main()
