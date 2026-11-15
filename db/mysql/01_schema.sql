-- ============================================================
-- 电商智能客服示例库：核心业务表
-- MySQL 8.0 / utf8mb4
-- ============================================================
SET NAMES utf8mb4;

CREATE TABLE IF NOT EXISTS customers (
    customer_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '客户ID',
    name VARCHAR(64) NOT NULL COMMENT '客户姓名',
    phone VARCHAR(32) NOT NULL COMMENT '手机号',
    email VARCHAR(128) DEFAULT NULL COMMENT '邮箱',
    member_level VARCHAR(32) NOT NULL DEFAULT '普通会员' COMMENT '会员等级',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    PRIMARY KEY (customer_id),
    UNIQUE KEY uq_customers_phone (phone)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='客户';

CREATE TABLE IF NOT EXISTS products (
    product_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '商品ID',
    sku VARCHAR(32) NOT NULL COMMENT 'SKU',
    name VARCHAR(128) NOT NULL COMMENT '商品名称',
    category VARCHAR(64) NOT NULL COMMENT '品类',
    price DECIMAL(10, 2) NOT NULL COMMENT '售价',
    description TEXT COMMENT '商品描述',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    PRIMARY KEY (product_id),
    UNIQUE KEY uq_products_sku (sku),
    KEY idx_products_category (category)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='商品';

CREATE TABLE IF NOT EXISTS orders (
    order_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '订单ID',
    order_no VARCHAR(32) NOT NULL COMMENT '订单号',
    customer_id BIGINT UNSIGNED NOT NULL COMMENT '客户ID',
    status VARCHAR(32) NOT NULL COMMENT '订单状态',
    total_amount DECIMAL(10, 2) NOT NULL COMMENT '订单金额',
    payment_method VARCHAR(32) DEFAULT NULL COMMENT '支付方式',
    shipping_address VARCHAR(255) DEFAULT NULL COMMENT '收货地址',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '下单时间',
    paid_at DATETIME DEFAULT NULL COMMENT '支付时间',
    shipped_at DATETIME DEFAULT NULL COMMENT '发货时间',
    delivered_at DATETIME DEFAULT NULL COMMENT '签收时间',
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
    PRIMARY KEY (order_id),
    UNIQUE KEY uq_orders_order_no (order_no),
    KEY idx_orders_customer_id (customer_id),
    KEY idx_orders_status (status),
    KEY idx_orders_created_at (created_at),
    CONSTRAINT fk_orders_customer FOREIGN KEY (customer_id)
        REFERENCES customers (customer_id) ON DELETE RESTRICT ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='订单';

CREATE TABLE IF NOT EXISTS order_items (
    order_item_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '订单明细ID',
    order_id BIGINT UNSIGNED NOT NULL COMMENT '订单ID',
    product_id BIGINT UNSIGNED NOT NULL COMMENT '商品ID',
    quantity INT UNSIGNED NOT NULL COMMENT '购买数量',
    unit_price DECIMAL(10, 2) NOT NULL COMMENT '成交单价',
    subtotal DECIMAL(10, 2) NOT NULL COMMENT '小计',
    PRIMARY KEY (order_item_id),
    KEY idx_order_items_order_id (order_id),
    KEY idx_order_items_product_id (product_id),
    CONSTRAINT fk_order_items_order FOREIGN KEY (order_id)
        REFERENCES orders (order_id) ON DELETE CASCADE ON UPDATE CASCADE,
    CONSTRAINT fk_order_items_product FOREIGN KEY (product_id)
        REFERENCES products (product_id) ON DELETE RESTRICT ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='订单明细';

CREATE TABLE IF NOT EXISTS shipments (
    shipment_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '物流单ID',
    order_id BIGINT UNSIGNED NOT NULL COMMENT '订单ID',
    carrier VARCHAR(64) NOT NULL COMMENT '承运商',
    tracking_no VARCHAR(64) NOT NULL COMMENT '运单号',
    status VARCHAR(32) NOT NULL COMMENT '物流状态',
    current_location VARCHAR(128) DEFAULT NULL COMMENT '当前位置',
    shipped_at DATETIME DEFAULT NULL COMMENT '发货时间',
    estimated_delivery DATETIME DEFAULT NULL COMMENT '预计送达时间',
    delivered_at DATETIME DEFAULT NULL COMMENT '签收时间',
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
    PRIMARY KEY (shipment_id),
    UNIQUE KEY uq_shipments_tracking_no (tracking_no),
    KEY idx_shipments_order_id (order_id),
    CONSTRAINT fk_shipments_order FOREIGN KEY (order_id)
        REFERENCES orders (order_id) ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='物流单';

CREATE TABLE IF NOT EXISTS shipment_events (
    event_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '轨迹ID',
    shipment_id BIGINT UNSIGNED NOT NULL COMMENT '物流单ID',
    event_time DATETIME NOT NULL COMMENT '发生时间',
    location VARCHAR(128) DEFAULT NULL COMMENT '发生地点',
    description VARCHAR(255) NOT NULL COMMENT '轨迹描述',
    PRIMARY KEY (event_id),
    KEY idx_shipment_events_shipment_time (shipment_id, event_time),
    CONSTRAINT fk_shipment_events_shipment FOREIGN KEY (shipment_id)
        REFERENCES shipments (shipment_id) ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='物流轨迹';

CREATE TABLE IF NOT EXISTS after_sales_tickets (
    ticket_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '售后工单ID',
    ticket_no VARCHAR(32) NOT NULL COMMENT '工单号',
    order_id BIGINT UNSIGNED NOT NULL COMMENT '订单ID',
    type VARCHAR(32) NOT NULL COMMENT '售后类型',
    status VARCHAR(32) NOT NULL COMMENT '工单状态',
    reason VARCHAR(255) DEFAULT NULL COMMENT '售后原因',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    resolved_at DATETIME DEFAULT NULL COMMENT '解决时间',
    PRIMARY KEY (ticket_id),
    UNIQUE KEY uq_after_sales_ticket_no (ticket_no),
    KEY idx_after_sales_order_id (order_id),
    CONSTRAINT fk_after_sales_order FOREIGN KEY (order_id)
        REFERENCES orders (order_id) ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='售后工单';

CREATE TABLE IF NOT EXISTS order_status_history (
    history_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '状态历史ID',
    order_id BIGINT UNSIGNED NOT NULL COMMENT '订单ID',
    status VARCHAR(32) NOT NULL COMMENT '订单状态',
    note VARCHAR(255) DEFAULT NULL COMMENT '状态说明',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '发生时间',
    PRIMARY KEY (history_id),
    KEY idx_order_status_history_order_time (order_id, created_at),
    CONSTRAINT fk_order_status_history_order FOREIGN KEY (order_id)
        REFERENCES orders (order_id) ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='订单状态历史';

