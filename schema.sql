BEGIN;
CREATE TABLE employee (
 employee_id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 name TEXT NOT NULL, username TEXT UNIQUE NOT NULL, password TEXT NOT NULL
);
CREATE TABLE category (
 category_id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 category_name TEXT UNIQUE NOT NULL, daily_rate INTEGER NOT NULL CHECK (daily_rate > 0)
);
CREATE TABLE car (
 car_id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 category_id INTEGER NOT NULL REFERENCES category,
 model TEXT NOT NULL, reg_no TEXT UNIQUE NOT NULL, year INTEGER NOT NULL,
 status TEXT NOT NULL DEFAULT 'Available' CHECK (status IN ('Available','Rented'))
);
CREATE TABLE customer (
 customer_id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 name TEXT NOT NULL, phone TEXT NOT NULL, cnic TEXT UNIQUE NOT NULL, license_no TEXT NOT NULL
);
CREATE TABLE rental (
 rental_id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 car_id INTEGER NOT NULL REFERENCES car, customer_id INTEGER NOT NULL REFERENCES customer,
 employee_id INTEGER NOT NULL REFERENCES employee,
 start_date DATE NOT NULL, due_date DATE NOT NULL, return_date DATE,
 daily_rate INTEGER NOT NULL, total_amount NUMERIC(14,2)
);
CREATE UNIQUE INDEX one_active_rental ON rental(car_id) WHERE return_date IS NULL;
CREATE TABLE payment (
 payment_id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 rental_id INTEGER UNIQUE NOT NULL REFERENCES rental, amount NUMERIC(14,2) NOT NULL,
 payment_date DATE NOT NULL, method TEXT NOT NULL
);
ALTER TABLE car
ADD COLUMN in_fleet BOOLEAN DEFAULT TRUE NOT NULL,
ADD COLUMN maintenance BOOLEAN DEFAULT FALSE NOT NULL,
ADD COLUMN photo BYTEA;

ALTER TABLE rental
ADD COLUMN late_fee INTEGER DEFAULT 0 NOT NULL,
ADD COLUMN billed_name TEXT,
ADD COLUMN billed_model TEXT,
ADD COLUMN billed_plate TEXT;

ALTER TABLE employee
ADD COLUMN enabled BOOLEAN DEFAULT TRUE NOT NULL,
ADD COLUMN is_admin BOOLEAN DEFAULT FALSE NOT NULL,
ADD COLUMN auth_version INTEGER DEFAULT 0 NOT NULL;

INSERT INTO category (category_name, daily_rate)
VALUES
('Economy', 3500),
('Sedan', 6000),
('SUV', 10000);

INSERT INTO car (category_id, reg_no, model, year)
VALUES
(1, 'BWP-101', 'Suzuki Alto', 2023),
(2, 'BWP-202', 'Toyota Corolla', 2022),
(2, 'BWP-303', 'Honda Civic', 2024),
(3, 'BWP-404', 'Toyota Fortuner', 2023);

INSERT INTO customer (name, phone, cnic, license_no)
VALUES
('Areeba Khan', '03000000000', '00000-0000000-0', 'BWP-S01');

INSERT INTO employee (name, username, password, is_admin)
VALUES
('Admin', 'admin', 'scrypt:32768:8:1$ks4hOeeuWrocIrNS$cd33d6658dd424654df3694a93a952aff797917d6c7b5c71517acc23d042de0f41c3a98e3f9c05a7a77004f8224d1dff6c98f2625eee909232ed784d4669e4c7', TRUE);

-- Sample Customer, Car, Rental and Payment Records
INSERT INTO customer (name,phone,cnic,license_no) VALUES
('Saad Ahmed','03000000001','0000000000001','BWP-S02'),
('Maha Tariq','03000000002','0000000000002','BWP-S03');
INSERT INTO car (category_id,reg_no,model,year) VALUES
(2,'BWP-147','Honda Accord',2023),
(2,'BWP-605','Toyota Yaris',2020),
(1,'BWP-701','Suzuki Swift',2024),
(3,'BWP-825','Kia Sportage',2025),
(3,'BWP-932','Hyundai Tucson',2025);
UPDATE car SET maintenance=true WHERE reg_no='BWP-825';
INSERT INTO rental (car_id,customer_id,employee_id,start_date,due_date,daily_rate) VALUES
(2,2,1,current_date-4,current_date-2,6000),
(4,3,1,current_date-1,current_date+2,10000);
UPDATE car SET status='Rented' WHERE car_id IN (2,4);
INSERT INTO rental (car_id,customer_id,employee_id,start_date,due_date,return_date,daily_rate,total_amount,billed_name,billed_model,billed_plate)
SELECT car_id,customer_id,1,current_date-ago-days,current_date-ago,current_date-ago,daily_rate,days*daily_rate,name,model,reg_no
FROM (VALUES (1,1,4,3),(3,2,14,2),(5,3,39,5),(6,1,71,2),(7,2,105,6),(8,3,140,4),(9,1,380,2))
AS samples(car_id,customer_id,ago,days)
JOIN car USING (car_id) JOIN category USING (category_id) JOIN customer USING (customer_id);
INSERT INTO payment (rental_id,amount,payment_date,method)
SELECT rental_id,total_amount,return_date,CASE WHEN rental_id%2=0 THEN 'Cash' ELSE 'Card' END
FROM rental WHERE return_date IS NOT NULL;

COMMIT;
