import json
import re
import time
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse


BASE_DIR = Path(__file__).resolve().parent
ORDERS_FILE = BASE_DIR / "orders.json"
COMPLAINTS_FILE = BASE_DIR / "complaints.jsonl"
REFUNDS_FILE = BASE_DIR / "refund_requests.jsonl"
PUBLIC_DIR = BASE_DIR / "public"
RESTAURANT_NAME = "Tasty Bites"
CITY_NAME = "Jaipur"
HOST = "127.0.0.1"
PORT = 8000


DEFAULT_ORDERS = [
    {
        "order_id": "ORD1001",
        "platform": "Swiggy",
        "customer_name": "Rahul",
        "phone": "9876543210",
        "items": ["Paneer Pizza", "Cold Coffee"],
        "status": "out_for_delivery",
        "eta_minutes": 5,
        "delivery_partner": "Amit",
        "payment_status": "paid",
        "refund_status": "not_requested",
        "refund_eligible": False,
        "last_updated": "2026-05-05 12:05:00",
    },
    {
        "order_id": "ORD1002",
        "platform": "Zomato",
        "customer_name": "Priya",
        "phone": "9876500001",
        "items": ["Veg Burger", "French Fries"],
        "status": "preparing",
        "eta_minutes": 20,
        "delivery_partner": "",
        "payment_status": "paid",
        "refund_status": "not_requested",
        "refund_eligible": True,
        "last_updated": "2026-05-05 12:08:00",
    },
    {
        "order_id": "ORD1003",
        "platform": "Direct",
        "customer_name": "Arjun",
        "phone": "9876500002",
        "items": ["Masala Dosa", "Filter Coffee"],
        "status": "delivered",
        "eta_minutes": 0,
        "delivery_partner": "Suresh",
        "payment_status": "paid",
        "refund_status": "not_requested",
        "refund_eligible": True,
        "last_updated": "2026-05-05 11:40:00",
    },
    {
        "order_id": "ORD1004",
        "platform": "Zomato",
        "customer_name": "Neha",
        "phone": "9876500003",
        "items": ["Chicken Biryani", "Raita"],
        "status": "delayed",
        "eta_minutes": 18,
        "delivery_partner": "Imran",
        "payment_status": "paid",
        "refund_status": "not_requested",
        "refund_eligible": True,
        "last_updated": "2026-05-05 12:12:00",
    },
]


STATUS_MESSAGES = {
    "received": "Your order has been received by the restaurant.",
    "confirmed": "Your order has been confirmed by the restaurant.",
    "preparing": "Your food is being prepared right now.",
    "ready": "Your order is packed and ready for pickup.",
    "out_for_delivery": "Your order is on the way.",
    "delayed": "Sorry, your order is taking longer than expected.",
    "delivered": "Your order has already been delivered.",
    "cancelled": "Your order has been cancelled.",
}

RESTAURANT_WORDS = {
    "assist",
    "bill",
    "cancel",
    "cash",
    "complaint",
    "contact",
    "delivery",
    "dish",
    "driver",
    "eta",
    "food",
    "help",
    "late",
    "menu",
    "missing",
    "order",
    "partner",
    "payment",
    "refund",
    "restaurant",
    "rider",
    "spillage",
    "support",
    "taste",
    "status",
    "track",
    "wrong",
}

GREETING_WORDS = {"hello", "hi", "hey", "hii", "namaste", "yo"}
THANKS_WORDS = {"thanks", "thank", "thankyou", "appreciate"}

ISSUE_OPTIONS = [
    {
        "label": "Packaging or spillage issue",
        "message": "I have packaging or spillage issue with my order",
    },
    {
        "label": "Missing or incorrect items",
        "message": "Items are missing or incorrect in my order",
    },
    {
        "label": "Taste, quality, or quantity issue",
        "message": "I have food taste, quality, or quantity issue with my order",
    },
    {
        "label": "Order not received",
        "message": "I have not received my order",
    },
]

GENERAL_OPTIONS = [
    {"label": "Track my order", "message": "Where is my order?"},
    {"label": "Order issues", "message": "I need help with my order"},
    {"label": "Refund support", "message": "I want refund"},
    {"label": "Delivery partner", "message": "Who is the delivery partner?"},
]


@dataclass
class RestaurantOrderAgent:
    orders: list[dict]
    current_order_id: str | None = None

    def reply(self, message):
        message = message.strip()
        if not message:
            return {"text": "Please type your question.", "order": None, "intent": "empty"}

        normalized = normalize(message)

        if self.is_greeting(normalized):
            return self.response(
                f"Hello! Welcome to {RESTAURANT_NAME} in {CITY_NAME}. I can help you track your food, check ETA, delivery partner, payment, refund, or food issues. Share your order ID whenever you are ready.",
                None,
                "greeting",
                GENERAL_OPTIONS,
            )

        if self.is_thanks(normalized):
            return self.response("You're welcome. I am here if you need anything about your order.", None, "thanks")

        order = self.find_order(message)
        unknown_order_id = extract_order_id(message)
        short_order_number = extract_short_order_number(message)

        if unknown_order_id and not order:
            return self.response(
                f"I could not find order {unknown_order_id}. Please check the order ID or try one of the demo orders: ORD1001, ORD1002, or ORD1004.",
                None,
                "order_not_found",
            )

        if short_order_number and not order:
            return self.response(
                "That looks like an order number, but I need the full order ID format. Try ORD1001, ORD1002, or enter your 10-digit phone number.",
                None,
                "incomplete_order_id",
            )

        if order:
            self.current_order_id = order["order_id"]

        order = order or self.get_active_order()

        if self.is_packaging_or_spillage_issue(normalized):
            if not order:
                return self.response("I can help with packaging or spillage. Please share your order ID first.", None, "packaging_issue")
            return self.response(self.format_packaging_reply(order), order, "packaging_issue")

        if self.is_missing_or_incorrect_issue(normalized):
            if not order:
                return self.response("I can help with missing or incorrect items. Please share your order ID first.", None, "missing_items")
            return self.response(self.format_missing_items_reply(order), order, "missing_items")

        if self.is_quality_or_quantity_issue(normalized):
            if not order:
                return self.response("I can help with taste, quality, or quantity issues. Please share your order ID first.", None, "quality_issue")
            return self.response(self.format_quality_reply(order), order, "quality_issue")

        if self.is_not_received_issue(normalized):
            if not order:
                return self.response("I can check that. Please share your order ID or registered phone number.", None, "not_received")
            return self.response(self.format_not_received_reply(order), order, "not_received")

        if self.is_help_request(normalized):
            return self.response(
                "Sure. What kind of issue are you facing with your order?",
                order,
                "issue_menu",
                ISSUE_OPTIONS,
            )

        if self.is_food_problem(normalized):
            if not order:
                return self.response("Please share your order ID so I can report the food issue correctly.", None, "food_issue")
            return self.response(self.format_food_problem_reply(order), order, "food_issue")

        if self.is_partner_question(normalized):
            if not order:
                return self.response("Please share your order ID so I can check the delivery partner details.", None, "partner")
            return self.response(self.format_partner_reply(order), order, "partner")

        if self.is_late_complaint(normalized):
            if not order:
                return self.response("I understand the delay is frustrating. Please share your order ID so I can check the ETA.", None, "late")
            return self.response(self.format_late_reply(order), order, "late")

        if self.is_order_tracking_question(normalized):
            if not order:
                return self.response("Sure, I can track that. Please share your order ID or registered phone number.", None, "tracking")
            return self.response(self.format_tracking_reply(order), order, "tracking")

        if self.is_cancel_question(normalized):
            if not order:
                return self.response("Please share your order ID so I can check if cancellation is possible.", None, "cancel")
            return self.response(self.format_cancel_reply(order), order, "cancel")

        if self.is_items_question(normalized):
            if not order:
                return self.response("Please share your order ID so I can check the items in your order.", None, "items")
            return self.response(self.format_items_reply(order), order, "items")

        if self.is_refund_question(normalized):
            if not order:
                return self.response(
                    "I can help with refund support. Please share your order ID first, then choose the issue reason below.",
                    None,
                    "refund",
                    ISSUE_OPTIONS,
                )
            return self.response(self.format_refund_reply(order), order, "refund", ISSUE_OPTIONS)

        if self.is_refund_or_payment_question(normalized):
            if not order:
                return self.response("Please share your order ID so I can check payment or refund status.", None, "payment")
            return self.response(self.format_payment_reply(order), order, "payment")

        if not self.is_restaurant_related(normalized):
            return self.response(
                "I am your food-order assistant, so I can help best with tracking, delivery, refunds, payment, or order issues. Choose one of these and I will guide you.",
                order,
                "guided_fallback",
                GENERAL_OPTIONS,
            )

        if order:
            return self.response(self.format_tracking_reply(order), order, "order_found")

        return self.response(
            "I can help with tracking, ETA, cancellation, refund, payment, missing items, and delivery partner details.",
            None,
            "fallback",
        )

    def response(self, text, order, intent, options=None):
        return {"text": text, "order": order, "intent": intent, "options": options or []}

    def find_order(self, message):
        order_id = extract_order_id(message)
        if order_id:
            return self.get_order_by_id(order_id)

        phone = extract_phone(message)
        if phone:
            matches = [order for order in self.orders if order["phone"] == phone]
            if matches:
                return matches[-1]

        return None

    def get_order_by_id(self, order_id):
        for order in self.orders:
            if order["order_id"].lower() == order_id.lower():
                return order
        return None

    def get_active_order(self):
        if self.current_order_id:
            return self.get_order_by_id(self.current_order_id)
        return None

    def is_order_tracking_question(self, text):
        tracking_words = ["where", "track", "status", "arrive", "delivery", "time", "eta", "coming", "reach"]
        return any(word in text for word in tracking_words)

    def is_cancel_question(self, text):
        return any(word in text for word in ["cancel", "stop order", "do not want"])

    def is_items_question(self, text):
        return any(word in text for word in ["item", "items", "food", "ordered", "dish", "dishes"])

    def is_late_complaint(self, text):
        return any(word in text for word in ["late", "delay", "delayed", "taking long", "not arrived"])

    def is_refund_or_payment_question(self, text):
        return any(word in text for word in ["refund", "payment", "paid", "money", "cash", "upi", "card"])

    def is_refund_question(self, text):
        refund_phrases = ["refund", "money back", "return money", "amount back"]
        return any(phrase in text for phrase in refund_phrases)

    def is_partner_question(self, text):
        return any(word in text for word in ["partner", "driver", "rider", "delivery boy", "delivery person", "call"])

    def is_food_problem(self, text):
        return any(word in text for word in ["missing", "wrong", "cold", "bad", "spill", "spilled", "damaged"])

    def is_help_request(self, text):
        help_words = ["help", "support", "issue", "problem", "complaint", "raise complaint", "order issue"]
        return any(phrase in text for phrase in help_words)

    def is_packaging_or_spillage_issue(self, text):
        return any(word in text for word in ["packaging", "package", "packing", "spillage", "spill", "spilled", "leak", "leaked"])

    def is_missing_or_incorrect_issue(self, text):
        return any(phrase in text for phrase in ["missing", "incorrect", "wrong item", "wrong food", "not in order"])

    def is_quality_or_quantity_issue(self, text):
        return any(word in text for word in ["taste", "quality", "quantity", "stale", "less", "bad", "cold", "burnt"])

    def is_not_received_issue(self, text):
        return any(
            phrase in text
            for phrase in [
                "not received",
                "not recived",
                "not recieved",
                "did not receive",
                "haven t received",
                "have not received",
                "never arrived",
            ]
        )

    def is_greeting(self, text):
        return bool(set(text.split()).intersection(GREETING_WORDS))

    def is_thanks(self, text):
        return bool(set(text.split()).intersection(THANKS_WORDS))

    def is_restaurant_related(self, text):
        words = set(text.split())
        return bool(
            words.intersection(RESTAURANT_WORDS)
            or extract_order_id(text)
            or extract_phone(text)
            or extract_short_order_number(text)
        )

    def format_tracking_reply(self, order):
        status = order["status"]
        base_message = STATUS_MESSAGES.get(status, "Your order status is being updated.")

        if status == "out_for_delivery":
            partner = order.get("delivery_partner") or "the delivery partner"
            return f"{base_message} {partner} is bringing it to you. It should reach you in about {order['eta_minutes']} minutes."

        if status in {"received", "confirmed", "preparing", "ready", "delayed"}:
            return f"{base_message} Estimated time remaining: {order['eta_minutes']} minutes."

        if status == "delivered":
            return f"{base_message} I hope everything was perfect."

        if status == "cancelled":
            return f"{base_message} Please contact support if you need help with payment or refund."

        return base_message

    def format_cancel_reply(self, order):
        status = order["status"]
        if status in {"received", "confirmed", "preparing"}:
            return "Cancellation may still be possible. A restaurant team member should confirm before payment is affected."
        if status == "out_for_delivery":
            return "Your order is already out for delivery, so cancellation may not be possible now."
        if status == "delivered":
            return "This order has already been delivered, so it cannot be cancelled."
        return "This order cannot be cancelled from the current status."

    def format_items_reply(self, order):
        return f"Your order {order['order_id']} contains: {', '.join(order['items'])}."

    def format_late_reply(self, order):
        if order["status"] == "out_for_delivery":
            return f"Sorry for the delay. Your order is already out for delivery and should reach you in about {order['eta_minutes']} minutes."
        if order["status"] == "delayed":
            return f"Sorry, the order is delayed. Current ETA is about {order['eta_minutes']} minutes. We are watching it closely."
        if order["status"] == "delivered":
            return "This order is marked as delivered. If you have not received it, I can raise a support complaint."
        return f"Sorry for the wait. Current ETA is {order['eta_minutes']} minutes."

    def format_payment_reply(self, order):
        if order["status"] == "cancelled":
            return "If payment was deducted, the refund should be processed according to the restaurant payment policy."
        return f"Payment status for {order['order_id']} is {order.get('payment_status', 'being checked')}."

    def format_refund_reply(self, order):
        status = order["status"]
        refund_status = order.get("refund_status", "not_requested")

        if refund_status != "not_requested":
            return f"Refund status for {order['order_id']} is {refund_status.replace('_', ' ')}."

        if status in {"received", "confirmed", "preparing"}:
            save_refund_request(order["order_id"], "customer_requested_before_delivery")
            return (
                f"I have noted your refund request for {order['order_id']}. Since the order is still "
                "active, the restaurant should first confirm whether it can be cancelled. If approved, "
                "the refund is usually processed within 5 to 7 business days."
            )

        if status in {"out_for_delivery", "ready"}:
            save_refund_request(order["order_id"], "customer_requested_after_dispatch")
            return (
                f"Your order {order['order_id']} is already in progress/out for delivery, so an instant "
                "refund may not be possible. I have logged a refund review request for support."
            )

        if status == "delivered":
            save_refund_request(order["order_id"], "customer_requested_after_delivery")
            return (
                f"I can help with a refund review for {order['order_id']}. Please describe the issue "
                "such as wrong item, missing item, bad quality, or late delivery. Support may ask for photos."
            )

        if status == "cancelled":
            return "This order is cancelled. If payment was deducted, refund normally takes 5 to 7 business days after approval."

        return "I can help with refund support. Please share the issue so I can log the request correctly."

    def format_partner_reply(self, order):
        partner = order.get("delivery_partner")
        if order["status"] != "out_for_delivery" and order["status"] != "delayed":
            return "A delivery partner has not been assigned yet. I will show it once the order is out for delivery."
        if not partner:
            return "The partner name is still being updated."
        return f"Your delivery partner is {partner}. They are handling your order now."

    def format_food_problem_reply(self, order):
        save_complaint(order["order_id"], "food_issue")
        return f"I am sorry about the issue with order {order['order_id']}. I have logged this for support review."

    def format_packaging_reply(self, order):
        save_complaint(order["order_id"], "packaging_or_spillage")
        return (
            f"I am sorry about the packaging or spillage issue with {order['order_id']}. "
            "Please keep photos of the package and spilled item ready. I have logged this for support review."
        )

    def format_missing_items_reply(self, order):
        save_complaint(order["order_id"], "missing_or_incorrect_items")
        return (
            f"I have logged a missing/incorrect item issue for {order['order_id']}. "
            f"Your recorded items are: {', '.join(order['items'])}. Please tell me which item is missing or incorrect."
        )

    def format_quality_reply(self, order):
        save_complaint(order["order_id"], "taste_quality_quantity")
        return (
            f"I am sorry the food was not right for {order['order_id']}. I have logged a taste, quality, "
            "or quantity complaint. Please share what went wrong so support can review it properly."
        )

    def format_not_received_reply(self, order):
        save_complaint(order["order_id"], "order_not_received")
        if order["status"] == "delivered":
            return (
                f"{order['order_id']} is marked as delivered, but I have logged that you did not receive it. "
                "Support should verify delivery proof and partner details."
            )
        if order["status"] in {"out_for_delivery", "delayed"}:
            return (
                f"Your order {order['order_id']} is still on the way. Current ETA is about "
                f"{order['eta_minutes']} minutes. I have also logged your not-received concern."
            )
        return (
            f"Your order {order['order_id']} is currently {order['status'].replace('_', ' ')}. "
            "It has not reached the delivery stage yet, but I have logged your concern for support."
        )


class AppHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/api/orders":
            self.send_json({"orders": load_orders()})
            return
        if parsed.path == "/api/integrations":
            self.send_json(integration_status())
            return
        if parsed.path.startswith("/api/order/"):
            order_id = parsed.path.split("/")[-1]
            order = RestaurantOrderAgent(load_orders()).get_order_by_id(order_id)
            self.send_json({"order": order}, status=200 if order else 404)
            return
        self.serve_static(parsed.path)

    def do_POST(self):
        parsed = urlparse(self.path)
        payload = self.read_json()

        if parsed.path == "/api/chat":
            agent = RestaurantOrderAgent(load_orders(), payload.get("current_order_id"))
            result = agent.reply(payload.get("message", ""))
            self.send_json(result)
            return

        if parsed.path == "/api/orders/update":
            result = update_order(payload)
            self.send_json(result, status=200 if result["ok"] else 404)
            return

        if parsed.path in {"/api/webhook/zomato", "/api/webhook/swiggy"}:
            result = ingest_platform_order(payload, parsed.path.rsplit("/", 1)[-1].title())
            self.send_json(result)
            return

        self.send_json({"error": "Not found"}, status=404)

    def read_json(self):
        length = int(self.headers.get("Content-Length", 0))
        if not length:
            return {}
        raw = self.rfile.read(length).decode("utf-8")
        return json.loads(raw)

    def serve_static(self, path):
        if path == "/":
            path = "/index.html"
        target = (PUBLIC_DIR / path.lstrip("/")).resolve()
        if not str(target).startswith(str(PUBLIC_DIR.resolve())) or not target.exists():
            self.send_response(404)
            self.end_headers()
            return

        content_types = {
            ".html": "text/html; charset=utf-8",
            ".css": "text/css; charset=utf-8",
            ".js": "application/javascript; charset=utf-8",
        }
        self.send_response(200)
        self.send_header("Content-Type", content_types.get(target.suffix, "text/plain; charset=utf-8"))
        self.end_headers()
        self.wfile.write(target.read_bytes())

    def send_json(self, data, status=200):
        body = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):
        return


def normalize(text):
    text = text.lower().strip()
    text = re.sub(r"[^a-z0-9\s]", " ", text)
    return re.sub(r"\s+", " ", text)


def extract_order_id(text):
    match = re.search(r"\bORD\d{4,}\b", text, re.IGNORECASE)
    return match.group(0).upper() if match else None


def extract_phone(text):
    match = re.search(r"\b\d{10}\b", text)
    return match.group(0) if match else None


def extract_short_order_number(text):
    if extract_phone(text):
        return None
    match = re.search(r"\b\d{4,8}\b", text)
    return match.group(0) if match else None


def load_orders():
    if not ORDERS_FILE.exists():
        save_orders(DEFAULT_ORDERS)
        return DEFAULT_ORDERS
    with ORDERS_FILE.open("r", encoding="utf-8") as file:
        return json.load(file)


def save_orders(orders):
    with ORDERS_FILE.open("w", encoding="utf-8") as file:
        json.dump(orders, file, indent=2)


def update_order(payload):
    orders = load_orders()
    for order in orders:
        if order["order_id"] == payload.get("order_id"):
            for key in ["status", "eta_minutes", "delivery_partner", "payment_status"]:
                if key in payload:
                    order[key] = payload[key]
            order["last_updated"] = time.strftime("%Y-%m-%d %H:%M:%S")
            save_orders(orders)
            return {"ok": True, "order": order}
    return {"ok": False, "error": "Order not found"}


def ingest_platform_order(payload, platform):
    orders = load_orders()
    order_id = payload.get("order_id") or f"ORD{int(time.time())}"
    order = {
        "order_id": order_id,
        "platform": platform,
        "customer_name": payload.get("customer_name", "Customer"),
        "phone": payload.get("phone", ""),
        "items": payload.get("items", []),
        "status": payload.get("status", "received"),
        "eta_minutes": int(payload.get("eta_minutes", 30)),
        "delivery_partner": payload.get("delivery_partner", ""),
        "payment_status": payload.get("payment_status", "paid"),
        "last_updated": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    existing = next((index for index, item in enumerate(orders) if item["order_id"] == order_id), None)
    if existing is None:
        orders.append(order)
    else:
        orders[existing] = order
    save_orders(orders)
    return {"ok": True, "order": order}


def save_complaint(order_id, reason):
    complaint = {
        "order_id": order_id,
        "reason": reason,
        "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "status": "open",
    }
    with COMPLAINTS_FILE.open("a", encoding="utf-8") as file:
        file.write(json.dumps(complaint) + "\n")


def save_refund_request(order_id, reason):
    refund_request = {
        "order_id": order_id,
        "reason": reason,
        "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "status": "review_requested",
    }
    with REFUNDS_FILE.open("a", encoding="utf-8") as file:
        file.write(json.dumps(refund_request) + "\n")


def integration_status():
    return {
        "zomato": {
            "mode": "ready_for_credentials",
            "note": "Zomato POS Integration supports order APIs and webhooks for authorized restaurant/POS partners.",
            "webhook": "/api/webhook/zomato",
        },
        "swiggy": {
            "mode": "mock_or_middleware",
            "note": "Swiggy order access generally needs partner credentials or middleware/POS integration.",
            "webhook": "/api/webhook/swiggy",
        },
    }


def run_server():
    ensure_public_files()
    load_orders()
    server = ThreadingHTTPServer((HOST, PORT), AppHandler)
    print(f"{RESTAURANT_NAME} AI Order Agent is running at http://{HOST}:{PORT}")
    print("Press Ctrl+C to stop.")
    server.serve_forever()


def ensure_public_files():
    PUBLIC_DIR.mkdir(exist_ok=True)


if __name__ == "__main__":
    run_server()
