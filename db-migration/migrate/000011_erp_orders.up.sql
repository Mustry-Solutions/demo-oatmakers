-- The AMQP scene (application.erp, page /integrations/amqp): production orders that
-- travel from the ERP to the plant through a RabbitMQ queue.
--   erp_order_sent  what the ERP stand-in published. Written before the publish.
--   plant_order     what the Event Stream ErpOrders took from the queue. Written from
--                   the message alone, so a row here has really been through the broker.
-- The page compares the two by order number. Both keep the newest 100 orders.
CREATE SEQUENCE oat_demo.erp_order_no START 100001;

CREATE TABLE oat_demo.erp_order_sent (
    order_no    bigint PRIMARY KEY,
    sent_at     timestamptz NOT NULL DEFAULT now(),
    product     text NOT NULL CHECK (product IN ('Rolled oats','Steel-cut oats','Oat flour')),
    quantity_kg integer NOT NULL CHECK (quantity_kg BETWEEN 1 AND 100000),
    source      text NOT NULL CHECK (source IN ('visitor','schedule'))
);

CREATE TABLE oat_demo.plant_order (
    order_no    bigint PRIMARY KEY,
    seq         bigserial NOT NULL,
    received_at timestamptz NOT NULL DEFAULT now(),
    product     text NOT NULL CHECK (product IN ('Rolled oats','Steel-cut oats','Oat flour')),
    quantity_kg integer NOT NULL CHECK (quantity_kg BETWEEN 1 AND 100000),
    deliveries  integer NOT NULL DEFAULT 1
);

-- A new order with generated content: the next number, one of the three products,
-- a whole number of pallets. No caller chooses any of it.
CREATE FUNCTION oat_demo.erp_order_create(p_source text)
RETURNS TABLE (order_no bigint, product text, quantity_kg integer)
LANGUAGE plpgsql AS $$
DECLARE
    v_no bigint := nextval('oat_demo.erp_order_no');
    v_product text := (ARRAY['Rolled oats','Steel-cut oats','Oat flour'])[1 + floor(random() * 3)::int];
    v_kg integer := 600 * (1 + floor(random() * 8)::int);
BEGIN
    INSERT INTO oat_demo.erp_order_sent (order_no, product, quantity_kg, source) VALUES (v_no, v_product, v_kg, p_source);
    DELETE FROM oat_demo.erp_order_sent s WHERE s.order_no <= v_no - 100;
    RETURN QUERY SELECT v_no, v_product, v_kg;
END $$;

-- The plant takes an order. The order number is the key: an order the broker delivers a
-- second time is counted, not stored twice. Returns how often this order has arrived.
CREATE FUNCTION oat_demo.plant_order_receive(p_no bigint, p_product text, p_kg integer) RETURNS integer
LANGUAGE plpgsql AS $$
DECLARE
    v_deliveries integer;
BEGIN
    INSERT INTO oat_demo.plant_order AS p (order_no, product, quantity_kg) VALUES (p_no, p_product, p_kg)
    ON CONFLICT (order_no) DO UPDATE SET deliveries = p.deliveries + 1
    RETURNING p.deliveries INTO v_deliveries;
    DELETE FROM oat_demo.plant_order p WHERE p.order_no <= p_no - 100;
    RETURN v_deliveries;
END $$;
