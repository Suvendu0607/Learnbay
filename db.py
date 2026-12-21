import sqlite3
from datetime import datetime, timedelta
from typing import Optional, List, Dict, Any
from pydantic import BaseModel

DB_PATH = "refund_review.db"


class OrderRecord(BaseModel):
    order_id: str
    customer_name: str
    order_date: str
    delivery_date: Optional[str]
    product_name: str
    product_category: str
    purchase_channel: str
    region: str
    order_total: float
    order_status: str


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    conn = get_connection()
    cur = conn.cursor()

    cur.execute("""
        CREATE TABLE IF NOT EXISTS orders (
            order_id TEXT PRIMARY KEY,
            customer_name TEXT NOT NULL,
            order_date TEXT NOT NULL,
            delivery_date TEXT,
            product_name TEXT NOT NULL,
            product_category TEXT NOT NULL,
            purchase_channel TEXT NOT NULL,
            region TEXT NOT NULL,
            order_total REAL NOT NULL,
            order_status TEXT NOT NULL
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS review_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_id TEXT NOT NULL,
            customer_message TEXT NOT NULL,
            policy_version TEXT NOT NULL,
            system_decision TEXT NOT NULL,
            final_decision TEXT NOT NULL,
            is_override INTEGER NOT NULL,
            override_reason TEXT,
            final_reply TEXT NOT NULL,
            reviewed_at TEXT NOT NULL
        )
    """)

    # Seed realistic demo cases relative to today's date
    today = datetime.utcnow().date()
    seed_orders = [
        # 1. Eligible within 30-day Web window (v2.0)
        (
            "ORD-1001", "Aarav Sharma",
            (today - timedelta(days=12)).isoformat(),
            (today - timedelta(days=8)).isoformat(),
            "Wireless Noise-Canceling Headphones", "Electronics",
            "Web", "IN", 149.99, "DELIVERED"
        ),
        # 2. Outside 30-day Web window (v2.0) - same category, older delivery
        (
            "ORD-1002", "Priya Nair",
            (today - timedelta(days=45)).isoformat(),
            (today - timedelta(days=40)).isoformat(),
            "Wireless Noise-Canceling Headphones", "Electronics",
            "Web", "IN", 149.99, "DELIVERED"
        ),
        # 3. Exact boundary day (Day 30 of 30-day window -> Eligible)
        (
            "ORD-1003", "Rohan Verma",
            (today - timedelta(days=34)).isoformat(),
            (today - timedelta(days=30)).isoformat(),
            "Ergonomic Desk Lamp", "Home & Office",
            "Web", "IN", 59.50, "DELIVERED"
        ),
        # 4. Missing delivery date -> Must route to MANUAL_REVIEW (never use order_date)
        (
            "ORD-1004", "Meera Das",
            (today - timedelta(days=6)).isoformat(),
            None,
            "Mechanical Keyboard", "Electronics",
            "Mobile App", "IN", 89.00, "IN_TRANSIT"
        ),
        # 5. Non-returnable category (Perishables)
        (
            "ORD-1005", "Kabir Roy",
            (today - timedelta(days=4)).isoformat(),
            (today - timedelta(days=2)).isoformat(),
            "Artisanal Roasted Coffee Beans", "Perishables",
            "Web", "IN", 24.00, "DELIVERED"
        ),
        # 6. Legacy v1.0 policy order (placed in 2025 -> 14-day window)
        (
            "ORD-1006", "Ananya Sen",
            "2025-12-15",
            "2025-12-20",
            "Bluetooth Speaker", "Electronics",
            "Web", "IN", 79.00, "DELIVERED"
        ),
        # 7. Marketplace channel under v2.0 (15-day window, delivered 18 days ago -> Ineligible)
        (
            "ORD-1007", "Vikram Joshi",
            (today - timedelta(days=21)).isoformat(),
            (today - timedelta(days=18)).isoformat(),
            "Stainless Steel Water Bottle", "Home & Kitchen",
            "Marketplace", "IN", 29.99, "DELIVERED"
        )
    ]

    cur.executemany("""
        INSERT OR IGNORE INTO orders (
            order_id, customer_name, order_date, delivery_date,
            product_name, product_category, purchase_channel,
            region, order_total, order_status
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, seed_orders)

    conn.commit()
    conn.close()


def get_order(order_id: str) -> Optional[OrderRecord]:
    """Typed lookup tool for retrieving a single order safely."""
    clean_id = order_id.strip().upper()
    conn = get_connection()
    row = conn.execute("SELECT * FROM orders WHERE order_id = ?", (clean_id,)).fetchone()
    conn.close()
    if not row:
        return None
    return OrderRecord(**dict(row))


def list_orders() -> List[OrderRecord]:
    conn = get_connection()
    rows = conn.execute("SELECT * FROM orders ORDER BY order_id ASC").fetchall()
    conn.close()
    return [OrderRecord(**dict(r)) for r in rows]


def save_review(
    order_id: str,
    customer_message: str,
    policy_version: str,
    system_decision: str,
    final_decision: str,
    override_reason: str,
    final_reply: str
) -> None:
    conn = get_connection()
    is_override = 1 if system_decision != final_decision else 0
    conn.execute("""
        INSERT INTO review_logs (
            order_id, customer_message, policy_version,
            system_decision, final_decision, is_override,
            override_reason, final_reply, reviewed_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        order_id.strip().upper(),
        customer_message.strip(),
        policy_version,
        system_decision,
        final_decision,
        is_override,
        override_reason.strip() if is_override else "",
        final_reply.strip(),
        datetime.utcnow().isoformat() + "Z"
    ))
    conn.commit()
    conn.close()


def list_reviews() -> List[Dict[str, Any]]:
    conn = get_connection()
    rows = conn.execute("SELECT * FROM review_logs ORDER BY id DESC LIMIT 20").fetchall()
    conn.close()
    return [dict(r) for r in rows]