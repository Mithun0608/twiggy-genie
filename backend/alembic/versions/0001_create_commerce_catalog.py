"""Create the initial commerce, account, and catalog schema.

Revision ID: 0001_catalog_schema
Revises:
"""
from alembic import op

revision = "0001_catalog_schema"
down_revision = None
branch_labels = None
depends_on = None

UPGRADE_STATEMENTS = [
    "CREATE TABLE restaurants (\n\tid UUID NOT NULL, \n\tsource_type VARCHAR(16) NOT NULL, \n\tsource_dataset VARCHAR(120) NOT NULL, \n\tsource_id VARCHAR(120) NOT NULL, \n\tname VARCHAR(200) NOT NULL, \n\tcity VARCHAR(100) NOT NULL, \n\taddress VARCHAR(500) NOT NULL, \n\tcuisine VARCHAR(100) NOT NULL, \n\trating NUMERIC(2, 1) NOT NULL, \n\topening_time TIME WITHOUT TIME ZONE NOT NULL, \n\tclosing_time TIME WITHOUT TIME ZONE NOT NULL, \n\tis_open BOOLEAN NOT NULL, \n\tdescription VARCHAR(1000) NOT NULL, \n\tlatitude NUMERIC(9, 6) NOT NULL, \n\tlongitude NUMERIC(9, 6) NOT NULL, \n\tdelivery_min_minutes INTEGER NOT NULL, \n\tdelivery_max_minutes INTEGER NOT NULL, \n\tdelivery_fee NUMERIC(8, 2) NOT NULL, \n\tminimum_order NUMERIC(8, 2) NOT NULL, \n\tdelivery_radius_km NUMERIC(5, 2) NOT NULL, \n\tdelivery_available BOOLEAN NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tupdated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tPRIMARY KEY (id), \n\tCONSTRAINT ck_restaurant_source_type CHECK (source_type IN ('official', 'synthetic')), \n\tCONSTRAINT ck_restaurant_rating_range CHECK (rating >= 0 AND rating <= 5), \n\tCONSTRAINT ck_restaurant_latitude_range CHECK (latitude >= -90 AND latitude <= 90), \n\tCONSTRAINT ck_restaurant_longitude_range CHECK (longitude >= -180 AND longitude <= 180), \n\tCONSTRAINT ck_restaurant_delivery_min_positive CHECK (delivery_min_minutes > 0), \n\tCONSTRAINT ck_restaurant_delivery_time_order CHECK (delivery_max_minutes >= delivery_min_minutes), \n\tCONSTRAINT ck_restaurant_delivery_fee_nonnegative CHECK (delivery_fee >= 0), \n\tCONSTRAINT ck_restaurant_minimum_order_nonnegative CHECK (minimum_order >= 0), \n\tCONSTRAINT ck_restaurant_delivery_radius_positive CHECK (delivery_radius_km > 0)\n)",
    'CREATE INDEX ix_restaurants_city ON restaurants (city)',
    'CREATE INDEX ix_restaurants_city_cuisine ON restaurants (city, cuisine)',
    'CREATE INDEX ix_restaurants_city_open ON restaurants (city, is_open)',
    'CREATE INDEX ix_restaurants_cuisine ON restaurants (cuisine)',
    'CREATE INDEX ix_restaurants_is_open ON restaurants (is_open)',
    'CREATE INDEX ix_restaurants_name ON restaurants (name)',
    'CREATE INDEX ix_restaurants_rating_city ON restaurants (rating, city)',
    'CREATE UNIQUE INDEX ix_restaurants_source_identity ON restaurants (source_type, source_dataset, source_id)',
    "CREATE TABLE users (\n\tid UUID NOT NULL, \n\temail VARCHAR(320) NOT NULL, \n\tpassword_hash VARCHAR(255) NOT NULL, \n\tis_active BOOLEAN DEFAULT 'true' NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tupdated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tPRIMARY KEY (id)\n)",
    'CREATE UNIQUE INDEX ix_users_email ON users (email)',
    'CREATE TABLE audit_logs (\n\tid UUID NOT NULL, \n\tactor_user_id UUID, \n\taction VARCHAR(100) NOT NULL, \n\tentity_type VARCHAR(80) NOT NULL, \n\tentity_id VARCHAR(120) NOT NULL, \n\tdetails JSON NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tPRIMARY KEY (id), \n\tFOREIGN KEY(actor_user_id) REFERENCES users (id) ON DELETE SET NULL\n)',
    'CREATE INDEX ix_audit_logs_action ON audit_logs (action)',
    'CREATE INDEX ix_audit_logs_actor_user_id ON audit_logs (actor_user_id)',
    'CREATE INDEX ix_audit_logs_created_at ON audit_logs (created_at)',
    'CREATE INDEX ix_audit_logs_entity ON audit_logs (entity_type, entity_id)',
    "CREATE TABLE carts (\n\tid UUID NOT NULL, \n\tuser_id UUID NOT NULL, \n\tstatus VARCHAR(20) NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tupdated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tPRIMARY KEY (id), \n\tCONSTRAINT ck_cart_status CHECK (status IN ('active', 'checked_out', 'abandoned')), \n\tFOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE\n)",
    'CREATE INDEX ix_carts_status ON carts (status)',
    'CREATE INDEX ix_carts_user_id ON carts (user_id)',
    'CREATE INDEX ix_carts_user_status ON carts (user_id, status)',
    "CREATE TABLE dishes (\n\tid UUID NOT NULL, \n\trestaurant_id UUID NOT NULL, \n\tsource_type VARCHAR(16) NOT NULL, \n\tsource_dataset VARCHAR(120) NOT NULL, \n\tsource_id VARCHAR(120) NOT NULL, \n\tname VARCHAR(200) NOT NULL, \n\tportion_size VARCHAR(32) NOT NULL, \n\tprice NUMERIC(8, 2) NOT NULL, \n\tcuisine VARCHAR(100) NOT NULL, \n\tdietary_classification VARCHAR(20) NOT NULL, \n\tjain_friendly BOOLEAN NOT NULL, \n\tegg_classification VARCHAR(16) NOT NULL, \n\tspice_level VARCHAR(16) NOT NULL, \n\tallergens JSON NOT NULL, \n\tpreparation_time_minutes INTEGER NOT NULL, \n\tdescription VARCHAR(1000) NOT NULL, \n\tis_available BOOLEAN NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tupdated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tPRIMARY KEY (id), \n\tCONSTRAINT ck_dish_source_type CHECK (source_type IN ('official', 'synthetic')), \n\tCONSTRAINT ck_dish_price_nonnegative CHECK (price >= 0), \n\tCONSTRAINT ck_dish_dietary_classification CHECK (dietary_classification IN ('vegetarian', 'non_vegetarian')), \n\tCONSTRAINT ck_dish_egg_classification CHECK (egg_classification IN ('egg_free', 'contains_egg')), \n\tCONSTRAINT ck_dish_spice_level CHECK (spice_level IN ('mild', 'medium', 'hot')), \n\tCONSTRAINT ck_dish_prep_time_positive CHECK (preparation_time_minutes > 0), \n\tCONSTRAINT ck_vegetarian_dish_is_egg_free CHECK (dietary_classification != 'vegetarian' OR egg_classification = 'egg_free'), \n\tCONSTRAINT ck_jain_dish_is_vegetarian CHECK (jain_friendly = false OR dietary_classification = 'vegetarian'), \n\tFOREIGN KEY(restaurant_id) REFERENCES restaurants (id) ON DELETE CASCADE\n)",
    'CREATE INDEX ix_dishes_cuisine ON dishes (cuisine)',
    'CREATE INDEX ix_dishes_cuisine_diet ON dishes (cuisine, dietary_classification)',
    'CREATE INDEX ix_dishes_dietary_classification ON dishes (dietary_classification)',
    'CREATE INDEX ix_dishes_is_available ON dishes (is_available)',
    'CREATE INDEX ix_dishes_jain_friendly ON dishes (jain_friendly)',
    'CREATE INDEX ix_dishes_name ON dishes (name)',
    'CREATE INDEX ix_dishes_price_available ON dishes (price, is_available)',
    'CREATE INDEX ix_dishes_restaurant_availability ON dishes (restaurant_id, is_available)',
    'CREATE INDEX ix_dishes_restaurant_id ON dishes (restaurant_id)',
    'CREATE UNIQUE INDEX ix_dishes_source_identity ON dishes (source_type, source_dataset, source_id)',
    'CREATE INDEX ix_dishes_spice_level ON dishes (spice_level)',
    'CREATE INDEX ix_dishes_vegetarian_jain ON dishes (dietary_classification, jain_friendly)',
    'CREATE TABLE user_profiles (\n\tid UUID NOT NULL, \n\tuser_id UUID NOT NULL, \n\tfull_name VARCHAR(160), \n\tphone_number VARCHAR(32), \n\tdefault_city VARCHAR(100), \n\tsaved_addresses JSON NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tPRIMARY KEY (id), \n\tUNIQUE (user_id), \n\tFOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE\n)',
    'CREATE INDEX ix_user_profiles_default_city ON user_profiles (default_city)',
    'CREATE TABLE cart_items (\n\tid UUID NOT NULL, \n\tcart_id UUID NOT NULL, \n\tdish_id UUID NOT NULL, \n\tquantity INTEGER NOT NULL, \n\tunit_price NUMERIC(8, 2) NOT NULL, \n\tadded_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tPRIMARY KEY (id), \n\tCONSTRAINT ck_cart_item_quantity_positive CHECK (quantity > 0), \n\tCONSTRAINT ck_cart_item_price_nonnegative CHECK (unit_price >= 0), \n\tCONSTRAINT uq_cart_item_dish UNIQUE (cart_id, dish_id), \n\tFOREIGN KEY(cart_id) REFERENCES carts (id) ON DELETE CASCADE, \n\tFOREIGN KEY(dish_id) REFERENCES dishes (id) ON DELETE RESTRICT\n)',
    'CREATE INDEX ix_cart_items_cart_id ON cart_items (cart_id)',
    'CREATE INDEX ix_cart_items_dish_id ON cart_items (dish_id)',
    "CREATE TABLE orders (\n\tid UUID NOT NULL, \n\tuser_id UUID NOT NULL, \n\tcart_id UUID, \n\tstatus VARCHAR(24) NOT NULL, \n\tcurrency VARCHAR(3) NOT NULL, \n\tsubtotal NUMERIC(10, 2) NOT NULL, \n\tdelivery_fee NUMERIC(8, 2) NOT NULL, \n\ttotal NUMERIC(10, 2) NOT NULL, \n\tdelivery_address JSON NOT NULL, \n\tcustomer_note VARCHAR(1000), \n\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tupdated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tPRIMARY KEY (id), \n\tCONSTRAINT ck_order_status CHECK (status IN ('pending', 'confirmed', 'preparing', 'out_for_delivery', 'delivered', 'cancelled')), \n\tCONSTRAINT ck_order_amounts CHECK (subtotal >= 0 AND delivery_fee >= 0 AND total >= 0), \n\tFOREIGN KEY(user_id) REFERENCES users (id) ON DELETE RESTRICT, \n\tUNIQUE (cart_id), \n\tFOREIGN KEY(cart_id) REFERENCES carts (id) ON DELETE SET NULL\n)",
    'CREATE INDEX ix_orders_status ON orders (status)',
    'CREATE INDEX ix_orders_status_created ON orders (status, created_at)',
    'CREATE INDEX ix_orders_user_created ON orders (user_id, created_at)',
    'CREATE INDEX ix_orders_user_id ON orders (user_id)',
    "CREATE TABLE confirmations (\n\tid UUID NOT NULL, \n\torder_id UUID NOT NULL, \n\tstatus VARCHAR(16) NOT NULL, \n\tchannel VARCHAR(50) NOT NULL, \n\trequested_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tresponded_at TIMESTAMP WITH TIME ZONE, \n\tresponse_metadata JSON NOT NULL, \n\tPRIMARY KEY (id), \n\tCONSTRAINT ck_confirmation_status CHECK (status IN ('pending', 'confirmed', 'rejected', 'expired')), \n\tFOREIGN KEY(order_id) REFERENCES orders (id) ON DELETE CASCADE\n)",
    'CREATE INDEX ix_confirmations_order_id ON confirmations (order_id)',
    'CREATE INDEX ix_confirmations_order_status ON confirmations (order_id, status)',
    'CREATE TABLE order_events (\n\tid UUID NOT NULL, \n\torder_id UUID NOT NULL, \n\tevent_type VARCHAR(80) NOT NULL, \n\tdetails JSON NOT NULL, \n\tactor_user_id UUID, \n\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tPRIMARY KEY (id), \n\tFOREIGN KEY(order_id) REFERENCES orders (id) ON DELETE CASCADE, \n\tFOREIGN KEY(actor_user_id) REFERENCES users (id) ON DELETE SET NULL\n)',
    'CREATE INDEX ix_order_events_event_type ON order_events (event_type)',
    'CREATE INDEX ix_order_events_order_created ON order_events (order_id, created_at)',
    'CREATE INDEX ix_order_events_order_id ON order_events (order_id)',
    'CREATE TABLE order_items (\n\tid UUID NOT NULL, \n\torder_id UUID NOT NULL, \n\tdish_id UUID, \n\tdish_name VARCHAR(200) NOT NULL, \n\tquantity INTEGER NOT NULL, \n\tunit_price NUMERIC(8, 2) NOT NULL, \n\tline_total NUMERIC(10, 2) NOT NULL, \n\tPRIMARY KEY (id), \n\tCONSTRAINT ck_order_item_quantity_positive CHECK (quantity > 0), \n\tCONSTRAINT ck_order_item_amounts_nonnegative CHECK (unit_price >= 0 AND line_total >= 0), \n\tFOREIGN KEY(order_id) REFERENCES orders (id) ON DELETE CASCADE, \n\tFOREIGN KEY(dish_id) REFERENCES dishes (id) ON DELETE SET NULL\n)',
    'CREATE INDEX ix_order_items_dish_id ON order_items (dish_id)',
    'CREATE INDEX ix_order_items_order ON order_items (order_id)',
    'CREATE INDEX ix_order_items_order_id ON order_items (order_id)',
]


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    for table_name in ['order_items', 'order_events', 'confirmations', 'orders', 'cart_items', 'user_profiles', 'dishes', 'carts', 'audit_logs', 'users', 'restaurants']:
        op.drop_table(table_name)
