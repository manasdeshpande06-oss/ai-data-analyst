-- ============================================
-- AI DATA ANALYST - E-COMMERCE DATABASE
-- PostgreSQL 18
-- ============================================

DROP TABLE IF EXISTS reviews, returns, shipments, payments,
order_items, orders, discounts, products, categories,
sellers, customers CASCADE;

-- 1. Customers
CREATE TABLE customers (
    customer_id SERIAL PRIMARY KEY,
    first_name VARCHAR(50) NOT NULL,
    last_name VARCHAR(50) NOT NULL,
    email VARCHAR(120) UNIQUE NOT NULL,
    city VARCHAR(80),
    state VARCHAR(80),
    country VARCHAR(80) DEFAULT 'India',
    signup_date DATE NOT NULL
);

-- 2. Sellers
CREATE TABLE sellers (
    seller_id SERIAL PRIMARY KEY,
    seller_name VARCHAR(120) NOT NULL,
    city VARCHAR(80),
    state VARCHAR(80),
    rating DECIMAL(3,2),
    joined_date DATE
);

-- 3. Categories
CREATE TABLE categories (
    category_id SERIAL PRIMARY KEY,
    category_name VARCHAR(100) NOT NULL,
    description TEXT
);

-- 4. Products
CREATE TABLE products (
    product_id SERIAL PRIMARY KEY,
    product_name VARCHAR(150) NOT NULL,
    category_id INT NOT NULL REFERENCES categories(category_id),
    seller_id INT NOT NULL REFERENCES sellers(seller_id),
    price DECIMAL(12,2) NOT NULL,
    cost_price DECIMAL(12,2) NOT NULL,
    stock_quantity INT DEFAULT 0,
    created_date DATE
);

-- 5. Discounts
CREATE TABLE discounts (
    discount_id SERIAL PRIMARY KEY,
    product_id INT NOT NULL REFERENCES products(product_id),
    discount_percentage DECIMAL(5,2) NOT NULL,
    start_date DATE NOT NULL,
    end_date DATE NOT NULL
);

-- 6. Orders
CREATE TABLE orders (
    order_id SERIAL PRIMARY KEY,
    customer_id INT NOT NULL REFERENCES customers(customer_id),
    order_date TIMESTAMP NOT NULL,
    status VARCHAR(30) NOT NULL,
    shipping_city VARCHAR(80),
    shipping_state VARCHAR(80)
);

-- 7. Order Items
CREATE TABLE order_items (
    order_item_id SERIAL PRIMARY KEY,
    order_id INT NOT NULL REFERENCES orders(order_id),
    product_id INT NOT NULL REFERENCES products(product_id),
    quantity INT NOT NULL,
    unit_price DECIMAL(12,2) NOT NULL,
    discount_amount DECIMAL(12,2) DEFAULT 0
);

-- 8. Payments
CREATE TABLE payments (
    payment_id SERIAL PRIMARY KEY,
    order_id INT NOT NULL REFERENCES orders(order_id),
    payment_date TIMESTAMP NOT NULL,
    payment_method VARCHAR(40),
    amount DECIMAL(12,2) NOT NULL,
    payment_status VARCHAR(30)
);

-- 9. Shipments
CREATE TABLE shipments (
    shipment_id SERIAL PRIMARY KEY,
    order_id INT NOT NULL REFERENCES orders(order_id),
    shipped_date DATE,
    delivered_date DATE,
    courier VARCHAR(80),
    shipping_cost DECIMAL(10,2),
    delivery_status VARCHAR(30)
);

-- 10. Returns
CREATE TABLE returns (
    return_id SERIAL PRIMARY KEY,
    order_id INT NOT NULL REFERENCES orders(order_id),
    product_id INT NOT NULL REFERENCES products(product_id),
    return_date DATE,
    reason VARCHAR(150),
    refund_amount DECIMAL(12,2),
    return_status VARCHAR(30)
);

-- 11. Reviews
CREATE TABLE reviews (
    review_id SERIAL PRIMARY KEY,
    customer_id INT NOT NULL REFERENCES customers(customer_id),
    product_id INT NOT NULL REFERENCES products(product_id),
    rating INT CHECK (rating BETWEEN 1 AND 5),
    review_text TEXT,
    review_date DATE
);