-- =====================================================================
-- CampusFinder: 07_seed_data.sql  (reference data, idempotent)
-- =====================================================================
INSERT INTO categories (name) VALUES
 ('Electronics'), ('Wallets & Purses'), ('Bags & Backpacks'), ('ID Cards & Documents'),
 ('Keys'), ('Books & Stationery'), ('Clothing'), ('Accessories & Jewellery'),
 ('Bottles & Lunch Boxes'), ('Sports Gear'), ('Other')
ON CONFLICT (name) DO NOTHING;

INSERT INTO locations (name) VALUES
 ('Main Library'), ('Cafeteria'), ('Admin Block'), ('Computer Science Department'),
 ('Engineering Block'), ('Auditorium'), ('Sports Ground'), ('Prayer Hall'),
 ('Parking Area'), ('Transport Point'), ('Hostel'), ('Other')
ON CONFLICT (name) DO NOTHING;

INSERT INTO settings (id) VALUES (1) ON CONFLICT (id) DO NOTHING;
