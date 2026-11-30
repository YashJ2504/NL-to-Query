"""Deterministic fake-data generator for both databases.

Everything is derived from one seeded RNG, so every run produces byte-identical data.
IDs are shared across databases: Mongo documents carry Postgres customer/order/product ids.

Planted patterns (so the data has stories worth asking about):
  * Seasonal spike: November and December get ~2.2-2.6x the orders of other months.
  * Payment troublemakers: 25 customers whose payments fail ~70% of the time.
  * A weak category: "Home & Kitchen" reviews average far below every other category.
  * Churned VIPs: 30 VIP customers with real history but no orders in the last 6 months.
  * Big refunds: 15 high-value (>$1,500) electronics orders that were returned and refunded.
"""
from __future__ import annotations

import random
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone

from faker import Faker

SEED = 42
UTC = timezone.utc
ANCHOR = datetime(2026, 11, 30, 12, 0, tzinfo=UTC)  # "today" for the dataset
ORDERS_START = datetime(2024, 12, 1, tzinfo=UTC)
CHURN_CUTOFF = ANCHOR - timedelta(days=183)

N_CUSTOMERS = 2000
N_PRODUCTS = 2000
N_ORDERS = 4000
N_REVIEWS = 2500
N_TICKETS = 2000
N_TROUBLEMAKERS = 25
N_CHURNED_VIPS = 30
N_BIG_REFUNDS = 15
WEAK_CATEGORY = "Home & Kitchen"

GEO = {
    "India": ["Mumbai", "Bengaluru", "Delhi", "Pune", "Ahmedabad", "Hyderabad", "Chennai"],
    "United States": ["New York", "Austin", "Seattle", "Chicago", "San Diego", "Denver"],
    "United Kingdom": ["London", "Manchester", "Bristol", "Leeds", "Edinburgh"],
    "Australia": ["Sydney", "Melbourne", "Brisbane", "Adelaide", "Perth"],
    "Germany": ["Berlin", "Munich", "Hamburg", "Cologne"],
    "Canada": ["Toronto", "Vancouver", "Montreal", "Calgary"],
}
COUNTRY_WEIGHTS = {"India": 30, "United States": 25, "United Kingdom": 15,
                   "Australia": 12, "Germany": 10, "Canada": 8}
GATEWAY_BY_COUNTRY = {"India": "razorpay", "Germany": "adyen"}

CATALOGUE = {
    "Electronics": {
        "price": (25, 2500),
        "brands": ["Voltix", "Nimbus", "Arclight", "Kestrel", "Quanta", "Orbis"],
        "nouns": ["Wireless Earbuds", "Bluetooth Speaker", "Smartwatch", "27in 4K Monitor",
                  "Mechanical Keyboard", "Gaming Mouse", "Power Bank", "USB-C Hub",
                  "Noise-Cancelling Headphones", "Action Camera", "Tablet", "E-Reader",
                  "Smart Plug", "Webcam", "Portable SSD", "Ultrabook Laptop", "Drone"],
    },
    "Home & Kitchen": {
        "price": (10, 600),
        "brands": ["Hearthly", "CopperLeaf", "Kitchique", "NestNova", "Brewford"],
        "nouns": ["Air Fryer", "Chef's Knife", "Cast Iron Skillet", "Espresso Machine",
                  "Blender", "Rice Cooker", "Stand Mixer", "Kettle", "Cookware Set",
                  "Food Processor", "Toaster", "Vacuum Flask", "Cutting Board"],
    },
    "Books": {
        "price": (5, 60),
        "brands": ["Harbor Press", "Lantern Books", "Inkwell", "Northgate"],
        "nouns": ["Field Guide", "Cookbook", "Thriller", "Biography", "Poetry Collection",
                  "Sci-Fi Novel", "History of Trade", "Design Handbook", "Travel Atlas"],
    },
    "Clothing": {
        "price": (10, 250),
        "brands": ["Threadline", "Urbanloom", "Fernwear", "Coastal Co"],
        "nouns": ["Denim Jacket", "Linen Shirt", "Running Tee", "Wool Sweater", "Chinos",
                  "Rain Shell", "Hoodie", "Sneakers", "Leather Belt", "Summer Dress"],
    },
    "Sports & Outdoors": {
        "price": (15, 800),
        "brands": ["Summitry", "Trailborn", "Peakform", "Riverstone"],
        "nouns": ["Yoga Mat", "Trekking Poles", "2-Person Tent", "Road Bike Helmet",
                  "Dumbbell Set", "Hydration Pack", "Sleeping Bag", "Climbing Harness"],
    },
    "Beauty": {
        "price": (5, 120),
        "brands": ["Lumae", "Botanique", "Glowhaus", "Purevale"],
        "nouns": ["Face Serum", "Sunscreen SPF50", "Hair Oil", "Lip Balm", "Night Cream",
                  "Clay Mask", "Body Wash", "Perfume"],
    },
    "Toys": {
        "price": (8, 200),
        "brands": ["Wobblewood", "Brickly", "Puzzlenut", "Starling"],
        "nouns": ["Building Set", "Jigsaw Puzzle", "RC Car", "Plush Bear", "Board Game",
                  "Science Kit", "Wooden Train", "Kite"],
    },
    "Grocery": {
        "price": (2, 80),
        "brands": ["Farmstead", "Spicetrail", "Greenacre", "Roast & Co"],
        "nouns": ["Coffee Beans", "Green Tea", "Olive Oil", "Granola", "Dark Chocolate",
                  "Masala Blend", "Honey", "Pasta"],
    },
}
SERIES = ["Pro", "Max", "Lite", "Mini", "Air", "Plus", "Classic", "Edge", "One", "Neo"]

FAIL_CODES = [
    ("insufficient_funds", "Insufficient funds"),
    ("card_declined", "Card declined by issuer"),
    ("do_not_honor", "Issuer returned do-not-honor"),
    ("expired_card", "Card expired"),
    ("gateway_timeout", "Payment gateway timed out"),
]

POS_TAGS = ["great value", "fast delivery", "as described", "durable", "gift", "would buy again"]
NEG_TAGS = ["broke quickly", "poor quality", "not as described", "late delivery", "flimsy",
            "bad packaging"]
REVIEW_TEXT = {
    5: [("Love it", "Exceeded expectations. Solid build and arrived quickly."),
        ("Perfect", "Exactly what I wanted, would happily buy again.")],
    4: [("Very good", "Does the job well. Minor nitpicks but happy overall."),
        ("Solid buy", "Good quality for the price.")],
    3: [("It's okay", "Works, but nothing special. Expected a bit more."),
        ("Average", "Fine for now, not sure how long it will last.")],
    2: [("Disappointed", "Quality is worse than the photos suggest."),
        ("Not great", "Had issues within the first couple of weeks.")],
    1: [("Avoid", "Stopped working almost immediately. Returning it."),
        ("Terrible", "Poorly made and support was no help.")],
}
WEAK_CATEGORY_COMPLAINTS = [
    "Handle came loose after a week.", "Coating started peeling after a few uses.",
    "Motor overheats and smells burnt.", "Lid doesn't seal properly, leaks everywhere.",
]

TICKET_TEXT = {
    "delivery": ("Where is my order? Tracking hasn't updated in days.",
                 "Sorry for the delay - the courier has re-routed it, expect it in 2 days."),
    "refund": ("I returned the item but haven't seen my refund yet.",
               "Your refund has been processed; it can take 5-7 business days to show."),
    "payment": ("My payment keeps failing even though my card is fine.",
                "The issuer declined the charge. Please try another method or contact your bank."),
    "product": ("The product doesn't work as described.",
                "We're sorry! We can offer a replacement or a full refund."),
    "account": ("I can't log in to my account.",
                "We've sent a password reset link to your email."),
}


@dataclass
class Dataset:
    customers: list[dict] = field(default_factory=list)
    products: list[dict] = field(default_factory=list)
    orders: list[dict] = field(default_factory=list)
    order_items: list[dict] = field(default_factory=list)
    transactions: list[dict] = field(default_factory=list)
    reviews: list[dict] = field(default_factory=list)
    support_tickets: list[dict] = field(default_factory=list)
    # Ground truth for the planted patterns (used by tests and evals, never by the app).
    truth: dict = field(default_factory=dict)


def _rand_date(rng: random.Random, start: date, end: date) -> date:
    return start + timedelta(days=rng.randint(0, (end - start).days))


def _rand_dt(rng: random.Random, start: datetime, end: datetime) -> datetime:
    seconds = int((end - start).total_seconds())
    return start + timedelta(seconds=rng.randint(0, max(seconds, 0)))


def _season_weight(dt: datetime) -> float:
    return {11: 2.2, 12: 2.6}.get(dt.month, 1.0)


def _seasonal_dt(rng: random.Random, start: datetime, end: datetime) -> datetime:
    while True:
        dt = _rand_dt(rng, start, end)
        if rng.random() < _season_weight(dt) / 2.6:
            return dt


def _slug(s: str) -> str:
    return re.sub(r"[^a-z]", "", s.lower())


def generate() -> Dataset:
    rng = random.Random(SEED)
    fake = Faker("en_US")
    fake.seed_instance(SEED)
    ds = Dataset()

    # ---------------------------------------------------------------- customers
    countries = list(COUNTRY_WEIGHTS)
    for i in range(1, N_CUSTOMERS + 1):
        first, last = fake.first_name(), fake.last_name()
        country = rng.choices(countries, weights=list(COUNTRY_WEIGHTS.values()))[0]
        ds.customers.append({
            "id": i,
            "name": f"{first} {last}",
            "email": f"{_slug(first)}.{_slug(last)}{i}@example.com",
            "city": rng.choice(GEO[country]),
            "country": country,
            "signup_date": _rand_date(rng, date(2022, 1, 1), (ANCHOR - timedelta(days=30)).date()),
            "segment": rng.choices(["regular", "vip", "wholesale"], weights=[80, 12, 8])[0],
        })

    vips = [c for c in ds.customers if c["segment"] == "vip"]
    churned = rng.sample(vips, N_CHURNED_VIPS)
    for c in churned:  # churned VIPs joined early enough to have a real history
        c["signup_date"] = _rand_date(rng, date(2022, 1, 1), date(2024, 10, 1))
    churned_ids = {c["id"] for c in churned}
    regulars = [c for c in ds.customers if c["segment"] == "regular"]
    troublemaker_ids = {c["id"] for c in rng.sample(regulars, N_TROUBLEMAKERS)}

    # ---------------------------------------------------------------- products
    seen_names: set[str] = set()
    cats = list(CATALOGUE)
    for i in range(1, N_PRODUCTS + 1):
        cat = cats[(i - 1) % len(cats)]
        spec = CATALOGUE[cat]
        while True:
            name = (f"{rng.choice(spec['brands'])} {rng.choice(spec['nouns'])} "
                    f"{rng.choice(SERIES)} {rng.randint(1, 9)}")
            if name not in seen_names:
                seen_names.add(name)
                break
        lo, hi = spec["price"]
        price = round(lo * (hi / lo) ** rng.random(), 2)  # log-uniform: many cheap, few pricey
        ds.products.append({
            "id": i,
            "name": name,
            "category": cat,
            "price": price,
            "stock": rng.randint(0, 500),
            "launched_at": _rand_date(rng, date(2021, 1, 1), date(2026, 6, 1)),
        })
    popularity = [1 / (r ** 0.6) for r in range(1, N_PRODUCTS + 1)]
    rng.shuffle(popularity)

    # ---------------------------------------------------------------- orders
    cust_by_id = {c["id"]: c for c in ds.customers}
    seg_weight = {"regular": 1, "vip": 4, "wholesale": 3}
    cust_weights = [seg_weight[c["segment"]] for c in ds.customers]
    raw_orders: list[tuple[dict, datetime]] = []

    def window(c: dict) -> tuple[datetime, datetime]:
        start = max(datetime.combine(c["signup_date"], datetime.min.time(), UTC), ORDERS_START)
        end = CHURN_CUTOFF - timedelta(days=7) if c["id"] in churned_ids else ANCHOR
        return start, end

    # Guarantee a visible history for planted customers (churned VIPs before they went quiet,
    # troublemakers so their failed payments actually show up).
    for c in churned + [cust_by_id[i] for i in sorted(troublemaker_ids)]:
        start, end = window(c)
        for _ in range(rng.randint(4, 7)):
            raw_orders.append((c, _seasonal_dt(rng, start, end)))
    while len(raw_orders) < N_ORDERS:
        c = rng.choices(ds.customers, weights=cust_weights)[0]
        start, end = window(c)
        if start >= end:
            continue
        raw_orders.append((c, _seasonal_dt(rng, start, end)))
    # Active VIPs always have at least one recent order, so "churned" is a crisp signal.
    recent_vips = {c["id"] for c, dt in raw_orders if c["segment"] == "vip" and dt >= CHURN_CUTOFF}
    for c in vips:
        if c["id"] not in churned_ids and c["id"] not in recent_vips:
            start = max(window(c)[0], CHURN_CUTOFF)
            raw_orders.append((c, _rand_dt(rng, start, ANCHOR)))

    raw_orders.sort(key=lambda t: t[1])
    for oid, (c, dt) in enumerate(raw_orders, start=1):
        age = ANCHOR - dt
        if age <= timedelta(days=3):
            status = rng.choices(["pending", "shipped"], weights=[70, 30])[0]
        elif age <= timedelta(days=10):
            status = rng.choices(["shipped", "pending", "cancelled"], weights=[80, 10, 10])[0]
        else:
            status = rng.choices(["delivered", "cancelled", "returned"], weights=[86, 6, 8])[0]
        if c["id"] in troublemaker_ids and status in ("delivered", "shipped") and rng.random() < 0.35:
            status = "cancelled"  # payment never went through
        ds.orders.append({"id": oid, "customer_id": c["id"], "order_date": dt,
                          "status": status, "total_amount": 0.0})

    # ---------------------------------------------------------------- order items
    def pick_product(dt: datetime, pool: list[dict] | None = None) -> dict:
        candidates = pool or ds.products
        weights = None if pool else popularity
        for _ in range(20):
            p = rng.choices(candidates, weights=weights)[0]
            if p["launched_at"] <= dt.date():
                return p
        return min(candidates, key=lambda p: p["launched_at"])

    item_id = 0
    items_by_order: dict[int, list[dict]] = {}
    for o in ds.orders:
        wholesale = cust_by_id[o["customer_id"]]["segment"] == "wholesale"
        chosen: set[int] = set()
        for _ in range(rng.choices([1, 2, 3, 4], weights=[45, 30, 15, 10])[0]):
            p = pick_product(o["order_date"])
            if p["id"] in chosen:
                continue
            chosen.add(p["id"])
            discount = rng.uniform(0.05, 0.2) if rng.random() < 0.15 else 0.0
            item_id += 1
            items_by_order.setdefault(o["id"], []).append({
                "id": item_id, "order_id": o["id"], "product_id": p["id"],
                "quantity": rng.randint(2, 10) if wholesale else rng.choices([1, 2, 3], [75, 20, 5])[0],
                "unit_price": round(p["price"] * (1 - discount), 2),
            })

    # Big refunds: swap items of some older delivered orders for pricey electronics.
    pricey = [p for p in ds.products if p["category"] == "Electronics" and p["price"] >= 900]
    old_delivered = [o for o in ds.orders if o["status"] == "delivered"
                     and o["order_date"] < ANCHOR - timedelta(days=30)
                     and o["customer_id"] not in troublemaker_ids]
    big_refund_ids = []
    for o in rng.sample(old_delivered, len(old_delivered)):
        if len(big_refund_ids) == N_BIG_REFUNDS:
            break
        eligible = [p for p in pricey if p["launched_at"] <= o["order_date"].date()]
        if len(eligible) < 2:
            continue
        picks = rng.sample(eligible, 2)
        if sum(p["price"] for p in picks) <= 1500:
            continue
        old_items = items_by_order[o["id"]]
        items_by_order[o["id"]] = [
            {"id": old_items[k]["id"] if k < len(old_items) else None, "order_id": o["id"],
             "product_id": p["id"], "quantity": 1, "unit_price": p["price"]}
            for k, p in enumerate(picks)
        ]
        o["status"] = "returned"
        big_refund_ids.append(o["id"])

    # Renumber items sequentially (the swap above may have dropped or added rows).
    item_id = 0
    for o in ds.orders:
        total = 0.0
        for it in items_by_order.get(o["id"], []):
            item_id += 1
            it["id"] = item_id
            total += it["quantity"] * it["unit_price"]
            ds.order_items.append(it)
        o["total_amount"] = round(total, 2)

    # ---------------------------------------------------------------- transactions
    txn_no = 0

    def add_txn(o: dict, attempt: int, status: str, at: datetime, fail: tuple | None = None):
        nonlocal txn_no
        txn_no += 1
        c = cust_by_id[o["customer_id"]]
        trouble = c["id"] in troublemaker_ids
        code, message = fail if fail else ("approved", "Approved")
        doc = {
            "_id": f"TXN-{txn_no:06d}",
            "order_id": o["id"],
            "customer_id": c["id"],
            "amount": o["total_amount"],
            "currency": "USD",
            "method": method,
            "status": status,
            "attempt_no": attempt,
            "gateway_response": {
                "gateway": GATEWAY_BY_COUNTRY.get(c["country"], "stripe"),
                "code": code,
                "message": message,
                "latency_ms": rng.randint(120, 2500 if code == "gateway_timeout" else 900),
            },
            "risk": {
                "score": rng.randint(55, 95) if trouble else rng.randint(1, 40),
                "flags": (rng.sample(["velocity", "mismatched_billing", "new_device", "vpn"], 2)
                          if trouble else []),
            },
            "created_at": at,
        }
        if status == "refunded":
            doc["refunded_at"] = min(at + timedelta(days=rng.randint(8, 25)), ANCHOR)
        ds.transactions.append(doc)

    for o in ds.orders:
        trouble = o["customer_id"] in troublemaker_ids
        method = rng.choices(["card", "upi", "wallet", "cod"], weights=[55, 20, 15, 10])[0]
        if trouble:
            method = "card"
        at = o["order_date"] + timedelta(seconds=rng.randint(5, 90))
        fails = 0
        if trouble:
            while fails < 4 and rng.random() < 0.7:
                fails += 1
        elif method != "cod" and rng.random() < 0.04:
            fails = 1
        payment_failed = trouble and o["status"] == "cancelled"
        if payment_failed:
            fails = max(fails, 2)
        for a in range(1, fails + 1):
            add_txn(o, a, "failed", at, rng.choice(FAIL_CODES))
            at += timedelta(minutes=rng.randint(1, 30))
        if payment_failed:
            continue
        final = {"pending": "pending", "shipped": "success", "delivered": "success",
                 "returned": "refunded"}.get(o["status"])
        if o["status"] == "cancelled":
            if rng.random() < 0.5:
                add_txn(o, fails + 1, "failed", at, rng.choice(FAIL_CODES))
            else:
                add_txn(o, fails + 1, "refunded", at)
            continue
        add_txn(o, fails + 1, final, at)

    # ---------------------------------------------------------------- reviews
    order_by_id = {o["id"]: o for o in ds.orders}
    prod_by_id = {p["id"]: p for p in ds.products}
    reviewable = [it for it in ds.order_items
                  if order_by_id[it["order_id"]]["status"] in ("delivered", "returned")]
    good = [1, 2, 3, 4, 5], [3, 5, 12, 35, 45]
    weak = [1, 2, 3, 4, 5], [25, 25, 25, 15, 10]
    for n, it in enumerate(rng.sample(reviewable, N_REVIEWS), start=1):
        o = order_by_id[it["order_id"]]
        p = prod_by_id[it["product_id"]]
        values, weights = weak if p["category"] == WEAK_CATEGORY else good
        rating = rng.choices(values, weights=weights)[0]
        if o["status"] == "returned":
            rating = min(rating, rng.choice([1, 2, 3]))
        title, body = rng.choice(REVIEW_TEXT[rating])
        if p["category"] == WEAK_CATEGORY and rating <= 2:
            body = f"{body} {rng.choice(WEAK_CATEGORY_COMPLAINTS)}"
        tags = rng.sample(POS_TAGS if rating >= 4 else NEG_TAGS, rng.randint(0, 2))
        created = min(o["order_date"] + timedelta(days=rng.randint(5, 40), hours=rng.randint(0, 23)),
                      ANCHOR)
        if created <= o["order_date"]:
            created = o["order_date"] + timedelta(hours=1)
        ds.reviews.append({
            "_id": f"REV-{n:06d}",
            "product_id": p["id"],
            "customer_id": o["customer_id"],
            "order_id": o["id"],
            "rating": rating,
            "title": title,
            "body": body,
            "tags": tags,
            "helpful_votes": int(rng.paretovariate(1.5)) - 1,
            "verified_purchase": True,
            "created_at": created,
        })

    # ---------------------------------------------------------------- support tickets
    orders_by_cust: dict[int, list[dict]] = {}
    for o in ds.orders:
        orders_by_cust.setdefault(o["customer_id"], []).append(o)
    customers_with_orders = [c for c in ds.customers if c["id"] in orders_by_cust]
    trouble_list = [cust_by_id[i] for i in sorted(troublemaker_ids) if i in orders_by_cust]
    for n in range(1, N_TICKETS + 1):
        if rng.random() < 0.06:
            c, category = rng.choice(trouble_list), "payment"
        else:
            c = rng.choice(customers_with_orders)
            category = rng.choices(["delivery", "refund", "payment", "product", "account"],
                                   weights=[30, 15, 12, 28, 15])[0]
        order = None
        if category != "account":
            own = orders_by_cust[c["id"]]
            if category == "refund":
                own = [o for o in own if o["status"] in ("returned", "cancelled")] or own
            order = rng.choice(own)
            opened = order["order_date"] + timedelta(days=rng.randint(1, 20), hours=rng.randint(0, 23))
        else:
            opened = _rand_dt(rng, datetime.combine(c["signup_date"], datetime.min.time(), UTC), ANCHOR)
        opened = min(opened, ANCHOR - timedelta(hours=1))
        if order and opened < order["order_date"]:
            opened = order["order_date"] + timedelta(hours=1)
        priority = rng.choices(["low", "medium", "high", "urgent"],
                               weights=[10, 40, 35, 15] if category == "payment" else [30, 45, 20, 5])[0]
        if ANCHOR - opened < timedelta(days=3):
            status = rng.choice(["open", "pending"])
        else:
            status = rng.choices(["resolved", "closed", "pending", "open"], weights=[70, 15, 10, 5])[0]
        ask, reply = TICKET_TEXT[category]
        msgs, ts = [], opened
        for k in range(rng.randint(1, 5)):
            msgs.append({"from": "customer" if k % 2 == 0 else "agent",
                         "text": ask if k % 2 == 0 else reply, "ts": ts})
            ts = min(ts + timedelta(hours=rng.randint(1, 20)), ANCHOR)
        doc = {
            "_id": f"TKT-{n:06d}",
            "customer_id": c["id"],
            "order_id": order["id"] if order else None,
            "category": category,
            "channel": rng.choices(["email", "chat", "phone", "whatsapp"], weights=[35, 35, 15, 15])[0],
            "priority": priority,
            "status": status,
            "messages": msgs,
            "opened_at": opened,
            "resolved_at": None,
            "csat": None,
        }
        if status in ("resolved", "closed"):
            hours = {"urgent": (1, 12), "high": (4, 36), "medium": (12, 96), "low": (24, 240)}[priority]
            doc["resolved_at"] = min(opened + timedelta(hours=rng.randint(*hours)), ANCHOR)
            doc["csat"] = rng.choices([1, 2, 3, 4, 5], weights=[8, 10, 17, 35, 30])[0]
        ds.support_tickets.append(doc)

    ds.truth = {
        "troublemaker_ids": sorted(troublemaker_ids),
        "churned_vip_ids": sorted(churned_ids),
        "big_refund_order_ids": sorted(big_refund_ids),
        "weak_category": WEAK_CATEGORY,
        "anchor": ANCHOR.isoformat(),
    }
    return ds


if __name__ == "__main__":
    d = generate()
    for name in ("customers", "products", "orders", "order_items",
                 "transactions", "reviews", "support_tickets"):
        print(f"{name:16} {len(getattr(d, name)):>6}")
