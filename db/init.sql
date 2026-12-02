CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE customers (
    customer_id SERIAL PRIMARY KEY,
    company_name VARCHAR(120) NOT NULL,
    industry VARCHAR(80) NOT NULL,
    region VARCHAR(50) NOT NULL,
    tier VARCHAR(30) NOT NULL,
    created_at TIMESTAMP DEFAULT NOW()
);

CREATE TABLE products (
    product_id SERIAL PRIMARY KEY,
    sku VARCHAR(40) UNIQUE NOT NULL,
    product_name VARCHAR(120) NOT NULL,
    category VARCHAR(60) NOT NULL,
    unit_price NUMERIC(10, 2) NOT NULL,
    description TEXT NOT NULL,
    embedding vector(384)
);

CREATE TABLE orders (
    order_id SERIAL PRIMARY KEY,
    customer_id INT REFERENCES customers(customer_id),
    product_id INT REFERENCES products(product_id),
    quantity INT NOT NULL,
    total_amount NUMERIC(12, 2) NOT NULL,
    order_status VARCHAR(30) NOT NULL,
    order_date DATE NOT NULL
);

INSERT INTO customers (company_name, industry, region, tier) VALUES
('Apex Logistics Ltd', 'Supply Chain', 'South', 'Enterprise'),
('NovaFin Corp', 'FinTech', 'West', 'Enterprise'),
('MedCore Diagnostics', 'Healthcare', 'North', 'Mid-Market'),
('GreenGrid Energy', 'Utilities', 'East', 'Enterprise'),
('RetailPulse India', 'E-Commerce', 'South', 'SMB');

INSERT INTO products (sku, product_name, category, unit_price, description) VALUES
('CLD-101', 'CloudVault Backup Pro', 'Cloud Storage', 1200.00, 'Automated encrypted multi-region cloud disaster recovery and backup suite'),
('SEC-204', 'ZeroTrust Identity Shield', 'Cybersecurity', 2500.00, 'Enterprise SSO, MFA, and continuous threat detection for hybrid teams'),
('ANL-309', 'DataStream BI Connector', 'Analytics', 1800.00, 'Real-time ETL pipeline and warehouse sync for financial reporting'),
('AI-412', 'DocuParse OCR Engine', 'AI Automation', 3200.00, 'Automated invoice extraction and compliance auditing using vision models');

INSERT INTO orders (customer_id, product_id, quantity, total_amount, order_status, order_date) VALUES
(1, 1, 5, 6000.00, 'COMPLETED', '2026-09-15'),
(1, 2, 2, 5000.00, 'COMPLETED', '2026-10-02'),
(2, 2, 4, 10000.00, 'COMPLETED', '2026-10-18'),
(2, 4, 3, 9600.00, 'COMPLETED', '2026-11-05'),
(3, 3, 2, 3600.00, 'COMPLETED', '2026-11-12'),
(4, 1, 10, 12000.00, 'COMPLETED', '2026-11-20'),
(5, 3, 1, 1800.00, 'PENDING', '2026-11-28');

CREATE ROLE analyst_readonly WITH LOGIN PASSWORD 'readonly_safe_pass';
GRANT CONNECT ON DATABASE enterprise_bi TO analyst_readonly;
GRANT USAGE ON SCHEMA public TO analyst_readonly;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO analyst_readonly;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO analyst_readonly;

ALTER ROLE analyst_readonly SET default_transaction_read_only = on;
ALTER ROLE analyst_readonly SET statement_timeout = '5000';
