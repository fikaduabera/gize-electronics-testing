"""Gize Electronics local public API. Run from project root: py backend\\server.py"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs
import json
import mimetypes
import os
import sqlite3
import secrets
import uuid
import re
from email.parser import BytesParser
from email.policy import default
from datetime import datetime
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
from backend.db import database_connection, database_transaction, check_database

HOST = os.environ.get("GIZE_API_HOST", "0.0.0.0")
PORT = int(os.environ.get("PORT", os.environ.get("GIZE_API_PORT", "8000")))
COOKIE_SECURE = os.environ.get("GIZE_COOKIE_SECURE", "false").strip().lower() in ("1", "true", "yes")

MAX_PAGE_SIZE = 48

# Product image upload restrictions.
PRODUCT_IMAGE_DIR = Path(os.environ.get("GIZE_MEDIA_DIR", str(PROJECT_ROOT / "media" / "products"))).expanduser().resolve()
MAX_PRODUCT_IMAGES = 5
MAX_PRODUCT_IMAGE_BYTES = 5 * 1024 * 1024
MAX_PRODUCT_UPLOAD_BYTES = 26 * 1024 * 1024
ALLOWED_PRODUCT_IMAGE_TYPES = {
    ".jpg": ("image/jpeg",),
    ".jpeg": ("image/jpeg",),
    ".png": ("image/png",),
    ".webp": ("image/webp",),
}

class APIError(Exception):
    def __init__(self, status, message):
        self.status, self.message = status, message

def as_int(value, name, minimum=None, maximum=None):
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise APIError(400, f"'{name}' must be a whole number.")
    if minimum is not None and number < minimum:
        raise APIError(400, f"'{name}' must be at least {minimum}.")
    if maximum is not None and number > maximum:
        raise APIError(400, f"'{name}' must be no more than {maximum}.")
    return number

def one(params, key, default=None):
    values = params.get(key)
    return values[0] if values else default

from pathlib import Path
from email.parser import BytesParser
from email.policy import default
import re
import uuid

def validate_product_image(data):
    """Identify supported image formats from their actual file signatures."""
    if not data:
        raise APIError(400, "An uploaded image is empty.")

    if len(data) > MAX_PRODUCT_IMAGE_BYTES:
        raise APIError(413, "Each product image must be no larger than 5 MB.")

    if data.startswith(b"\xff\xd8\xff"):
        return ".jpg"

    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"

    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"

    raise APIError(400, "Unsupported or invalid image. Use JPEG, PNG, or WebP.")

def parse_product_image_upload(content_type, body):
    """Parse and validate a bounded multipart upload containing image files."""
    if not content_type or not content_type.lower().startswith("multipart/form-data"):
        raise APIError(400, "Please upload images using multipart/form-data.")

    if len(body) > MAX_PRODUCT_UPLOAD_BYTES:
        raise APIError(413, "The total image upload is too large.")

    try:
        headers = (
            f"Content-Type: {content_type}\r\n"
            "MIME-Version: 1.0\r\n\r\n"
        ).encode("utf-8")
        message = BytesParser(policy=default).parsebytes(headers + body)

        if not message.is_multipart():
            raise ValueError("Not a multipart message.")

        images = []
        for part in message.iter_parts():
            if part.get_content_disposition() != "form-data":
                continue

            if part.get_param("name", header="content-disposition") != "images":
                continue

            if not part.get_filename():
                continue

            data = part.get_payload(decode=True)
            if data is None:
                raise APIError(400, "An uploaded image could not be read.")

            extension = validate_product_image(data)
            images.append((extension, data))

        if not images:
            raise APIError(400, "Select at least one valid image.")

        if len(images) > MAX_PRODUCT_IMAGES:
            raise APIError(400, "You can upload no more than five images at once.")

        return images

    except APIError:
        raise
    except Exception:
        raise APIError(400, "The image upload is malformed.")


def product_base_query():
    return """
        SELECT p.product_id, p.sku, p.category_id, p.brand_id,
               p.product_name_en, p.product_name_am, p.model_number,
               p.description_en, p.description_am, p.selling_price,
               p.warranty_months, p.is_featured, p.created_at, p.updated_at,
               c.name_en AS category_name_en, c.name_am AS category_name_am,
               b.brand_name, (i.quantity_on_hand-i.quantity_reserved) AS available_quantity,
               (SELECT pi.image_path FROM product_images pi
                WHERE pi.product_id=p.product_id
                ORDER BY pi.is_primary DESC, pi.display_order, pi.image_id LIMIT 1) AS primary_image
        FROM products p
        JOIN categories c ON c.category_id=p.category_id
        LEFT JOIN brands b ON b.brand_id=p.brand_id
        JOIN inventory i ON i.product_id=p.product_id
        WHERE p.is_active=1 AND c.is_active=1
          AND (i.quantity_on_hand-i.quantity_reserved)>0
    """

def public_product(row):
    item = dict(row)
    item["selling_price_minor_units"] = item.pop("selling_price")
    item["currency"] = "ETB"
    return item

def categories():
    with database_connection() as db:
        rows = db.execute("""
            SELECT c.category_id,c.parent_category_id,c.name_en,c.name_am,
                   c.description_en,c.description_am,c.image_path,c.display_order
            FROM categories c WHERE c.is_active=1 AND EXISTS (
              SELECT 1 FROM products p JOIN inventory i ON i.product_id=p.product_id
              WHERE p.category_id=c.category_id AND p.is_active=1
                AND i.quantity_on_hand>i.quantity_reserved)
            ORDER BY c.display_order,c.name_en
        """).fetchall()
    return [dict(r) for r in rows]

def brands():
    with database_connection() as db:
        rows = db.execute("""
            SELECT b.brand_id,b.brand_name,b.logo_path,b.description
            FROM brands b WHERE b.is_active=1 AND EXISTS (
              SELECT 1 FROM products p JOIN inventory i ON i.product_id=p.product_id
              WHERE p.brand_id=b.brand_id AND p.is_active=1
                AND i.quantity_on_hand>i.quantity_reserved)
            ORDER BY b.brand_name
        """).fetchall()
    return [dict(r) for r in rows]

def list_products(params):
    page = as_int(one(params,"page","1"),"page",1,1000000)
    size = as_int(one(params,"page_size","12"),"page_size",1,MAX_PAGE_SIZE)
    q = (one(params,"q","") or "").strip()
    if len(q)>100: raise APIError(400,"'q' must be 100 characters or fewer.")
    where, values = [], []
    if q:
        like=f"%{q}%"
        where.append("(p.product_name_en LIKE ? OR p.product_name_am LIKE ? OR p.model_number LIKE ? OR p.sku LIKE ? OR b.brand_name LIKE ?)")
        values.extend([like]*5)
    for key, col in (("category_id","p.category_id"),("brand_id","p.brand_id")):
        value=one(params,key)
        if value is not None:
            where.append(col+"=?"); values.append(as_int(value,key,1))
    for key, op in (("min_price",">="),("max_price","<=")):
        value=one(params,key)
        if value is not None:
            where.append("p.selling_price"+op+"?"); values.append(as_int(value,key,0))
    sort=one(params,"sort","newest")
    orders={"newest":"p.created_at DESC,p.product_id DESC","price_asc":"p.selling_price ASC,p.product_id DESC","price_desc":"p.selling_price DESC,p.product_id DESC","name_asc":"p.product_name_en COLLATE NOCASE ASC"}
    if sort not in orders: raise APIError(400,"'sort' must be newest, price_asc, price_desc, or name_asc.")
    base=product_base_query()
    if where: base += " AND "+" AND ".join(where)
    with database_connection() as db:
        total=db.execute("SELECT COUNT(*) FROM ("+base+")",values).fetchone()[0]
        rows=db.execute(base+" ORDER BY "+orders[sort]+" LIMIT ? OFFSET ?",values+[size,(page-1)*size]).fetchall()
    return {"items":[public_product(r) for r in rows],"pagination":{"page":page,"page_size":size,"total_items":total,"total_pages":(total+size-1)//size}}

def product_detail(pid):
    with database_connection() as db:
        row=db.execute(product_base_query()+" AND p.product_id=?",[pid]).fetchone()
        if row is None: raise APIError(404,"Product not found.")
        imgs=db.execute("SELECT image_path,is_primary,display_order FROM product_images WHERE product_id=? ORDER BY is_primary DESC,display_order,image_id LIMIT 5",[pid]).fetchall()
        specs=db.execute("""SELECT d.specification_name_en,d.specification_name_am,d.unit,s.specification_value
          FROM product_specifications s JOIN specification_definitions d ON d.specification_id=s.specification_id
          WHERE s.product_id=? ORDER BY d.display_order,d.specification_name_en""",[pid]).fetchall()
    result=public_product(row)
    result["images"]=[dict(x) for x in imgs]
    result["specifications"]=[dict(x) for x in specs]
    return result

from backend.auth import (
    SESSION_COOKIE, SESSION_HOURS, authenticate, get_current_staff,
    parse_session_cookie, revoke_session,
)

def admin_overview():
    with database_connection() as db:
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall()}
        def cols(t):
            return {r[1] for r in db.execute(f'PRAGMA table_info("{t}")').fetchall()} if t in tables else set()
        def count(t, condition=None):
            if t not in tables: return 0
            return int(db.execute(f'SELECT COUNT(*) FROM "{t}"' + (f" WHERE {condition}" if condition else "")).fetchone()[0])
        products=count("products","is_active=1" if "is_active" in cols("products") else None)
        categories=count("categories","is_active=1" if "is_active" in cols("categories") else None)
        customers=count("customers")
        orders=count("orders")
        low=0
        ic=cols("inventory")
        if {"quantity_on_hand","quantity_reserved","minimum_stock"}.issubset(ic):
            low=int(db.execute("SELECT COUNT(*) FROM inventory WHERE quantity_on_hand-quantity_reserved <= minimum_stock").fetchone()[0])
        oc=cols("orders"); statuses={}
        if "order_status" in oc:
            statuses={str(r[0]):int(r[1]) for r in db.execute("SELECT order_status,COUNT(*) FROM orders GROUP BY order_status").fetchall()}
        total=None
        if "grand_total" in oc:
            total=int(db.execute("SELECT COALESCE(SUM(grand_total),0) FROM orders").fetchone()[0])
    return {"products":products,"categories":categories,"customers":customers,"orders":orders,
            "low_stock_products":low,"order_status":statuses,"sales_total_minor_units":total,
            "currency":"ETB","sales_note":"Total of recorded order amounts; this is not verified payment revenue."}

class Handler(BaseHTTPRequestHandler):
    server_version = "GizeElectronicsAPI/0.2"

    def send_json(self, status, data, extra_headers=None):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'")
        if extra_headers:
            for name, value in extra_headers:
                self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def send_static(self, file_path, area="admin"):
        root = (PROJECT_ROOT / "frontend" / area).resolve()
        try:
            target = file_path.resolve(strict=True)
            target.relative_to(root)
            if not target.is_file():
                raise FileNotFoundError
            body = target.read_bytes()
        except (OSError, ValueError):
            raise APIError(404, "Page or asset not found.")
        kind, _ = mimetypes.guess_type(str(target))
        kind = kind or "application/octet-stream"
        if kind.startswith("text/") or kind in ("application/javascript", "application/json"):
            kind += "; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "same-origin")
        self.end_headers()
        self.wfile.write(body)

    def send_product_image(self, filename):
        if not re.fullmatch(r"[0-9a-f]{32}\.(jpg|png|webp)", filename):
            raise APIError(404, "Product image not found.")

        root = PRODUCT_IMAGE_DIR.resolve()
        target = (root / filename).resolve()

        try:
            target.relative_to(root)
            if not target.is_file():
                raise FileNotFoundError
            body = target.read_bytes()
        except (OSError, ValueError):
            raise APIError(404, "Product image not found.")

        extension = target.suffix.lower()
        content_types = {
            ".jpg": "image/jpeg",
            ".png": "image/png",
            ".webp": "image/webp",
        }

        self.send_response(200)
        self.send_header("Content-Type", content_types[extension])
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "public, max-age=86400")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        self.wfile.write(body)
    def require_admin(self):
        _, staff = self.current_staff()
        if not staff:
            raise APIError(401, "Authentication required.")
        roles = staff.get("roles", []) if isinstance(staff, dict) else []
        role_names = [str(x.get("role_name", "")) if isinstance(x, dict) else str(x) for x in roles]
        if "Super Administrator" not in role_names and "Administrator" not in role_names:
            raise APIError(403, "You do not have permission to manage the catalog.")
        return staff

    def read_json(self):
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            raise APIError(400, "Invalid request body.")
        if length <= 0 or length > 16_384:
            raise APIError(400, "Request body is empty or too large.")
        try:
            data = json.loads(self.rfile.read(length).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise APIError(400, "Request body must be valid JSON.")
        if not isinstance(data, dict):
            raise APIError(400, "Request body must be a JSON object.")
        return data

    def request_ip(self):
        return self.client_address[0] if self.client_address else ""

    def current_staff(self):
        token = parse_session_cookie(self.headers.get("Cookie", ""))
        return token, get_current_staff(token)

    def do_GET(self):
        path = urlparse(self.path).path.rstrip("/") or "/"
        params = parse_qs(urlparse(self.path).query, keep_blank_values=True)
        try:
            if path == "/":
                return self.send_static(PROJECT_ROOT / "frontend" / "store" / "index.html", "store")
            if path.startswith("/store/"):
                relative = path[len("/store/"):]
                if not relative or "\\" in relative or "\x00" in relative or any(x in (".", "..") for x in Path(relative).parts):
                    raise APIError(404, "Page or asset not found.")
                return self.send_static(PROJECT_ROOT / "frontend" / "store" / relative, "store")
            if path in ("/admin", "/admin/"):
                return self.send_static(PROJECT_ROOT / "frontend" / "admin" / "login.html")
            if path.startswith("/admin/"):
                relative = path[len("/admin/"):]
                if not relative or "\\\\" in relative or "\\x00" in relative or any(x in (".", "..") for x in Path(relative).parts):
                    raise APIError(404, "Page or asset not found.")
                return self.send_static(PROJECT_ROOT / "frontend" / "admin" / relative)
            if path.startswith("/media/products/"):
                filename = path[len("/media/products/"):]
                return self.send_product_image(filename)
            if path == "/api/admin/overview":
                self.require_admin()
                return self.send_json(200, admin_overview())

            if re.fullmatch(r"/api/admin/catalog/products/[0-9]+/images", path):
                self.require_admin()
                product_id = as_int(path.split("/")[-2], "product_id", 1)

                with database_connection() as db:
                    product = db.execute(
                        "SELECT product_id FROM products WHERE product_id=?",
                        (product_id,)
                    ).fetchone()

                    if not product:
                        raise APIError(404, "Product not found.")

                    rows = db.execute(
                        """SELECT image_id,image_path,is_primary,display_order
                           FROM product_images
                           WHERE product_id=?
                           ORDER BY is_primary DESC,display_order,image_id""",
                        (product_id,)
                    ).fetchall()

                return self.send_json(200, {
                    "product_id": product_id,
                    "items": [dict(row) for row in rows]
                })
            if path == "/api/admin/catalog/products":
                self.require_admin()
                with database_connection() as db:
                    rows=db.execute("""SELECT p.product_id,p.sku,p.category_id,p.brand_id,p.product_name_en,
                        p.product_name_am,p.model_number,p.description_en,p.description_am,p.selling_price,
                        p.purchase_cost,p.warranty_months,p.is_featured,p.is_active,c.name_en AS category_name,
                        b.brand_name,COALESCE(i.quantity_on_hand,0) AS quantity_on_hand,
                        COALESCE(i.quantity_reserved,0) AS quantity_reserved,COALESCE(i.minimum_stock,0) AS minimum_stock
                        FROM products p JOIN categories c ON c.category_id=p.category_id
                        LEFT JOIN brands b ON b.brand_id=p.brand_id LEFT JOIN inventory i ON i.product_id=p.product_id
                        ORDER BY p.created_at DESC,p.product_id DESC""").fetchall()
                return self.send_json(200,{"items":[dict(x) for x in rows]})
            if path == "/api/admin/catalog/categories":
                self.require_admin()
                with database_connection() as db:
                    rows = db.execute("""SELECT category_id,parent_category_id,name_en,name_am,
                        description_en,description_am,display_order,is_active
                        FROM categories ORDER BY display_order,name_en""").fetchall()
                return self.send_json(200, {"items":[dict(x) for x in rows]})
            if path == "/api/admin/catalog/products":
                self.require_admin()
                with database_connection() as db:
                    rows=db.execute("""SELECT p.product_id,p.sku,p.category_id,p.brand_id,p.product_name_en,
                        p.product_name_am,p.model_number,p.description_en,p.description_am,p.selling_price,
                        p.purchase_cost,p.warranty_months,p.is_featured,p.is_active,c.name_en AS category_name,
                        b.brand_name,COALESCE(i.quantity_on_hand,0) AS quantity_on_hand,
                        COALESCE(i.quantity_reserved,0) AS quantity_reserved,COALESCE(i.minimum_stock,0) AS minimum_stock
                        FROM products p JOIN categories c ON c.category_id=p.category_id
                        LEFT JOIN brands b ON b.brand_id=p.brand_id LEFT JOIN inventory i ON i.product_id=p.product_id
                        ORDER BY p.created_at DESC,p.product_id DESC""").fetchall()
                return self.send_json(200,{"items":[dict(x) for x in rows]})
            if path == "/api/admin/catalog/brands":
                self.require_admin()
                with database_connection() as db:
                    rows = db.execute("""SELECT brand_id,brand_name,description,is_active
                        FROM brands ORDER BY brand_name""").fetchall()
                return self.send_json(200, {"items":[dict(x) for x in rows]})
            if path == "/api/orders/track":
                reference = str(params.get("reference", [""])[0]).strip().upper()
                phone = str(params.get("phone", [""])[0]).strip()

                if not reference or len(reference) > 40:
                    raise APIError(400, "Enter a valid order reference.")
                if not phone or len(phone) < 7 or len(phone) > 30:
                    raise APIError(400, "Enter the phone number used for the order.")

                with database_connection() as db:
                    order = db.execute(
                        """SELECT order_id, order_reference, order_status,
                                  fulfilment_method, grand_total, created_at
                           FROM orders
                           WHERE order_reference=? AND customer_phone_snapshot=?""",
                        (reference, phone)
                    ).fetchone()

                    if not order:
                        raise APIError(404, "No matching order was found. Check your reference and phone number.")

                    items = db.execute(
                        """SELECT product_name_snapshot, model_snapshot,
                                  quantity, unit_price, line_total
                           FROM order_items
                           WHERE order_id=?
                           ORDER BY order_item_id""",
                        (order["order_id"],)
                    ).fetchall()

                return self.send_json(200, {
                    "order": dict(order),
                    "items": [dict(item) for item in items]
                })




            # Customers: read-only endpoints
            if path == "/api/admin/customers":
                _, staff = self.current_staff()
                if not staff:
                    raise APIError(401, "Authentication required.")
                if "customers.view" not in staff.get("permissions", []):
                    raise APIError(403, "You do not have permission to view customers.")

                search = str(params.get("q", [""])[0]).strip()
                if len(search) > 100:
                    raise APIError(400, "Search text is too long.")

                with database_connection() as db:
                    sql = """
                        SELECT c.customer_id, c.first_name, c.last_name,
                               c.phone, c.email, c.preferred_language,
                               c.customer_status, c.created_at, c.updated_at,
                               COUNT(o.order_id) AS order_count,
                               MAX(o.created_at) AS last_order_at
                        FROM customers c
                        LEFT JOIN orders o ON o.customer_id = c.customer_id
                    """
                    args = []
                    if search:
                        sql += """
                            WHERE c.first_name LIKE ?
                               OR c.last_name LIKE ?
                               OR c.phone LIKE ?
                               OR c.email LIKE ?
                        """
                        term = "%" + search + "%"
                        args.extend([term, term, term, term])

                    sql += """
                        GROUP BY c.customer_id
                        ORDER BY c.created_at DESC, c.customer_id DESC
                        LIMIT 500
                    """
                    rows = db.execute(sql, args).fetchall()

                    customer_financials = {}
                    if "payments.view" in staff.get("permissions", []):
                        financial_rows = db.execute("""
                            SELECT
                                c.customer_id,
                                COALESCE((
                                    SELECT SUM(o.grand_total)
                                    FROM orders o
                                    WHERE o.customer_id=c.customer_id
                                      AND o.order_status <> 'cancelled'
                                ), 0) AS order_total,
                                COALESCE((
                                    SELECT SUM(p.amount)
                                    FROM payments p
                                    JOIN orders o ON o.order_id=p.order_id
                                    WHERE o.customer_id=c.customer_id
                                      AND o.order_status <> 'cancelled'
                                      AND p.payment_status='verified'
                                ), 0) AS verified_total
                            FROM customers c
                            WHERE c.customer_id IN (
                                SELECT customer_id FROM customers
                            )
                        """).fetchall()

                        for financial_row in financial_rows:
                            financial = dict(financial_row)
                            financial["outstanding_minor_units"] = max(
                                0,
                                financial["order_total"] - financial["verified_total"]
                            )
                            if financial["verified_total"] <= 0:
                                financial["payment_status_label"] = "Unpaid"
                            elif financial["verified_total"] >= financial["order_total"]:
                                financial["payment_status_label"] = "Fully paid"
                            else:
                                financial["payment_status_label"] = "Partially paid"
                            customer_financials[financial["customer_id"]] = financial

                items = [dict(row) for row in rows]
                if customer_financials:
                    for item in items:
                        item.update(customer_financials.get(item["customer_id"], {
                            "order_total": 0,
                            "verified_total": 0,
                            "outstanding_minor_units": 0,
                            "payment_status_label": "Unpaid"
                        }))
                return self.send_json(200, {
                    "success": True,
                    "count": len(items),
                    "items": items
                })

            if path.startswith("/api/admin/customers/"):
                _, staff = self.current_staff()
                if not staff:
                    raise APIError(401, "Authentication required.")
                if "customers.view" not in staff.get("permissions", []):
                    raise APIError(403, "You do not have permission to view customers.")

                parts = path.strip("/").split("/")
                if len(parts) != 4 or parts[:3] != ["api", "admin", "customers"]:
                    raise APIError(404, "Customer endpoint not found.")

                customer_id = as_int(parts[3], "customer_id", 1)

                with database_connection() as db:
                    customer = db.execute("""
                        SELECT customer_id, first_name, last_name, phone,
                               email, preferred_language, customer_status,
                               created_at, updated_at
                        FROM customers
                        WHERE customer_id=?
                    """, (customer_id,)).fetchone()

                    if not customer:
                        raise APIError(404, "Customer not found.")

                    addresses = db.execute("""
                        SELECT address_id, region, zone, town_city, woreda,
                               kebele, detailed_location, address_label,
                               is_default, created_at
                        FROM customer_addresses
                        WHERE customer_id=?
                        ORDER BY is_default DESC, address_id DESC
                    """, (customer_id,)).fetchall()

                    notes = db.execute("""
                        SELECT note_id, staff_id, note_text, created_at, updated_at
                        FROM customer_notes
                        WHERE customer_id=?
                        ORDER BY created_at DESC, note_id DESC
                    """, (customer_id,)).fetchall()

                    orders = db.execute("""
                        SELECT order_id, order_reference, order_status,
                               fulfilment_method, subtotal, discount_total,
                               delivery_fee, grand_total, created_at, updated_at
                        FROM orders
                        WHERE customer_id=?
                        ORDER BY created_at DESC, order_id DESC
                        LIMIT 100
                    """, (customer_id,)).fetchall()

                    payment_history = []
                    if "payments.view" in staff.get("permissions", []):
                        payment_rows = db.execute("""
                            SELECT
                                p.payment_id,
                                p.order_id,
                                o.order_reference,
                                p.amount,
                                p.payment_method,
                                p.transaction_reference,
                                p.payment_status,
                                p.payment_date,
                                p.verified_at,
                                p.verification_notes,
                                p.created_at
                            FROM payments p
                            JOIN orders o ON o.order_id=p.order_id
                            WHERE o.customer_id=?
                            ORDER BY p.created_at DESC, p.payment_id DESC
                        """, (customer_id,)).fetchall()

                        payment_history = [
                            dict(row) for row in payment_rows
                        ]

                    payment_summary = None
                    if "payments.view" in staff.get("permissions", []):
                        summary = db.execute("""
                            SELECT
                                COALESCE(SUM(
                                    CASE WHEN o.order_status <> 'cancelled'
                                    THEN o.grand_total ELSE 0 END
                                ), 0) AS order_total,
                                COALESCE(SUM(
                                    CASE WHEN o.order_status <> 'cancelled'
                                    THEN (
                                        SELECT COALESCE(SUM(p.amount), 0)
                                        FROM payments p
                                        WHERE p.order_id=o.order_id
                                          AND p.payment_status='verified'
                                    ) ELSE 0 END
                                ), 0) AS verified_total,
                                COALESCE(SUM(
                                    CASE WHEN o.order_status <> 'cancelled'
                                    THEN (
                                        SELECT COALESCE(SUM(p.amount), 0)
                                        FROM payments p
                                        WHERE p.order_id=o.order_id
                                          AND p.payment_status='pending'
                                    ) ELSE 0 END
                                ), 0) AS pending_total
                            FROM orders o
                            WHERE o.customer_id=?
                        """, (customer_id,)).fetchone()

                        payment_summary = dict(summary)
                        payment_summary["outstanding_minor_units"] = max(
                            0,
                            payment_summary["order_total"]
                            - payment_summary["verified_total"]
                        )

                return self.send_json(200, {
                    "success": True,
                    "customer": dict(customer),
                    "addresses": [dict(row) for row in addresses],
                    "notes": [dict(row) for row in notes],
                    "orders": [dict(row) for row in orders],
                    "payment_summary": payment_summary,
                    "payment_history": payment_history
                })

            # Inventory: read-only overview
            if path == "/api/admin/inventory":
                _, staff = self.current_staff()
                if not staff:
                    raise APIError(401, "Authentication required.")
                if "inventory.view" not in staff.get("permissions", []):
                    raise APIError(403, "You do not have permission to view inventory.")

                with database_connection() as db:
                    rows = db.execute("""
                        SELECT p.product_id, p.sku, p.product_name_en,
                               p.product_name_am, p.model_number,
                               p.is_active,
                               c.name_en AS category_name,
                               b.brand_name,
                               COALESCE(i.quantity_on_hand, 0) AS quantity_on_hand,
                               COALESCE(i.quantity_reserved, 0) AS quantity_reserved,
                               COALESCE(i.quantity_on_hand, 0)
                                 - COALESCE(i.quantity_reserved, 0) AS available_quantity,
                               COALESCE(i.minimum_stock, 0) AS minimum_stock,
                               CASE
                                 WHEN COALESCE(i.quantity_on_hand, 0)
                                      - COALESCE(i.quantity_reserved, 0)
                                      <= COALESCE(i.minimum_stock, 0)
                                 THEN 1 ELSE 0
                               END AS is_low_stock,
                               i.updated_at AS inventory_updated_at
                        FROM products p
                        LEFT JOIN categories c ON c.category_id = p.category_id
                        LEFT JOIN brands b ON b.brand_id = p.brand_id
                        LEFT JOIN inventory i ON i.product_id = p.product_id
                        ORDER BY is_low_stock DESC, p.product_name_en, p.product_id
                    """).fetchall()

                items = [dict(row) for row in rows]
                return self.send_json(200, {
                    "success": True,
                    "count": len(items),
                    "low_stock_count": sum(item["is_low_stock"] for item in items),
                    "items": items
                })

            # Inventory: recent stock movement history
            if path == "/api/admin/inventory/movements":
                _, staff = self.current_staff()
                if not staff:
                    raise APIError(401, "Authentication required.")
                if "inventory.view" not in staff.get("permissions", []):
                    raise APIError(403, "You do not have permission to view inventory.")

                with database_connection() as db:
                    rows = db.execute("""
                        SELECT
                            sm.movement_id,
                            sm.product_id,
                            p.sku,
                            p.product_name_en,
                            p.product_name_am,
                            sm.movement_type,
                            sm.quantity_changed,
                            sm.previous_quantity,
                            sm.new_quantity,
                            r.reason_name,
                            sm.reason_notes,
                            CASE
                                WHEN s.staff_id IS NULL THEN 'Former staff member'
                                ELSE TRIM(s.first_name || ' ' || s.last_name)
                            END AS staff_name,
                            sm.created_at
                        FROM stock_movements sm
                        JOIN products p ON p.product_id = sm.product_id
                        LEFT JOIN stock_adjustment_reasons r
                            ON r.reason_id = sm.reason_id
                        LEFT JOIN staff s ON s.staff_id = sm.staff_id
                        ORDER BY sm.created_at DESC, sm.movement_id DESC
                        LIMIT 200
                    """).fetchall()

                movements = [dict(row) for row in rows]
                return self.send_json(200, {
                    "success": True,
                    "count": len(movements),
                    "movements": movements
                })

            if path == "/api/admin/payments/outstanding":
                _, staff = self.current_staff()
                if not staff:
                    raise APIError(401, "Authentication required.")
                if "payments.view" not in staff.get("permissions", []):
                    raise APIError(403, "You do not have permission to view payments.")

                with database_connection() as db:
                    rows = db.execute("""
                        SELECT
                            o.order_id,
                            o.order_reference,
                            o.order_status,
                            o.fulfilment_method,
                            o.grand_total,
                            o.customer_name_snapshot,
                            o.customer_phone_snapshot,
                            o.created_at,
                            COALESCE((
                                SELECT SUM(p.amount)
                                FROM payments p
                                WHERE p.order_id=o.order_id
                                  AND p.payment_status='verified'
                            ), 0) AS verified_total,
                            COALESCE((
                                SELECT SUM(p.amount)
                                FROM payments p
                                WHERE p.order_id=o.order_id
                                  AND p.payment_status='pending'
                            ), 0) AS pending_total
                        FROM orders o
                        WHERE o.order_status <> 'cancelled'
                        ORDER BY o.created_at DESC, o.order_id DESC
                        LIMIT 200
                    """).fetchall()

                    result = []
                    for row in rows:
                        item = dict(row)
                        item["outstanding_minor_units"] = max(
                            0, item["grand_total"] - item["verified_total"]
                        )
                        if item["outstanding_minor_units"] > 0:
                            result.append(item)

                return self.send_json(200, {
                    "success": True,
                    "count": len(result),
                    "items": result
                })

            if path == "/api/admin/payments":
                _, staff = self.current_staff()
                if not staff:
                    raise APIError(401, "Authentication required.")
                if "payments.view" not in staff.get("permissions", []):
                    raise APIError(403, "You do not have permission to view payments.")

                with database_connection() as db:
                    rows = db.execute("""
                        SELECT
                            p.payment_id,
                            p.order_id,
                            p.amount,
                            p.payment_method,
                            p.transaction_reference,
                            p.payment_status,
                            p.payment_date,
                            p.verified_at,
                            p.verification_notes,
                            p.created_at,
                            o.order_reference,
                            o.order_status,
                            o.grand_total,
                            o.customer_name_snapshot,
                            o.customer_phone_snapshot,
                            COALESCE((
                                SELECT SUM(p2.amount)
                                FROM payments p2
                                WHERE p2.order_id=o.order_id
                                  AND p2.payment_status='verified'
                            ), 0) AS verified_total,
                            COALESCE((
                                SELECT SUM(p3.amount)
                                FROM payments p3
                                WHERE p3.order_id=o.order_id
                                  AND p3.payment_status='pending'
                            ), 0) AS pending_total
                        FROM payments p
                        JOIN orders o ON o.order_id=p.order_id
                        ORDER BY p.created_at DESC, p.payment_id DESC
                        LIMIT 200
                    """).fetchall()

                    result = []
                    for row in rows:
                        item = dict(row)
                        item["outstanding_minor_units"] = max(
                            0, item["grand_total"] - item["verified_total"]
                        )
                        result.append(item)

                return self.send_json(200, {
                    "success": True,
                    "count": len(result),
                    "items": result
                })

            if path == "/api/admin/orders":
                _, staff = self.current_staff()
                if not staff:
                    raise APIError(401, "Authentication required.")
                if "orders.view" not in staff.get("permissions", []):
                    raise APIError(403, "You do not have permission to view orders.")

                with database_connection() as db:
                    order_rows = db.execute("""
                        SELECT order_id, order_reference, order_status,
                               fulfilment_method, grand_total,
                               customer_name_snapshot, customer_phone_snapshot,
                               customer_language, created_at, updated_at
                        FROM orders
                        ORDER BY created_at DESC, order_id DESC
                        LIMIT 100
                    """).fetchall()

                    result = []
                    for order in order_rows:
                        item_rows = db.execute("""
                            SELECT product_name_snapshot, model_snapshot,
                                   quantity, unit_price, line_total
                            FROM order_items
                            WHERE order_id=?
                            ORDER BY order_item_id
                        """, (order["order_id"],)).fetchall()

                        result.append({
                            "order_id": order["order_id"],
                            "order_reference": order["order_reference"],
                            "order_status": order["order_status"],
                            "fulfilment_method": order["fulfilment_method"],
                            "grand_total_minor_units": order["grand_total"],
                            "customer_name": order["customer_name_snapshot"],
                            "customer_phone": order["customer_phone_snapshot"],
                            "customer_language": order["customer_language"],
                            "created_at": order["created_at"],
                            "updated_at": order["updated_at"],
                            "items": [dict(item) for item in item_rows]
                        })

                return self.send_json(200, {
                    "success": True,
                    "count": len(result),
                    "items": result
                })

            if path == "/api/health":
                r = check_database()
                status = 200 if r["success"] else 503
                return self.send_json(status, {"status": "ok" if r["success"] else "error",
                    "database": {"table_count": r["table_count"], "expected_table_count": r["expected_table_count"],
                    "integrity_check": r["integrity_check"], "foreign_key_errors": r["foreign_key_error_count"]}})
            if path == "/api/admin/me":
                _, staff = self.current_staff()
                if not staff:
                    return self.send_json(401, {"error": "Authentication required."})
                return self.send_json(200, {"authenticated": True, "staff": staff})
            if path == "/api/categories": return self.send_json(200, {"items": categories()})
            if path == "/api/brands": return self.send_json(200, {"items": brands()})
            if path == "/api/products": return self.send_json(200, list_products(params))
            if path.startswith("/api/products/"):
                pid = as_int(path.rsplit("/", 1)[-1], "product_id", 1)
                return self.send_json(200, {"item": product_detail(pid)})
            raise APIError(404, "API endpoint not found.")
        except APIError as e:
            self.send_json(e.status, {"error": e.message})
        except sqlite3.Error:
            self.send_json(500, {"error": "A database error occurred."})
        except Exception:
            self.send_json(500, {"error": "An unexpected server error occurred."})

    def do_POST(self):
        path = urlparse(self.path).path.rstrip("/")
        try:
                       # Upload images for an existing product.

            # Customer address and note creation.
            customer_child_match = re.fullmatch(
                r"/api/admin/customers/([0-9]+)/(addresses|notes)",
                path
            )
            if customer_child_match:
                _, staff = self.current_staff()
                if not staff:
                    raise APIError(401, "Authentication required.")
                if "customers.update" not in staff.get("permissions", []):
                    raise APIError(403, "You do not have permission to update customers.")

                customer_id = as_int(customer_child_match.group(1), "customer_id", 1)
                child_type = customer_child_match.group(2)
                data = self.read_json()
                staff_id = staff.get("staff_id")

                if child_type == "addresses":
                    fields = {
                        "region": (100, True),
                        "zone": (100, False),
                        "town_city": (100, True),
                        "woreda": (100, False),
                        "kebele": (100, False),
                        "detailed_location": (500, True),
                        "address_label": (60, False),
                    }

                    values = {}
                    for field, (maximum, required) in fields.items():
                        value = str(data.get(field) or "").strip()
                        if required and not value:
                            raise APIError(400, field.replace("_", " ").title() + " is required.")
                        if len(value) > maximum:
                            raise APIError(400, field.replace("_", " ").title() + " is too long.")
                        values[field] = value or None

                    if not values["region"] or not values["town_city"] or not values["detailed_location"]:
                        raise APIError(400, "Region, town/city, and detailed location are required.")

                    is_default = data.get("is_default", False)
                    if not isinstance(is_default, bool):
                        raise APIError(400, "is_default must be true or false.")

                    with database_transaction() as db:
                        db.execute("BEGIN IMMEDIATE")

                        customer = db.execute(
                            "SELECT customer_id FROM customers WHERE customer_id=?",
                            (customer_id,)
                        ).fetchone()
                        if not customer:
                            raise APIError(404, "Customer not found.")

                        if is_default:
                            db.execute(
                                "UPDATE customer_addresses SET is_default=0 WHERE customer_id=?",
                                (customer_id,)
                            )

                        cursor = db.execute("""
                            INSERT INTO customer_addresses (
                                customer_id, region, zone, town_city, woreda,
                                kebele, detailed_location, address_label, is_default
                            )
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """, (
                            customer_id,
                            values["region"],
                            values["zone"],
                            values["town_city"],
                            values["woreda"],
                            values["kebele"],
                            values["detailed_location"],
                            values["address_label"],
                            int(is_default)
                        ))
                        address_id = cursor.lastrowid

                        db.execute("""
                            INSERT INTO audit_logs (
                                staff_id, action, module, record_id,
                                new_values, ip_address
                            )
                            VALUES (?, ?, ?, ?, ?, ?)
                        """, (
                            staff_id,
                            "customer_address_created",
                            "customers",
                            address_id,
                            json.dumps({
                                "customer_id": customer_id,
                                "address_label": values["address_label"],
                                "is_default": is_default
                            }, ensure_ascii=False),
                            self.request_ip()[:64]
                        ))

                    return self.send_json(201, {
                        "success": True,
                        "customer_id": customer_id,
                        "address_id": address_id
                    })

                note_text = str(data.get("note_text") or "").strip()
                if not note_text:
                    raise APIError(400, "Note text is required.")
                if len(note_text) > 2000:
                    raise APIError(400, "Note text cannot exceed 2000 characters.")

                with database_transaction() as db:
                    db.execute("BEGIN IMMEDIATE")

                    customer = db.execute(
                        "SELECT customer_id FROM customers WHERE customer_id=?",
                        (customer_id,)
                    ).fetchone()
                    if not customer:
                        raise APIError(404, "Customer not found.")

                    cursor = db.execute("""
                        INSERT INTO customer_notes (customer_id, staff_id, note_text)
                        VALUES (?, ?, ?)
                    """, (customer_id, staff_id, note_text))
                    note_id = cursor.lastrowid

                    db.execute("""
                        INSERT INTO audit_logs (
                            staff_id, action, module, record_id,
                            new_values, ip_address
                        )
                        VALUES (?, ?, ?, ?, ?, ?)
                    """, (
                        staff_id,
                        "customer_note_created",
                        "customers",
                        note_id,
                        json.dumps({
                            "customer_id": customer_id,
                            "note_id": note_id,
                            "note_length": len(note_text)
                        }),
                        self.request_ip()[:64]
                    ))

                return self.send_json(201, {
                    "success": True,
                    "customer_id": customer_id,
                    "note_id": note_id
                })

            upload_match = re.fullmatch(
                r"/api/admin/catalog/products/([0-9]+)/images",
                path
            )
            if upload_match:
                self.require_admin()
                product_id = as_int(upload_match.group(1), "product_id", 1)

                try:
                    length = int(self.headers.get("Content-Length", "0"))
                except ValueError:
                    raise APIError(400, "Invalid upload size.")

                if length <= 0:
                    raise APIError(400, "Select at least one image.")
                if length > MAX_PRODUCT_UPLOAD_BYTES:
                    raise APIError(413, "The total image upload is too large.")

                body = self.rfile.read(length)
                if len(body) != length:
                    raise APIError(400, "The image upload was incomplete.")

                images = parse_product_image_upload(
                    self.headers.get("Content-Type"),
                    body
                )

                saved_files = []

                try:
                    PRODUCT_IMAGE_DIR.mkdir(parents=True, exist_ok=True)

                    with database_transaction() as db:
                        if not db.execute(
                            "SELECT 1 FROM products WHERE product_id=?",
                            (product_id,)
                        ).fetchone():
                            raise APIError(404, "Product not found.")

                        existing = db.execute(
                            """SELECT COUNT(*) AS total,
                                      COALESCE(MAX(is_primary), 0) AS has_primary
                               FROM product_images
                               WHERE product_id=?""",
                            (product_id,)
                        ).fetchone()

                        existing_count = existing["total"]

                        if existing_count + len(images) > MAX_PRODUCT_IMAGES:
                            raise APIError(
                                400,
                                f"A product can have no more than {MAX_PRODUCT_IMAGES} images."
                            )

                        for index, (extension, image_data) in enumerate(images):
                            filename = secrets.token_hex(16) + extension
                            target = PRODUCT_IMAGE_DIR / filename

                            target.write_bytes(image_data)
                            saved_files.append(target)

                            is_primary = (
                                1 if not existing["has_primary"] and index == 0 else 0
                            )

                            db.execute(
                                """INSERT INTO product_images
                                   (product_id, image_path, is_primary, display_order)
                                   VALUES (?, ?, ?, ?)""",
                                (
                                    product_id,
                                    f"/media/products/{filename}",
                                    is_primary,
                                    existing_count + index
                                )
                            )

                except Exception:
                    for target in saved_files:
                        try:
                            if target.exists():
                                target.unlink()
                        except OSError:
                            pass
                    raise

                with database_connection() as db:
                    rows = db.execute(
                        """SELECT image_id, image_path, is_primary, display_order
                           FROM product_images
                           WHERE product_id=?
                           ORDER BY is_primary DESC, display_order, image_id""",
                        (product_id,)
                    ).fetchall()

                return self.send_json(201, {
                    "success": True,
                    "product_id": product_id,
                    "items": [dict(row) for row in rows]
                })

            if path.startswith("/api/admin/orders/") and path.endswith("/status"):
                _, staff = self.current_staff()
                if not staff:
                    raise APIError(401, "Authentication required.")
                if "orders.update" not in staff.get("permissions", []):
                    raise APIError(403, "You do not have permission to update orders.")

                parts = path.strip("/").split("/")
                if len(parts) != 5 or parts[:3] != ["api", "admin", "orders"] or parts[4] != "status":
                    raise APIError(404, "Order status endpoint not found.")

                order_id = as_int(parts[3], "order_id", 1)
                data = self.read_json()
                new_status = str(data.get("order_status", "")).strip()

                allowed_transitions = {
                    "pending": ("confirmed", "cancelled"),
                    "confirmed": ("processing", "cancelled"),
                    "processing": ("ready_for_pickup", "cancelled"),
                    "ready_for_pickup": ("completed", "cancelled"),
                }

                if new_status not in (
                    "confirmed", "processing", "ready_for_pickup",
                    "completed", "cancelled"
                ):
                    raise APIError(400, "Invalid order status.")

                with database_transaction() as db:
                    order = db.execute("""
                        SELECT order_id, order_reference, order_status,
                               fulfilment_method, grand_total
                        FROM orders WHERE order_id=?
                    """, (order_id,)).fetchone()

                    if not order:
                        raise APIError(404, "Order not found.")

                    old_status = order["order_status"]
                    if new_status not in allowed_transitions.get(old_status, ()):
                        raise APIError(
                            409,
                            "This order cannot move from " + old_status +
                            " to " + new_status + "."
                        )

                    if new_status in ("ready_for_pickup", "completed"):
                        if order["fulfilment_method"] != "pickup":
                            raise APIError(400, "This action is currently available for pickup orders only.")

                    items = db.execute("""
                        SELECT order_item_id, product_id, quantity,
                               product_name_snapshot
                        FROM order_items WHERE order_id=?
                        ORDER BY order_item_id
                    """, (order_id,)).fetchall()

                    if not items:
                        raise APIError(409, "This order has no items.")

                    if new_status == "cancelled":
                        for item in items:
                            changed = db.execute("""
                                UPDATE inventory
                                SET quantity_reserved=quantity_reserved-?,
                                    updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')
                                WHERE product_id=? AND quantity_reserved>=?
                            """, (
                                item["quantity"], item["product_id"], item["quantity"]
                            ))
                            if changed.rowcount != 1:
                                raise APIError(409, "Unable to safely release reserved stock.")

                    if new_status == "completed":
                        for item in items:
                            inventory = db.execute("""
                                SELECT quantity_on_hand, quantity_reserved
                                FROM inventory WHERE product_id=?
                            """, (item["product_id"],)).fetchone()

                            if not inventory or inventory["quantity_reserved"] < item["quantity"] or inventory["quantity_on_hand"] < item["quantity"]:
                                raise APIError(409, "Reserved stock is insufficient to complete this order.")

                            previous = inventory["quantity_on_hand"]
                            updated = db.execute("""
                                UPDATE inventory
                                SET quantity_on_hand=quantity_on_hand-?,
                                    quantity_reserved=quantity_reserved-?,
                                    updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')
                                WHERE product_id=?
                                  AND quantity_on_hand>=?
                                  AND quantity_reserved>=?
                            """, (
                                item["quantity"], item["quantity"], item["product_id"],
                                item["quantity"], item["quantity"]
                            ))

                            if updated.rowcount != 1:
                                raise APIError(409, "Stock changed. Please try again.")

                            db.execute("""
                                INSERT INTO stock_movements
                                (product_id, order_item_id, staff_id, movement_type,
                                 quantity_changed, previous_quantity, new_quantity, reason_notes)
                                VALUES (?, ?, ?, 'deduction', ?, ?, ?, ?)
                            """, (
                                item["product_id"], item["order_item_id"],
                                staff["staff_id"], -item["quantity"], previous,
                                previous - item["quantity"],
                                "Pickup order " + order["order_reference"] + " completed"
                            ))

                    updated_order = db.execute("""
                        UPDATE orders
                        SET order_status=?,
                            updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')
                        WHERE order_id=? AND order_status=?
                    """, (new_status, order_id, old_status))

                    if updated_order.rowcount != 1:
                        raise APIError(409, "Order status changed. Refresh and try again.")

                    db.execute("""
                        INSERT INTO audit_logs
                        (staff_id, action, module, record_id, old_values, new_values, ip_address)
                        VALUES (?, ?, 'orders', ?, ?, ?, ?)
                    """, (
                        staff["staff_id"],
                        "order_status_updated",
                        order_id,
                        json.dumps({"order_status": old_status}),
                        json.dumps({"order_status": new_status}),
                        self.request_ip()
                    ))

                return self.send_json(200, {
                    "success": True,
                    "order_id": order_id,
                    "order_reference": order["order_reference"],
                    "old_status": old_status,
                    "order_status": new_status
                })

            # Create a new product.
            if path == "/api/admin/catalog/products":
                staff=self.require_admin()
                data=self.read_json()
                sku=str(data.get("sku","")).strip()
                name=str(data.get("product_name_en","")).strip()
                if not sku or len(sku)>80: raise APIError(400,"SKU is required (maximum 80 characters).")
                if not name or len(name)>180: raise APIError(400,"English product name is required (maximum 180 characters).")
                category=as_int(data.get("category_id"),"category_id",1)
                brand=data.get("brand_id") or None
                if brand is not None: brand=as_int(brand,"brand_id",1)
                price=as_int(data.get("selling_price"),"selling_price",1)
                cost=data.get("purchase_cost")
                if cost not in (None,""): cost=as_int(cost,"purchase_cost",0)
                else: cost=None
                stock=as_int(data.get("opening_stock",0),"opening_stock",0,100000000)
                minimum=as_int(data.get("minimum_stock",0),"minimum_stock",0,100000000)
                warranty=as_int(data.get("warranty_months",0),"warranty_months",0,1200)
                with database_transaction() as db:
                    if not db.execute("SELECT 1 FROM categories WHERE category_id=? AND is_active=1",(category,)).fetchone():
                        raise APIError(400,"Choose an active category.")
                    if brand is not None and not db.execute("SELECT 1 FROM brands WHERE brand_id=? AND is_active=1",(brand,)).fetchone():
                        raise APIError(400,"Choose an active brand.")
                    cur=db.execute("""INSERT INTO products
                        (sku,category_id,brand_id,product_name_en,product_name_am,model_number,
                         description_en,description_am,purchase_cost,selling_price,warranty_months,is_featured,is_active)
                        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,1)""",
                        (sku,category,brand,name,str(data.get("product_name_am","")).strip() or None,
                         str(data.get("model_number","")).strip() or None,
                         str(data.get("description_en","")).strip() or None,
                         str(data.get("description_am","")).strip() or None,cost,price,warranty,
                         1 if data.get("is_featured") else 0))
                    pid=cur.lastrowid
                    db.execute("INSERT INTO inventory(product_id,quantity_on_hand,quantity_reserved,minimum_stock) VALUES(?,?,0,?)",(pid,stock,minimum))
                    if stock:
                        db.execute("""INSERT INTO stock_movements(product_id,staff_id,movement_type,quantity_changed,
                            previous_quantity,new_quantity,reason_notes) VALUES(?,?,'addition',?,0,?,?)""",
                            (pid,staff.get("staff_id"),stock,stock,"Opening stock when product was created"))
                return self.send_json(201,{"success":True,"product_id":pid})
            if path == "/api/admin/catalog/categories":
                self.require_admin()
                data = self.read_json()
                name = str(data.get("name_en", "")).strip()
                if not name or len(name) > 120:
                    raise APIError(400, "English category name is required (maximum 120 characters).")
                name_am = str(data.get("name_am", "")).strip() or None
                desc_en = str(data.get("description_en", "")).strip() or None
                desc_am = str(data.get("description_am", "")).strip() or None
                parent = data.get("parent_category_id") or None
                order = as_int(data.get("display_order", 0), "display_order", 0, 100000)
                with database_transaction() as db:
                    if parent is not None:
                        parent = as_int(parent, "parent_category_id", 1)
                        if not db.execute("SELECT 1 FROM categories WHERE category_id=? AND is_active=1", (parent,)).fetchone():
                            raise APIError(400, "Parent category does not exist or is inactive.")
                    cur = db.execute("""INSERT INTO categories
                        (parent_category_id,name_en,name_am,description_en,description_am,display_order,is_active)
                        VALUES (?,?,?,?,?,?,1)""", (parent,name,name_am,desc_en,desc_am,order))
                    new_id = cur.lastrowid
                return self.send_json(201, {"success":True,"category_id":new_id})
            if path == "/api/admin/catalog/brands":
                self.require_admin()
                data = self.read_json()
                name = str(data.get("brand_name", "")).strip()
                if not name or len(name) > 100:
                    raise APIError(400, "Brand name is required (maximum 100 characters).")
                description = str(data.get("description", "")).strip() or None
                with database_transaction() as db:
                    cur = db.execute("INSERT INTO brands (brand_name,description,is_active) VALUES (?,?,1)", (name,description))
                    new_id = cur.lastrowid
                return self.send_json(201, {"success":True,"brand_id":new_id})
            # Record a full or partial payment against an order.
            if path == "/api/admin/payments":
                _, staff = self.current_staff()
                if not staff:
                    raise APIError(401, "Authentication required.")
                if "payments.record" not in staff.get("permissions", []):
                    raise APIError(403, "You do not have permission to record payments.")

                data = self.read_json()
                order_id = as_int(data.get("order_id"), "order_id", 1)
                amount = as_int(data.get("amount_minor_units"), "amount_minor_units", 1)
                method = str(data.get("payment_method", "")).strip()
                raw_reference = data.get("transaction_reference")
                reference = str(raw_reference).strip() if raw_reference is not None else ""

                if method not in ("bank_transfer", "mobile_banking", "cash", "other"):
                    raise APIError(400, "Invalid payment method.")
                if len(reference) > 100:
                    raise APIError(400, "Transaction reference is too long.")

                with database_transaction() as db:
                    db.execute("BEGIN IMMEDIATE")

                    order = db.execute("""
                        SELECT order_id, order_reference, order_status, grand_total
                        FROM orders
                        WHERE order_id=?
                    """, (order_id,)).fetchone()

                    if not order:
                        raise APIError(404, "Order not found.")
                    if order["order_status"] == "cancelled":
                        raise APIError(409, "Payments cannot be recorded for a cancelled order.")

                    totals = db.execute("""
                        SELECT COALESCE(SUM(amount), 0) AS recorded_amount
                        FROM payments
                        WHERE order_id=?
                          AND payment_status IN ('pending', 'verified')
                    """, (order_id,)).fetchone()

                    remaining = order["grand_total"] - totals["recorded_amount"]
                    if remaining <= 0:
                        raise APIError(409, "This order has no remaining balance.")
                    if amount > remaining:
                        raise APIError(400, "Payment exceeds the remaining order balance.")

                    cursor = db.execute("""
                        INSERT INTO payments
                            (order_id, amount, payment_method,
                             transaction_reference, payment_status)
                        VALUES (?, ?, ?, ?, 'pending')
                    """, (order_id, amount, method, reference or None))

                    payment_id = cursor.lastrowid

                    db.execute("""
                        INSERT INTO payment_verification_history
                            (payment_id, staff_id, previous_status, new_status, notes)
                        VALUES (?, ?, NULL, 'pending', 'Payment recorded.')
                    """, (payment_id, staff["staff_id"]))

                    db.execute("""
                        INSERT INTO audit_logs
                            (staff_id, action, module, record_id,
                             old_values, new_values, ip_address)
                        VALUES (?, 'payment_recorded', 'payments', ?, NULL, ?, ?)
                    """, (
                        staff["staff_id"],
                        payment_id,
                        json.dumps({
                            "order_id": order_id,
                            "amount_minor_units": amount,
                            "payment_method": method,
                            "payment_status": "pending"
                        }),
                        self.request_ip()
                    ))

                return self.send_json(201, {
                    "success": True,
                    "payment_id": payment_id,
                    "order_reference": order["order_reference"],
                    "amount_minor_units": amount,
                    "payment_status": "pending"
                })

            # Verify or reject a pending payment.
            if path.startswith("/api/admin/payments/") and path.endswith("/verify"):
                _, staff = self.current_staff()
                if not staff:
                    raise APIError(401, "Authentication required.")
                if "payments.verify" not in staff.get("permissions", []):
                    raise APIError(403, "You do not have permission to verify payments.")

                parts = path.strip("/").split("/")
                if len(parts) != 5 or parts[:3] != ["api", "admin", "payments"] or parts[4] != "verify":
                    raise APIError(404, "Payment verification endpoint not found.")

                payment_id = as_int(parts[3], "payment_id", 1)
                data = self.read_json()
                new_status = str(data.get("payment_status", "")).strip()
                notes = str(data.get("notes", "")).strip()

                if new_status not in ("verified", "rejected"):
                    raise APIError(400, "Choose verified or rejected.")
                if len(notes) > 500:
                    raise APIError(400, "Verification notes are too long.")

                with database_transaction() as db:
                    db.execute("BEGIN IMMEDIATE")

                    payment = db.execute("""
                        SELECT p.payment_id, p.order_id, p.amount, p.payment_status,
                               o.order_reference, o.grand_total
                        FROM payments p
                        JOIN orders o ON o.order_id=p.order_id
                        WHERE p.payment_id=?
                    """, (payment_id,)).fetchone()

                    if not payment:
                        raise APIError(404, "Payment not found.")
                    if payment["payment_status"] != "pending":
                        raise APIError(409, "Only pending payments can be verified or rejected.")

                    if new_status == "verified":
                        totals = db.execute("""
                            SELECT COALESCE(SUM(amount), 0) AS verified_amount
                            FROM payments
                            WHERE order_id=? AND payment_status='verified'
                        """, (payment["order_id"],)).fetchone()

                        if totals["verified_amount"] + payment["amount"] > payment["grand_total"]:
                            raise APIError(409, "Verified payments would exceed the order total.")

                    updated = db.execute("""
                        UPDATE payments
                        SET payment_status=?,
                            verified_by=?,
                            verified_at=CASE
                                WHEN ?='verified'
                                THEN strftime('%Y-%m-%dT%H:%M:%fZ','now')
                                ELSE NULL
                            END,
                            verification_notes=?
                        WHERE payment_id=? AND payment_status='pending'
                    """, (
                        new_status,
                        staff["staff_id"] if new_status == "verified" else None,
                        new_status,
                        notes or None,
                        payment_id
                    ))

                    if updated.rowcount != 1:
                        raise APIError(409, "Payment status changed. Refresh and try again.")

                    db.execute("""
                        INSERT INTO payment_verification_history
                            (payment_id, staff_id, previous_status, new_status, notes)
                        VALUES (?, ?, 'pending', ?, ?)
                    """, (payment_id, staff["staff_id"], new_status, notes or None))

                    db.execute("""
                        INSERT INTO audit_logs
                            (staff_id, action, module, record_id,
                             old_values, new_values, ip_address)
                        VALUES (?, 'payment_status_updated', 'payments', ?, ?, ?, ?)
                    """, (
                        staff["staff_id"],
                        payment_id,
                        json.dumps({"payment_status": "pending"}),
                        json.dumps({"payment_status": new_status, "notes": notes}),
                        self.request_ip()
                    ))

                return self.send_json(200, {
                    "success": True,
                    "payment_id": payment_id,
                    "order_reference": payment["order_reference"],
                    "old_status": "pending",
                    "payment_status": new_status
                })

            # Record an inventory adjustment with an auditable stock movement.
            if path == "/api/admin/inventory/adjustments":
                _, staff = self.current_staff()
                if not staff:
                    raise APIError(401, "Authentication required.")
                if "inventory.adjust" not in staff.get("permissions", []):
                    raise APIError(403, "You do not have permission to adjust inventory.")

                data = self.read_json()
                product_id = as_int(data.get("product_id"), "product_id", 1)
                reason = str(data.get("reason", "")).strip()
                action = str(data.get("action", "")).strip()
                notes = str(data.get("notes", "")).strip()

                allowed_reasons = {
                    "New Purchase", "Customer Return", "Damaged Goods",
                    "Lost Stock", "Stock Correction", "Other"
                }
                allowed_actions = {"addition", "deduction", "correction", "return"}

                if reason not in allowed_reasons:
                    raise APIError(400, "Choose a valid stock adjustment reason.")
                if action not in allowed_actions:
                    raise APIError(400, "Choose a valid stock adjustment action.")
                if len(notes) > 500:
                    raise APIError(400, "Notes must be 500 characters or fewer.")
                if reason == "Other" and not notes:
                    raise APIError(400, "Please explain the reason in the notes.")

                if reason == "New Purchase" and action != "addition":
                    raise APIError(400, "A new purchase must increase stock.")
                if reason == "Customer Return" and action != "return":
                    raise APIError(400, "A customer return must use the return action.")
                if reason in ("Damaged Goods", "Lost Stock") and action != "deduction":
                    raise APIError(400, "Damaged or lost goods must decrease stock.")
                if reason == "Stock Correction" and action != "correction":
                    raise APIError(400, "A stock correction must use the correction action.")

                if action == "correction":
                    try:
                        delta = int(data.get("quantity"))
                    except (TypeError, ValueError):
                        raise APIError(400, "Correction quantity must be a whole number.")
                    if delta == 0 or abs(delta) > 100000000:
                        raise APIError(400, "Correction quantity must be non-zero and within the allowed limit.")
                else:
                    quantity = as_int(data.get("quantity"), "quantity", 1, 100000000)
                    delta = -quantity if action == "deduction" else quantity

                movement_type = action

                with database_transaction() as db:
                    db.execute("BEGIN IMMEDIATE")

                    product = db.execute(
                        "SELECT product_id FROM products WHERE product_id=?",
                        (product_id,)
                    ).fetchone()
                    if not product:
                        raise APIError(404, "Product not found.")

                    inventory = db.execute(
                        """SELECT quantity_on_hand, quantity_reserved
                           FROM inventory WHERE product_id=?""",
                        (product_id,)
                    ).fetchone()
                    if not inventory:
                        raise APIError(404, "Inventory record not found for this product.")

                    previous = inventory["quantity_on_hand"]
                    reserved = inventory["quantity_reserved"]
                    new_quantity = previous + delta

                    if new_quantity < 0:
                        raise APIError(400, "This adjustment would make physical stock negative.")
                    if new_quantity < reserved:
                        raise APIError(400, "Stock cannot be reduced below the quantity reserved for orders.")

                    db.execute(
                        """INSERT INTO stock_adjustment_reasons (reason_name, is_active)
                           VALUES (?, 1)
                           ON CONFLICT(reason_name) DO UPDATE SET is_active=1""",
                        (reason,)
                    )
                    reason_row = db.execute(
                        "SELECT reason_id FROM stock_adjustment_reasons WHERE reason_name=?",
                        (reason,)
                    ).fetchone()

                    db.execute(
                        """UPDATE inventory
                           SET quantity_on_hand=?,
                               updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')
                           WHERE product_id=?""",
                        (new_quantity, product_id)
                    )

                    cursor = db.execute(
                        """INSERT INTO stock_movements
                           (product_id, staff_id, reason_id, movement_type,
                            quantity_changed, previous_quantity, new_quantity, reason_notes)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                        (
                            product_id, staff.get("staff_id"), reason_row["reason_id"],
                            movement_type, delta, previous, new_quantity, notes or None
                        )
                    )
                    movement_id = cursor.lastrowid

                return self.send_json(201, {
                    "success": True,
                    "movement_id": movement_id,
                    "product_id": product_id,
                    "movement_type": movement_type,
                    "quantity_changed": delta,
                    "previous_quantity": previous,
                    "new_quantity": new_quantity
                })

            if path == "/api/orders":
                data = self.read_json()
                customer = data.get("customer")
                items = data.get("items")

                if not isinstance(customer, dict):
                    raise APIError(400, "Customer details are required.")
                if not isinstance(items, list) or not items or len(items) > 30:
                    raise APIError(400, "Provide between 1 and 30 order items.")

                first_name = str(customer.get("first_name", "")).strip()
                last_name = str(customer.get("last_name", "")).strip()
                phone = str(customer.get("phone", "")).strip()
                email = str(customer.get("email", "")).strip() or None
                language = str(customer.get("preferred_language", "en")).strip()

                if not first_name or len(first_name) > 100:
                    raise APIError(400, "First name is required (maximum 100 characters).")
                if len(last_name) > 100:
                    raise APIError(400, "Last name is too long.")
                if len(phone) < 7 or len(phone) > 30:
                    raise APIError(400, "Enter a valid phone number.")
                if email is not None and (len(email) > 254 or "@" not in email):
                    raise APIError(400, "Enter a valid email address.")
                if language not in ("en", "am"):
                    raise APIError(400, "Language must be en or am.")

                fulfilment = str(data.get("fulfilment_method", "pickup")).strip()
                if fulfilment != "pickup":
                    raise APIError(400, "Delivery checkout is not available yet. Please choose pickup.")

                notes = str(data.get("customer_notes", "")).strip() or None
                if notes and len(notes) > 1000:
                    raise APIError(400, "Order notes must be no more than 1000 characters.")

                quantities = {}
                for item in items:
                    if not isinstance(item, dict):
                        raise APIError(400, "Invalid order item.")
                    pid = as_int(item.get("product_id"), "product_id", 1)
                    qty = as_int(item.get("quantity"), "quantity", 1, 100000)
                    quantities[pid] = quantities.get(pid, 0) + qty

                order_reference = (
                    "GIZE-" + datetime.now().strftime("%Y%m%d") +
                    "-" + secrets.token_hex(4).upper()
                )
                full_name = (first_name + " " + last_name).strip()

                with database_transaction() as db:
                    existing = db.execute(
                        "SELECT customer_id FROM customers WHERE phone=? ORDER BY customer_id DESC LIMIT 1",
                        (phone,)
                    ).fetchone()

                    if existing:
                        customer_id = existing["customer_id"]
                        db.execute(
                            """UPDATE customers
                               SET first_name=?, last_name=?, email=?, preferred_language=?,
                                   updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')
                               WHERE customer_id=?""",
                            (first_name, last_name or None, email, language, customer_id)
                        )
                    else:
                        cur = db.execute(
                            """INSERT INTO customers
                               (first_name,last_name,phone,email,preferred_language)
                               VALUES (?,?,?,?,?)""",
                            (first_name, last_name or None, phone, email, language)
                        )
                        customer_id = cur.lastrowid

                    verified_items = []
                    subtotal = 0

                    for pid, qty in quantities.items():
                        product = db.execute(
                            """SELECT p.product_id, p.product_name_en, p.model_number,
                                      p.selling_price, i.quantity_on_hand, i.quantity_reserved
                               FROM products p
                               JOIN inventory i ON i.product_id=p.product_id
                               WHERE p.product_id=? AND p.is_active=1""",
                            (pid,)
                        ).fetchone()

                        if not product:
                            raise APIError(400, "A selected product is unavailable.")

                        available = product["quantity_on_hand"] - product["quantity_reserved"]
                        if available < qty:
                            raise APIError(
                                409,
                                "Insufficient stock for " + product["product_name_en"] +
                                ". Available quantity: " + str(available)
                            )

                        price = product["selling_price"]
                        if price <= 0:
                            raise APIError(400, "A selected product has an invalid price.")

                        updated = db.execute(
                            """UPDATE inventory
                               SET quantity_reserved=quantity_reserved+?,
                                   updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')
                               WHERE product_id=?
                                 AND quantity_on_hand-quantity_reserved>=?""",
                            (qty, pid, qty)
                        )

                        if updated.rowcount != 1:
                            raise APIError(409, "Stock changed. Please review your cart and try again.")

                        line_total = price * qty
                        subtotal += line_total
                        verified_items.append({
                            "product_id": pid,
                            "name": product["product_name_en"],
                            "model": product["model_number"],
                            "quantity": qty,
                            "price": price,
                            "line_total": line_total
                        })

                    cur = db.execute(
                        """INSERT INTO orders
                           (order_reference,customer_id,order_status,fulfilment_method,
                            subtotal,discount_total,delivery_fee,grand_total,
                            customer_name_snapshot,customer_phone_snapshot,
                            customer_language,customer_notes)
                           VALUES (?,?,'pending','pickup',?,0,0,?,?,?, ?,?)""",
                        (order_reference, customer_id, subtotal, subtotal,
                         full_name, phone, language, notes)
                    )
                    order_id = cur.lastrowid

                    for item in verified_items:
                        db.execute(
                            """INSERT INTO order_items
                               (order_id,product_id,product_name_snapshot,model_snapshot,
                                quantity,unit_price,discount_amount,line_total)
                               VALUES (?,?,?,?,?,?,0,?)""",
                            (order_id, item["product_id"], item["name"], item["model"],
                             item["quantity"], item["price"], item["line_total"])
                        )

                return self.send_json(201, {
                    "success": True,
                    "message": "Pickup order created successfully.",
                    "order_id": order_id,
                    "order_reference": order_reference,
                    "order_status": "pending",
                    "fulfilment_method": "pickup",
                    "currency": "ETB",
                    "subtotal_minor_units": subtotal,
                    "grand_total_minor_units": subtotal,
                    "items": verified_items
                })
            if path == "/api/admin/login":
                data = self.read_json()
                result, status = authenticate(data.get("username"), data.get("password"),
                    self.request_ip(), self.headers.get("User-Agent", ""))
                if status == "rate_limited":
                    return self.send_json(429, {"error": "Too many login attempts. Wait 15 minutes and try again."})
                if not result:
                    return self.send_json(401, {"error": "Username or password is incorrect, or the account is inactive."})
                cookie = (f"{SESSION_COOKIE}={result['token']}; Path=/; HttpOnly; SameSite=Strict; "
                          f"Max-Age={SESSION_HOURS * 3600}" + ("; Secure" if COOKIE_SECURE else ""))
                staff = {k: result[k] for k in ("staff_id", "first_name", "last_name", "username", "expires_at")}
                return self.send_json(200, {"authenticated": True, "staff": staff},
                                      [("Set-Cookie", cookie)])
            if path == "/api/admin/logout":
                token = parse_session_cookie(self.headers.get("Cookie", ""))
                revoke_session(token, self.request_ip())
                cookie = f"{SESSION_COOKIE}=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0" + ("; Secure" if COOKIE_SECURE else "")
                return self.send_json(200, {"success": True, "message": "Logged out."},
                                      [("Set-Cookie", cookie)])
            return self.send_json(404, {"error": "API endpoint not found."})
        except APIError as e:
            self.send_json(e.status, {"error": e.message})
        except sqlite3.IntegrityError:
            self.send_json(409, {"error": "That name already exists or conflicts with an existing record."})
        except Exception:
            self.send_json(500, {"error": "The request could not be completed."})

    def do_PUT(self):
        path = urlparse(self.path).path.rstrip("/")
        try:
            # Customer updates use their own permission, not administrator-only access.
            if path.startswith("/api/admin/customers/"):
                _, staff = self.current_staff()
                if not staff:
                    raise APIError(401, "Authentication required.")
                if "customers.update" not in staff.get("permissions", []):
                    raise APIError(403, "You do not have permission to update customers.")

                parts = path.strip("/").split("/")
                if len(parts) != 4 or parts[:3] != ["api", "admin", "customers"]:
                    raise APIError(404, "Customer endpoint not found.")

                customer_id = as_int(parts[3], "customer_id", 1)
                data = self.read_json()

                first_name = str(data.get("first_name", "")).strip()
                last_name = str(data.get("last_name") or "").strip()
                phone = str(data.get("phone", "")).strip()
                email = str(data.get("email") or "").strip() or None
                language = str(data.get("preferred_language", "en")).strip()
                status = str(data.get("customer_status", "active")).strip()

                if not first_name or len(first_name) > 100:
                    raise APIError(400, "First name is required (maximum 100 characters).")
                if len(last_name) > 100:
                    raise APIError(400, "Last name is too long.")
                if len(phone) < 7 or len(phone) > 30:
                    raise APIError(400, "Enter a valid phone number.")
                if email is not None and (len(email) > 254 or "@" not in email):
                    raise APIError(400, "Enter a valid email address.")
                if language not in ("en", "am"):
                    raise APIError(400, "Language must be en or am.")
                if status not in ("active", "inactive"):
                    raise APIError(400, "Customer status must be active or inactive.")

                with database_transaction() as db:
                    existing = db.execute(
                        """SELECT customer_id, first_name, last_name, phone, email,
                                  preferred_language, customer_status
                           FROM customers WHERE customer_id=?""",
                        (customer_id,)
                    ).fetchone()
                    if not existing:
                        raise APIError(404, "Customer not found.")

                    duplicate = db.execute(
                        "SELECT customer_id FROM customers WHERE phone=? AND customer_id<>? LIMIT 1",
                        (phone, customer_id)
                    ).fetchone()
                    if duplicate:
                        raise APIError(409, "That phone number is already used by another customer.")

                    old_profile = {
                        "first_name": existing["first_name"] or "",
                        "last_name": existing["last_name"] or "",
                        "phone": existing["phone"] or "",
                        "email": existing["email"] or "",
                        "preferred_language": existing["preferred_language"] or "",
                        "customer_status": existing["customer_status"] or "",
                    }
                    new_profile = {
                        "first_name": first_name,
                        "last_name": last_name,
                        "phone": phone,
                        "email": email or "",
                        "preferred_language": language,
                        "customer_status": status,
                    }
                    changed_fields = [
                        field for field in old_profile
                        if old_profile[field] != new_profile[field]
                    ]

                    db.execute("""
                        UPDATE customers
                        SET first_name=?, last_name=?, phone=?, email=?,
                            preferred_language=?, customer_status=?,
                            updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')
                        WHERE customer_id=?
                    """, (
                        first_name, last_name or None, phone, email,
                        language, status, customer_id
                    ))

                    if changed_fields:
                        db.execute("""
                            INSERT INTO audit_logs (
                                staff_id, action, module, record_id,
                                new_values, ip_address
                            )
                            VALUES (?, ?, ?, ?, ?, ?)
                        """, (
                            staff.get("staff_id"),
                            "customer_profile_updated",
                            "customers",
                            customer_id,
                            json.dumps({
                                "changed_fields": changed_fields
                            }),
                            self.request_ip()[:64]
                        ))

                return self.send_json(200, {"success": True})

            # Select the primary product image.
            primary_match = re.fullmatch(
                r"/api/admin/catalog/products/([0-9]+)/images/([0-9]+)/primary",
                path
            )
            if primary_match:
                self.require_admin()
                product_id = as_int(primary_match.group(1), "product_id", 1)
                image_id = as_int(primary_match.group(2), "image_id", 1)

                with database_transaction() as db:
                    image = db.execute(
                        """SELECT image_id FROM product_images
                           WHERE image_id=? AND product_id=?""",
                        (image_id, product_id)
                    ).fetchone()

                    if not image:
                        raise APIError(404, "Product image not found.")

                    db.execute(
                        "UPDATE product_images SET is_primary=0 WHERE product_id=?",
                        (product_id,)
                    )
                    db.execute(
                        """UPDATE product_images SET is_primary=1
                           WHERE image_id=? AND product_id=?""",
                        (image_id, product_id)
                    )

                return self.send_json(200, {
                    "success": True,
                    "product_id": product_id,
                    "primary_image_id": image_id
                })
            self.require_admin()
            data = self.read_json()
            if path.startswith("/api/admin/catalog/products/"):
                pid=as_int(path.rsplit("/",1)[-1],"product_id",1)
                sku=str(data.get("sku","")).strip()
                name=str(data.get("product_name_en","")).strip()
                if not sku or len(sku)>80: raise APIError(400,"SKU is required (maximum 80 characters).")
                if not name or len(name)>180: raise APIError(400,"English product name is required.")
                category=as_int(data.get("category_id"),"category_id",1)
                brand=data.get("brand_id") or None
                if brand is not None: brand=as_int(brand,"brand_id",1)
                price=as_int(data.get("selling_price"),"selling_price",1)
                cost=data.get("purchase_cost")
                cost=as_int(cost,"purchase_cost",0) if cost not in (None,"") else None
                warranty=as_int(data.get("warranty_months",0),"warranty_months",0,1200)
                with database_transaction() as db:
                    if not db.execute("SELECT 1 FROM categories WHERE category_id=? AND is_active=1",(category,)).fetchone():
                        raise APIError(400,"Choose an active category.")
                    if brand is not None and not db.execute("SELECT 1 FROM brands WHERE brand_id=? AND is_active=1",(brand,)).fetchone():
                        raise APIError(400,"Choose an active brand.")
                    cur=db.execute("""UPDATE products SET sku=?,category_id=?,brand_id=?,product_name_en=?,
                        product_name_am=?,model_number=?,description_en=?,description_am=?,purchase_cost=?,
                        selling_price=?,warranty_months=?,is_featured=?,is_active=?,
                        updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE product_id=?""",
                        (sku,category,brand,name,str(data.get("product_name_am","")).strip() or None,
                         str(data.get("model_number","")).strip() or None,
                         str(data.get("description_en","")).strip() or None,
                         str(data.get("description_am","")).strip() or None,cost,price,warranty,
                         1 if data.get("is_featured") else 0,1 if data.get("is_active",True) else 0,pid))
                    if cur.rowcount==0: raise APIError(404,"Product not found.")
                    db.execute("UPDATE inventory SET minimum_stock=?,updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE product_id=?",
                               (as_int(data.get("minimum_stock",0),"minimum_stock",0),pid))
                return self.send_json(200,{"success":True})
            if path.startswith("/api/admin/catalog/categories/"):
                cid = as_int(path.rsplit("/",1)[-1], "category_id", 1)
                name = str(data.get("name_en","")).strip()
                if not name or len(name)>120:
                    raise APIError(400, "English category name is required (maximum 120 characters).")
                parent = data.get("parent_category_id") or None
                order = as_int(data.get("display_order",0),"display_order",0,100000)
                with database_transaction() as db:
                    if parent is not None:
                        parent = as_int(parent,"parent_category_id",1)
                        if parent == cid or not db.execute("SELECT 1 FROM categories WHERE category_id=? AND is_active=1",(parent,)).fetchone():
                            raise APIError(400,"Choose a different active parent category.")
                    cur=db.execute("""UPDATE categories SET parent_category_id=?,name_en=?,name_am=?,
                        description_en=?,description_am=?,display_order=?,is_active=? WHERE category_id=?""",
                        (parent,name,str(data.get("name_am","")).strip() or None,
                         str(data.get("description_en","")).strip() or None,
                         str(data.get("description_am","")).strip() or None,order,
                         1 if data.get("is_active",True) else 0,cid))
                    if cur.rowcount == 0: raise APIError(404,"Category not found.")
                return self.send_json(200,{"success":True})
            if path.startswith("/api/admin/catalog/brands/"):
                bid=as_int(path.rsplit("/",1)[-1],"brand_id",1)
                name=str(data.get("brand_name","")).strip()
                if not name or len(name)>100: raise APIError(400,"Brand name is required (maximum 100 characters).")
                with database_transaction() as db:
                    cur=db.execute("UPDATE brands SET brand_name=?,description=?,is_active=? WHERE brand_id=?",
                        (name,str(data.get("description","")).strip() or None,1 if data.get("is_active",True) else 0,bid))
                    if cur.rowcount == 0: raise APIError(404,"Brand not found.")
                return self.send_json(200,{"success":True})
            raise APIError(404,"API endpoint not found.")
        except APIError as e:
            self.send_json(e.status,{"error":e.message})
        except sqlite3.IntegrityError:
            self.send_json(409,{"error":"That name already exists or the record is referenced by another record."})
        except Exception:
            self.send_json(500,{"error":"The update could not be completed."})
    def do_DELETE(self):
        path = urlparse(self.path).path.rstrip("/")

        try:

            # Permanently delete a customer note while retaining an audit event.
            customer_note_delete = re.fullmatch(
                r"/api/admin/customers/([0-9]+)/notes/([0-9]+)",
                path
            )
            if customer_note_delete:
                _, staff = self.current_staff()
                if not staff:
                    raise APIError(401, "Authentication required.")
                if "customers.update" not in staff.get("permissions", []):
                    raise APIError(403, "You do not have permission to delete customer notes.")

                customer_id = as_int(customer_note_delete.group(1), "customer_id", 1)
                note_id = as_int(customer_note_delete.group(2), "note_id", 1)

                with database_transaction() as db:
                    db.execute("BEGIN IMMEDIATE")

                    note = db.execute("""
                        SELECT note_id, customer_id
                        FROM customer_notes
                        WHERE note_id=? AND customer_id=?
                    """, (note_id, customer_id)).fetchone()

                    if not note:
                        raise APIError(404, "Customer note not found.")

                    db.execute(
                        "DELETE FROM customer_notes WHERE note_id=? AND customer_id=?",
                        (note_id, customer_id)
                    )

                    db.execute("""
                        INSERT INTO audit_logs (
                            staff_id, action, module, record_id,
                            old_values, ip_address
                        )
                        VALUES (?, ?, ?, ?, ?, ?)
                    """, (
                        staff.get("staff_id"),
                        "customer_note_deleted",
                        "customers",
                        note_id,
                        json.dumps({
                            "customer_id": customer_id,
                            "note_id": note_id
                        }),
                        self.request_ip()[:64]
                    ))

                return self.send_json(200, {
                    "success": True,
                    "customer_id": customer_id,
                    "note_id": note_id
                })

            match = re.fullmatch(
                r"/api/admin/catalog/products/([0-9]+)/images/([0-9]+)",
                path
            )

            if not match:
                raise APIError(404, "API endpoint not found.")

            self.require_admin()

            product_id = as_int(match.group(1), "product_id", 1)
            image_id = as_int(match.group(2), "image_id", 1)

            image_path = None
            was_primary = False

            with database_transaction() as db:
                image = db.execute(
                    """SELECT image_path, is_primary
                       FROM product_images
                       WHERE image_id=? AND product_id=?""",
                    (image_id, product_id)
                ).fetchone()

                if not image:
                    raise APIError(404, "Product image not found.")

                image_path = image["image_path"]
                was_primary = bool(image["is_primary"])

                db.execute(
                    "DELETE FROM product_images WHERE image_id=? AND product_id=?",
                    (image_id, product_id)
                )

                if was_primary:
                    next_image = db.execute(
                        """SELECT image_id
                           FROM product_images
                           WHERE product_id=?
                           ORDER BY display_order, image_id
                           LIMIT 1""",
                        (product_id,)
                    ).fetchone()

                    if next_image:
                        db.execute(
                            "UPDATE product_images SET is_primary=1 WHERE image_id=?",
                            (next_image["image_id"],)
                        )

            # Delete the physical file only if it has the application's
            # expected generated filename and is inside the product image folder.
            file_match = re.fullmatch(
                r"/?media/products/([0-9a-f]{32}\.(?:jpg|png|webp))",
                str(image_path or "")
            )

            if file_match:
                root = PRODUCT_IMAGE_DIR.resolve()
                target = (root / file_match.group(1)).resolve()

                try:
                    target.relative_to(root)

                    if target.is_file():
                        target.unlink()

                except (OSError, ValueError):
                    pass

            return self.send_json(200, {
                "success": True,
                "product_id": product_id,
                "image_id": image_id
            })

        except APIError as e:
            self.send_json(e.status, {"error": e.message})

        except sqlite3.IntegrityError:
            self.send_json(409, {
                "error": "The image could not be deleted because it is still referenced."
            })

        except sqlite3.Error:
            self.send_json(500, {"error": "A database error occurred."})

        except Exception:
            self.send_json(500, {"error": "The image could not be deleted."})
    def log_message(self, fmt, *args):
        print("%s - %s" % (self.address_string(), fmt % args))


def main():
    try:
        result = check_database()
    except Exception as e:
        print("Cannot start API:", e, file=sys.stderr)
        return 1
    if not result["success"]:
        print("Cannot start API: database checks failed. Run py backend\\migrate_auth.py.", file=sys.stderr)
        return 1
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print("Gize Electronics API is running.")
    print(f"Address: http://{HOST}:{PORT}")
    print("Admin login endpoint: POST /api/admin/login")
    print("Press Ctrl+C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping Gize Electronics API...")
    finally:
        server.server_close()
    return 0

if __name__ == "__main__":
    raise SystemExit(main())







