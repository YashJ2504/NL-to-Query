"""$jsonSchema validators and indexes for the Mongo collections."""

INT = {"bsonType": ["int", "long"]}
NUM = {"bsonType": ["double", "int", "long", "decimal"]}
STR = {"bsonType": "string"}
DATE = {"bsonType": "date"}


def enum(*values):
    return {"enum": list(values)}


VALIDATORS = {
    "transactions": {
        "bsonType": "object",
        "required": ["_id", "order_id", "customer_id", "amount", "currency", "method",
                     "status", "attempt_no", "gateway_response", "risk", "created_at"],
        "properties": {
            "_id": STR,
            "order_id": INT,
            "customer_id": INT,
            "amount": NUM,
            "currency": enum("USD"),
            "method": enum("card", "upi", "wallet", "cod"),
            "status": enum("success", "failed", "refunded", "pending"),
            "attempt_no": INT,
            "gateway_response": {
                "bsonType": "object",
                "required": ["gateway", "code", "message", "latency_ms"],
                "properties": {"gateway": STR, "code": STR, "message": STR, "latency_ms": INT},
            },
            "risk": {
                "bsonType": "object",
                "required": ["score", "flags"],
                "properties": {"score": INT, "flags": {"bsonType": "array", "items": STR}},
            },
            "created_at": DATE,
            "refunded_at": DATE,
        },
    },
    "reviews": {
        "bsonType": "object",
        "required": ["_id", "product_id", "customer_id", "order_id", "rating", "title", "body",
                     "tags", "helpful_votes", "created_at"],
        "properties": {
            "_id": STR,
            "product_id": INT,
            "customer_id": INT,
            "order_id": INT,
            "rating": {"bsonType": ["int", "long"], "minimum": 1, "maximum": 5},
            "title": STR,
            "body": STR,
            "tags": {"bsonType": "array", "items": STR},
            "helpful_votes": INT,
            "verified_purchase": {"bsonType": "bool"},
            "created_at": DATE,
        },
    },
    "support_tickets": {
        "bsonType": "object",
        "required": ["_id", "customer_id", "category", "channel", "priority", "status",
                     "messages", "opened_at"],
        "properties": {
            "_id": STR,
            "customer_id": INT,
            "order_id": {"bsonType": ["int", "long", "null"]},
            "category": enum("delivery", "refund", "payment", "product", "account"),
            "channel": enum("email", "chat", "phone", "whatsapp"),
            "priority": enum("low", "medium", "high", "urgent"),
            "status": enum("open", "pending", "resolved", "closed"),
            "messages": {
                "bsonType": "array",
                "items": {
                    "bsonType": "object",
                    "required": ["from", "text", "ts"],
                    "properties": {"from": enum("customer", "agent"), "text": STR, "ts": DATE},
                },
            },
            "opened_at": DATE,
            "resolved_at": {"bsonType": ["date", "null"]},
            "csat": {"bsonType": ["int", "long", "null"], "minimum": 1, "maximum": 5},
        },
    },
}

INDEXES = {
    "transactions": [["order_id"], ["customer_id"], ["status"], ["created_at"]],
    "reviews": [["product_id"], ["customer_id"], ["order_id"], ["rating"], ["created_at"]],
    "support_tickets": [["customer_id"], ["order_id"], ["category"], ["status"], ["opened_at"]],
}
