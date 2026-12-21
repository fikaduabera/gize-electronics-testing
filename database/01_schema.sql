-- Gize Electronics database schema
-- Version: 1.0
-- Target: SQLite 3.35+
-- All monetary amounts are stored as integer ETB minor units (1 ETB = 100 units).
-- Enable foreign keys on EVERY application connection:
-- PRAGMA foreign_keys = ON;

PRAGMA foreign_keys = ON;

BEGIN TRANSACTION;

-- 1. STAFF AND SECURITY (5)

CREATE TABLE staff (
    staff_id INTEGER PRIMARY KEY,
    first_name TEXT NOT NULL,
    last_name TEXT NOT NULL,
    username TEXT NOT NULL COLLATE NOCASE UNIQUE,
    password_hash TEXT NOT NULL,
    phone TEXT,
    email TEXT,
    account_status TEXT NOT NULL DEFAULT 'active'
        CHECK (account_status IN ('active','inactive','locked')),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    last_login TEXT
);

CREATE TABLE roles (
    role_id INTEGER PRIMARY KEY,
    role_name TEXT NOT NULL UNIQUE,
    description TEXT,
    is_system_role INTEGER NOT NULL DEFAULT 1 CHECK (is_system_role IN (0,1)),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);

CREATE TABLE permissions (
    permission_id INTEGER PRIMARY KEY,
    permission_code TEXT NOT NULL UNIQUE,
    permission_name TEXT NOT NULL,
    module TEXT NOT NULL,
    description TEXT
);

CREATE TABLE staff_roles (
    staff_role_id INTEGER PRIMARY KEY,
    staff_id INTEGER NOT NULL REFERENCES staff(staff_id) ON DELETE RESTRICT,
    role_id INTEGER NOT NULL REFERENCES roles(role_id) ON DELETE RESTRICT,
    assigned_by INTEGER REFERENCES staff(staff_id) ON DELETE SET NULL,
    assigned_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    revoked_at TEXT,
    CHECK (revoked_at IS NULL OR revoked_at >= assigned_at)
);

CREATE TABLE role_permissions (
    role_permission_id INTEGER PRIMARY KEY,
    role_id INTEGER NOT NULL REFERENCES roles(role_id) ON DELETE RESTRICT,
    permission_id INTEGER NOT NULL REFERENCES permissions(permission_id) ON DELETE RESTRICT,
    granted_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    UNIQUE (role_id, permission_id)
);

CREATE UNIQUE INDEX ux_staff_roles_active
ON staff_roles(staff_id, role_id) WHERE revoked_at IS NULL;

-- 2. CUSTOMERS AND ADDRESSES (3)

CREATE TABLE customers (
    customer_id INTEGER PRIMARY KEY,
    first_name TEXT NOT NULL,
    last_name TEXT,
    phone TEXT NOT NULL,
    email TEXT,
    preferred_language TEXT NOT NULL DEFAULT 'en' CHECK (preferred_language IN ('en','am')),
    customer_status TEXT NOT NULL DEFAULT 'active'
        CHECK (customer_status IN ('active','inactive')),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);

CREATE INDEX ix_customers_phone ON customers(phone);

CREATE TABLE customer_addresses (
    address_id INTEGER PRIMARY KEY,
    customer_id INTEGER NOT NULL REFERENCES customers(customer_id) ON DELETE RESTRICT,
    region TEXT NOT NULL,
    zone TEXT,
    town_city TEXT NOT NULL,
    woreda TEXT,
    kebele TEXT,
    detailed_location TEXT NOT NULL,
    address_label TEXT,
    is_default INTEGER NOT NULL DEFAULT 0 CHECK (is_default IN (0,1)),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);

CREATE UNIQUE INDEX ux_customer_default_address
ON customer_addresses(customer_id) WHERE is_default = 1;

CREATE TABLE customer_notes (
    note_id INTEGER PRIMARY KEY,
    customer_id INTEGER NOT NULL REFERENCES customers(customer_id) ON DELETE RESTRICT,
    staff_id INTEGER REFERENCES staff(staff_id) ON DELETE SET NULL,
    note_text TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);

-- 3. PRODUCTS AND CATEGORIES (6)

CREATE TABLE categories (
    category_id INTEGER PRIMARY KEY,
    parent_category_id INTEGER REFERENCES categories(category_id) ON DELETE RESTRICT,
    name_en TEXT NOT NULL,
    name_am TEXT,
    description_en TEXT,
    description_am TEXT,
    image_path TEXT,
    display_order INTEGER NOT NULL DEFAULT 0,
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0,1)),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    CHECK (parent_category_id IS NULL OR parent_category_id <> category_id)
);

CREATE TABLE brands (
    brand_id INTEGER PRIMARY KEY,
    brand_name TEXT NOT NULL UNIQUE COLLATE NOCASE,
    logo_path TEXT,
    description TEXT,
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0,1)),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);

CREATE TABLE products (
    product_id INTEGER PRIMARY KEY,
    sku TEXT NOT NULL UNIQUE COLLATE NOCASE,
    category_id INTEGER NOT NULL REFERENCES categories(category_id) ON DELETE RESTRICT,
    brand_id INTEGER REFERENCES brands(brand_id) ON DELETE RESTRICT,
    product_name_en TEXT NOT NULL,
    product_name_am TEXT,
    model_number TEXT,
    description_en TEXT,
    description_am TEXT,
    purchase_cost INTEGER CHECK (purchase_cost IS NULL OR purchase_cost >= 0),
    selling_price INTEGER NOT NULL CHECK (selling_price > 0),
    warranty_months INTEGER NOT NULL DEFAULT 0 CHECK (warranty_months >= 0),
    is_featured INTEGER NOT NULL DEFAULT 0 CHECK (is_featured IN (0,1)),
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0,1)),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);

CREATE INDEX ix_products_category ON products(category_id);
CREATE INDEX ix_products_brand ON products(brand_id);
CREATE INDEX ix_products_name ON products(product_name_en);
CREATE INDEX ix_products_model ON products(model_number);

CREATE TABLE product_images (
    image_id INTEGER PRIMARY KEY,
    product_id INTEGER NOT NULL REFERENCES products(product_id) ON DELETE RESTRICT,
    image_path TEXT NOT NULL,
    is_primary INTEGER NOT NULL DEFAULT 0 CHECK (is_primary IN (0,1)),
    display_order INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);

CREATE UNIQUE INDEX ux_product_primary_image
ON product_images(product_id) WHERE is_primary = 1;

CREATE INDEX ix_product_images_product ON product_images(product_id);

CREATE TABLE specification_definitions (
    specification_id INTEGER PRIMARY KEY,
    category_id INTEGER NOT NULL REFERENCES categories(category_id) ON DELETE RESTRICT,
    specification_name_en TEXT NOT NULL,
    specification_name_am TEXT,
    data_type TEXT NOT NULL CHECK (data_type IN ('text','number','boolean','date')),
    unit TEXT,
    is_required INTEGER NOT NULL DEFAULT 0 CHECK (is_required IN (0,1)),
    display_order INTEGER NOT NULL DEFAULT 0,
    UNIQUE(category_id, specification_name_en)
);

CREATE TABLE product_specifications (
    product_specification_id INTEGER PRIMARY KEY,
    product_id INTEGER NOT NULL REFERENCES products(product_id) ON DELETE RESTRICT,
    specification_id INTEGER NOT NULL REFERENCES specification_definitions(specification_id) ON DELETE RESTRICT,
    specification_value TEXT NOT NULL,
    UNIQUE(product_id, specification_id)
);

-- 4. INVENTORY (5)

CREATE TABLE inventory (
    inventory_id INTEGER PRIMARY KEY,
    product_id INTEGER NOT NULL UNIQUE REFERENCES products(product_id) ON DELETE RESTRICT,
    quantity_on_hand INTEGER NOT NULL DEFAULT 0 CHECK (quantity_on_hand >= 0),
    quantity_reserved INTEGER NOT NULL DEFAULT 0 CHECK (quantity_reserved >= 0),
    minimum_stock INTEGER NOT NULL DEFAULT 0 CHECK (minimum_stock >= 0),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    CHECK (quantity_reserved <= quantity_on_hand)
);

CREATE TABLE stock_adjustment_reasons (
    reason_id INTEGER PRIMARY KEY,
    reason_name TEXT NOT NULL UNIQUE,
    description TEXT,
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0,1))
);

CREATE TABLE stock_movements (
    movement_id INTEGER PRIMARY KEY,
    product_id INTEGER NOT NULL REFERENCES products(product_id) ON DELETE RESTRICT,
    order_item_id INTEGER REFERENCES order_items(order_item_id) ON DELETE RESTRICT,
    staff_id INTEGER REFERENCES staff(staff_id) ON DELETE SET NULL,
    reason_id INTEGER REFERENCES stock_adjustment_reasons(reason_id) ON DELETE RESTRICT,
    movement_type TEXT NOT NULL CHECK (movement_type IN ('addition','deduction','correction','return')),
    quantity_changed INTEGER NOT NULL CHECK (quantity_changed <> 0),
    previous_quantity INTEGER NOT NULL CHECK (previous_quantity >= 0),
    new_quantity INTEGER NOT NULL CHECK (new_quantity >= 0),
    reason_notes TEXT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);

CREATE INDEX ix_stock_movements_product_date ON stock_movements(product_id, created_at);

CREATE TABLE stock_reservations (
    reservation_id INTEGER PRIMARY KEY,
    order_item_id INTEGER NOT NULL UNIQUE REFERENCES order_items(order_item_id) ON DELETE RESTRICT,
    reserved_quantity INTEGER NOT NULL CHECK (reserved_quantity > 0),
    reservation_status TEXT NOT NULL DEFAULT 'active'
        CHECK (reservation_status IN ('active','released','fulfilled')),
    reserved_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    released_at TEXT
);

CREATE TABLE inventory_alerts (
    alert_id INTEGER PRIMARY KEY,
    product_id INTEGER NOT NULL REFERENCES products(product_id) ON DELETE RESTRICT,
    alert_type TEXT NOT NULL CHECK (alert_type IN ('low_stock','out_of_stock')),
    message TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    is_resolved INTEGER NOT NULL DEFAULT 0 CHECK (is_resolved IN (0,1)),
    resolved_at TEXT
);

CREATE UNIQUE INDEX ux_inventory_unresolved_alert
ON inventory_alerts(product_id, alert_type) WHERE is_resolved = 0;

-- 5. WEBSITE SESSIONS (1)

CREATE TABLE website_sessions (
    session_id INTEGER PRIMARY KEY,
    session_reference TEXT NOT NULL UNIQUE,
    first_seen_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,
    landing_page TEXT,
    referrer TEXT,
    device_category TEXT CHECK (device_category IS NULL OR device_category IN ('desktop','tablet','mobile','unknown')),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    CHECK (last_seen_at >= first_seen_at)
);

CREATE INDEX ix_sessions_last_seen ON website_sessions(last_seen_at);

-- 6. SHOPPING CARTS (2)

CREATE TABLE shopping_carts (
    cart_id INTEGER PRIMARY KEY,
    session_id INTEGER REFERENCES website_sessions(session_id) ON DELETE SET NULL,
    customer_id INTEGER REFERENCES customers(customer_id) ON DELETE RESTRICT,
    session_token_hash TEXT UNIQUE,
    cart_status TEXT NOT NULL DEFAULT 'active'
        CHECK (cart_status IN ('active','converted','abandoned')),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);

CREATE TABLE cart_items (
    cart_item_id INTEGER PRIMARY KEY,
    cart_id INTEGER NOT NULL REFERENCES shopping_carts(cart_id) ON DELETE CASCADE,
    product_id INTEGER NOT NULL REFERENCES products(product_id) ON DELETE RESTRICT,
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    added_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    UNIQUE(cart_id, product_id)
);

-- 7. DELIVERY AREAS (1)

CREATE TABLE delivery_areas (
    area_id INTEGER PRIMARY KEY,
    region TEXT NOT NULL,
    zone TEXT,
    town_city TEXT NOT NULL,
    woreda TEXT,
    is_serviceable INTEGER NOT NULL DEFAULT 1 CHECK (is_serviceable IN (0,1)),
    delivery_fee INTEGER NOT NULL DEFAULT 0 CHECK (delivery_fee >= 0),
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0,1)),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    UNIQUE(region, zone, town_city, woreda)
);

-- 8. PROMOTIONS (2)

CREATE TABLE promotions (
    promotion_id INTEGER PRIMARY KEY,
    promotion_name TEXT NOT NULL,
    description TEXT,
    discount_type TEXT NOT NULL CHECK (discount_type IN ('percentage','fixed')),
    discount_value INTEGER NOT NULL CHECK (discount_value > 0),
    start_date TEXT NOT NULL,
    end_date TEXT NOT NULL,
    is_active INTEGER NOT NULL DEFAULT 0 CHECK (is_active IN (0,1)),
    created_by INTEGER NOT NULL REFERENCES staff(staff_id) ON DELETE RESTRICT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    CHECK (end_date > start_date),
    CHECK (discount_type <> 'percentage' OR discount_value <= 10000)
);

CREATE TABLE promotion_products (
    promotion_product_id INTEGER PRIMARY KEY,
    promotion_id INTEGER NOT NULL REFERENCES promotions(promotion_id) ON DELETE RESTRICT,
    product_id INTEGER NOT NULL REFERENCES products(product_id) ON DELETE RESTRICT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    UNIQUE(promotion_id, product_id)
);

-- 9. ORDERS AND ORDER ITEMS (5)

CREATE TABLE orders (
    order_id INTEGER PRIMARY KEY,
    order_reference TEXT NOT NULL UNIQUE,
    customer_id INTEGER NOT NULL REFERENCES customers(customer_id) ON DELETE RESTRICT,
    address_id INTEGER REFERENCES customer_addresses(address_id) ON DELETE SET NULL,
    cart_id INTEGER UNIQUE REFERENCES shopping_carts(cart_id) ON DELETE RESTRICT,
    delivery_area_id INTEGER REFERENCES delivery_areas(area_id) ON DELETE RESTRICT,
    order_status TEXT NOT NULL DEFAULT 'pending'
        CHECK (order_status IN ('pending','confirmed','processing','ready_for_pickup','out_for_delivery','completed','cancelled')),
    fulfilment_method TEXT NOT NULL CHECK (fulfilment_method IN ('delivery','pickup')),
    subtotal INTEGER NOT NULL CHECK (subtotal >= 0),
    discount_total INTEGER NOT NULL DEFAULT 0 CHECK (discount_total >= 0),
    delivery_fee INTEGER NOT NULL DEFAULT 0 CHECK (delivery_fee >= 0),
    grand_total INTEGER NOT NULL CHECK (grand_total >= 0),
    customer_name_snapshot TEXT NOT NULL,
    customer_phone_snapshot TEXT NOT NULL,
    delivery_region_snapshot TEXT,
    delivery_zone_snapshot TEXT,
    delivery_town_snapshot TEXT,
    delivery_woreda_snapshot TEXT,
    delivery_kebele_snapshot TEXT,
    delivery_address_snapshot TEXT,
    delivery_instructions TEXT,
    customer_language TEXT NOT NULL DEFAULT 'en' CHECK (customer_language IN ('en','am')),
    customer_notes TEXT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    CHECK (grand_total = subtotal - discount_total + delivery_fee),
    CHECK (discount_total <= subtotal),
    CHECK (
        (fulfilment_method = 'pickup' AND delivery_area_id IS NULL AND delivery_fee = 0)
        OR
        (fulfilment_method = 'delivery' AND delivery_area_id IS NOT NULL
         AND delivery_region_snapshot IS NOT NULL
         AND delivery_town_snapshot IS NOT NULL
         AND delivery_address_snapshot IS NOT NULL)
    )
);

CREATE INDEX ix_orders_customer_date ON orders(customer_id, created_at);
CREATE INDEX ix_orders_status_date ON orders(order_status, created_at);

CREATE TABLE order_items (
    order_item_id INTEGER PRIMARY KEY,
    order_id INTEGER NOT NULL REFERENCES orders(order_id) ON DELETE RESTRICT,
    product_id INTEGER NOT NULL REFERENCES products(product_id) ON DELETE RESTRICT,
    promotion_id INTEGER REFERENCES promotions(promotion_id) ON DELETE SET NULL,
    product_name_snapshot TEXT NOT NULL,
    model_snapshot TEXT,
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    unit_price INTEGER NOT NULL CHECK (unit_price > 0),
    discount_amount INTEGER NOT NULL DEFAULT 0 CHECK (discount_amount >= 0),
    line_total INTEGER NOT NULL CHECK (line_total >= 0),
    CHECK (discount_amount <= unit_price * quantity),
    CHECK (line_total = (unit_price * quantity) - discount_amount)
);

CREATE INDEX ix_order_items_order ON order_items(order_id);
CREATE INDEX ix_order_items_product ON order_items(product_id);

CREATE TABLE order_status_history (
    history_id INTEGER PRIMARY KEY,
    order_id INTEGER NOT NULL REFERENCES orders(order_id) ON DELETE RESTRICT,
    staff_id INTEGER REFERENCES staff(staff_id) ON DELETE SET NULL,
    previous_status TEXT,
    new_status TEXT NOT NULL,
    change_reason TEXT,
    changed_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);

-- 10. STOCK RESERVATIONS / MOVEMENTS DEPEND ON ORDER ITEMS
-- stock_reservations and stock_movements were created above; their FKs resolve
-- when order_items exists in SQLite.

-- 11. PAYMENTS AND REFUNDS (3)

CREATE TABLE payments (
    payment_id INTEGER PRIMARY KEY,
    order_id INTEGER NOT NULL REFERENCES orders(order_id) ON DELETE RESTRICT,
    amount INTEGER NOT NULL CHECK (amount > 0),
    payment_method TEXT NOT NULL CHECK (payment_method IN ('bank_transfer','mobile_banking','cash','other')),
    transaction_reference TEXT,
    payment_status TEXT NOT NULL DEFAULT 'pending'
        CHECK (payment_status IN ('pending','verified','rejected')),
    payment_date TEXT,
    verified_by INTEGER REFERENCES staff(staff_id) ON DELETE SET NULL,
    verified_at TEXT,
    verification_notes TEXT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    CHECK (
        (payment_status = 'verified' AND verified_at IS NOT NULL)
        OR payment_status <> 'verified'
    )
);

CREATE INDEX ix_payments_order ON payments(order_id);

CREATE TABLE payment_verification_history (
    verification_id INTEGER PRIMARY KEY,
    payment_id INTEGER NOT NULL REFERENCES payments(payment_id) ON DELETE RESTRICT,
    staff_id INTEGER REFERENCES staff(staff_id) ON DELETE SET NULL,
    previous_status TEXT,
    new_status TEXT NOT NULL CHECK (new_status IN ('pending','verified','rejected')),
    notes TEXT,
    changed_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);

CREATE TABLE refunds (
    refund_id INTEGER PRIMARY KEY,
    payment_id INTEGER NOT NULL REFERENCES payments(payment_id) ON DELETE RESTRICT,
    refund_amount INTEGER NOT NULL CHECK (refund_amount > 0),
    refund_reason TEXT NOT NULL,
    refund_status TEXT NOT NULL DEFAULT 'requested'
        CHECK (refund_status IN ('requested','approved','completed','rejected')),
    requested_by INTEGER REFERENCES staff(staff_id) ON DELETE SET NULL,
    approved_by INTEGER REFERENCES staff(staff_id) ON DELETE SET NULL,
    processed_at TEXT,
    transaction_reference TEXT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    CHECK (refund_status <> 'completed' OR processed_at IS NOT NULL),
    CHECK (approved_by IS NULL OR requested_by IS NULL OR approved_by <> requested_by)
);

-- 12. DELIVERY RECORDS AND HISTORY (2)

CREATE TABLE deliveries (
    delivery_id INTEGER PRIMARY KEY,
    order_id INTEGER NOT NULL UNIQUE REFERENCES orders(order_id) ON DELETE RESTRICT,
    delivery_status TEXT NOT NULL DEFAULT 'pending'
        CHECK (delivery_status IN ('pending','preparing','out_for_delivery','delivered','failed','returned','cancelled')),
    dispatched_at TEXT,
    delivered_at TEXT,
    delivery_notes TEXT,
    updated_by INTEGER REFERENCES staff(staff_id) ON DELETE SET NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);

CREATE TABLE delivery_status_history (
    delivery_history_id INTEGER PRIMARY KEY,
    delivery_id INTEGER NOT NULL REFERENCES deliveries(delivery_id) ON DELETE RESTRICT,
    staff_id INTEGER REFERENCES staff(staff_id) ON DELETE SET NULL,
    previous_status TEXT,
    new_status TEXT NOT NULL,
    notes TEXT,
    changed_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);

-- 13. REVIEWS AND MODERATION (2)

CREATE TABLE product_reviews (
    review_id INTEGER PRIMARY KEY,
    product_id INTEGER NOT NULL REFERENCES products(product_id) ON DELETE RESTRICT,
    order_item_id INTEGER NOT NULL UNIQUE REFERENCES order_items(order_item_id) ON DELETE RESTRICT,
    customer_id INTEGER NOT NULL REFERENCES customers(customer_id) ON DELETE RESTRICT,
    rating INTEGER NOT NULL CHECK (rating BETWEEN 1 AND 5),
    review_title TEXT,
    review_text TEXT,
    review_status TEXT NOT NULL DEFAULT 'pending'
        CHECK (review_status IN ('pending','approved','rejected','hidden')),
    moderated_by INTEGER REFERENCES staff(staff_id) ON DELETE SET NULL,
    moderated_at TEXT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);

CREATE INDEX ix_reviews_product_status ON product_reviews(product_id, review_status);

CREATE TABLE review_moderation_history (
    moderation_id INTEGER PRIMARY KEY,
    review_id INTEGER NOT NULL REFERENCES product_reviews(review_id) ON DELETE RESTRICT,
    staff_id INTEGER REFERENCES staff(staff_id) ON DELETE SET NULL,
    previous_status TEXT,
    new_status TEXT NOT NULL,
    reason TEXT,
    changed_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);

-- 14. WEBSITE CONTENT AND SETTINGS (3)

CREATE TABLE website_pages (
    page_id INTEGER PRIMARY KEY,
    page_key TEXT NOT NULL UNIQUE,
    title_en TEXT NOT NULL,
    title_am TEXT,
    content_en TEXT,
    content_am TEXT,
    page_status TEXT NOT NULL DEFAULT 'draft'
        CHECK (page_status IN ('draft','published','archived')),
    updated_by INTEGER REFERENCES staff(staff_id) ON DELETE SET NULL,
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);

CREATE TABLE website_settings (
    setting_id INTEGER PRIMARY KEY,
    setting_key TEXT NOT NULL UNIQUE,
    setting_value TEXT,
    updated_by INTEGER REFERENCES staff(staff_id) ON DELETE SET NULL,
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);

CREATE TABLE website_content_history (
    content_history_id INTEGER PRIMARY KEY,
    page_id INTEGER NOT NULL REFERENCES website_pages(page_id) ON DELETE RESTRICT,
    staff_id INTEGER REFERENCES staff(staff_id) ON DELETE SET NULL,
    old_content TEXT,
    new_content TEXT NOT NULL,
    revision_number INTEGER NOT NULL CHECK (revision_number > 0),
    changed_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    UNIQUE(page_id, revision_number)
);

-- 15. NOTIFICATIONS (2)

CREATE TABLE notifications (
    notification_id INTEGER PRIMARY KEY,
    notification_type TEXT NOT NULL,
    title TEXT NOT NULL,
    message TEXT NOT NULL,
    related_record_id INTEGER,
    related_module TEXT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);

CREATE TABLE staff_notifications (
    staff_notification_id INTEGER PRIMARY KEY,
    notification_id INTEGER NOT NULL REFERENCES notifications(notification_id) ON DELETE RESTRICT,
    staff_id INTEGER NOT NULL REFERENCES staff(staff_id) ON DELETE RESTRICT,
    is_read INTEGER NOT NULL DEFAULT 0 CHECK (is_read IN (0,1)),
    read_at TEXT,
    UNIQUE(notification_id, staff_id),
    CHECK ((is_read = 0 AND read_at IS NULL) OR (is_read = 1 AND read_at IS NOT NULL))
);

-- 16. AUDIT LOGS (1)

CREATE TABLE audit_logs (
    audit_id INTEGER PRIMARY KEY,
    staff_id INTEGER REFERENCES staff(staff_id) ON DELETE SET NULL,
    action TEXT NOT NULL,
    module TEXT NOT NULL,
    record_id INTEGER,
    old_values TEXT,
    new_values TEXT,
    ip_address TEXT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);

CREATE INDEX ix_audit_module_date ON audit_logs(module, created_at);
CREATE INDEX ix_audit_staff_date ON audit_logs(staff_id, created_at);

-- 17. BACKUP AND RECOVERY (2)

CREATE TABLE backup_records (
    backup_id INTEGER PRIMARY KEY,
    backup_name TEXT NOT NULL,
    storage_location TEXT NOT NULL,
    backup_type TEXT NOT NULL CHECK (backup_type IN ('automatic','manual')),
    backup_status TEXT NOT NULL CHECK (backup_status IN ('pending','running','completed','failed')),
    file_size INTEGER CHECK (file_size IS NULL OR file_size >= 0),
    created_by INTEGER REFERENCES staff(staff_id) ON DELETE SET NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    verification_status TEXT NOT NULL DEFAULT 'not_verified'
        CHECK (verification_status IN ('not_verified','verified','failed_verification')),
    includes_media INTEGER NOT NULL DEFAULT 0 CHECK (includes_media IN (0,1))
);

CREATE TABLE backup_restore_history (
    restore_id INTEGER PRIMARY KEY,
    backup_id INTEGER NOT NULL REFERENCES backup_records(backup_id) ON DELETE RESTRICT,
    staff_id INTEGER NOT NULL REFERENCES staff(staff_id) ON DELETE RESTRICT,
    restore_status TEXT NOT NULL CHECK (restore_status IN ('pending','running','completed','failed')),
    restore_notes TEXT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);

-- 18. ANALYTICS (2)

CREATE TABLE search_logs (
    search_id INTEGER PRIMARY KEY,
    session_id INTEGER REFERENCES website_sessions(session_id) ON DELETE SET NULL,
    search_term TEXT NOT NULL,
    results_count INTEGER NOT NULL CHECK (results_count >= 0),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);

CREATE INDEX ix_search_logs_term_date ON search_logs(search_term, created_at);

CREATE TABLE product_activity (
    activity_id INTEGER PRIMARY KEY,
    product_id INTEGER NOT NULL REFERENCES products(product_id) ON DELETE RESTRICT,
    session_id INTEGER REFERENCES website_sessions(session_id) ON DELETE SET NULL,
    activity_type TEXT NOT NULL CHECK (activity_type IN ('view','compare','cart_addition')),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);

CREATE INDEX ix_product_activity_product_date ON product_activity(product_id, created_at);
CREATE INDEX ix_product_activity_type_date ON product_activity(activity_type, created_at);

-- Trigger: enforce maximum five images per product.
CREATE TRIGGER trg_product_images_max_five
BEFORE INSERT ON product_images
WHEN (SELECT COUNT(*) FROM product_images WHERE product_id = NEW.product_id) >= 5
BEGIN
    SELECT RAISE(ABORT, 'A product may have at most five images.');
END;

-- Trigger: enforce maximum five images when changing an image's product.
CREATE TRIGGER trg_product_images_max_five_update
BEFORE UPDATE OF product_id ON product_images
WHEN NEW.product_id <> OLD.product_id
 AND (SELECT COUNT(*) FROM product_images WHERE product_id = NEW.product_id) >= 5
BEGIN
    SELECT RAISE(ABORT, 'A product may have at most five images.');
END;

-- Trigger: keep audit log records append-only at database level.
CREATE TRIGGER trg_audit_logs_no_update
BEFORE UPDATE ON audit_logs
BEGIN
    SELECT RAISE(ABORT, 'Audit log records cannot be updated.');
END;

CREATE TRIGGER trg_audit_logs_no_delete
BEFORE DELETE ON audit_logs
BEGIN
    SELECT RAISE(ABORT, 'Audit log records cannot be deleted.');
END;


-- Staff authentication sessions.
CREATE TABLE staff_sessions (
    session_id INTEGER PRIMARY KEY,
    staff_id INTEGER NOT NULL REFERENCES staff(staff_id) ON DELETE CASCADE,
    token_hash TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,
    revoked_at TEXT,
    user_agent TEXT,
    ip_address TEXT,
    CHECK (expires_at > created_at)
);

CREATE INDEX ix_staff_sessions_staff
ON staff_sessions(staff_id, expires_at);

CREATE INDEX ix_staff_sessions_expiry
ON staff_sessions(expires_at);

COMMIT;

-- Expected table count: 46.
-- Note: cross-table business rules (order ownership for reviews, refund ceiling,
-- order/delivery status synchronization, stock reservation transactions,
-- promotion overlap and role authorization) must also be enforced in backend
-- transactions and automated tests.
