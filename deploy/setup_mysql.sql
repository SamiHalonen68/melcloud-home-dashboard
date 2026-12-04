-- sudo mysql < deploy/setup_mysql.sql
-- CHANGE the password before running and use the same one in DATABASE_URL.
CREATE DATABASE IF NOT EXISTS lampo CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;

CREATE USER IF NOT EXISTS 'lampo'@'localhost' IDENTIFIED BY 'CHANGE_ME';
CREATE USER IF NOT EXISTS 'lampo'@'127.0.0.1' IDENTIFIED BY 'CHANGE_ME';
GRANT ALL PRIVILEGES ON lampo.* TO 'lampo'@'localhost';
GRANT ALL PRIVILEGES ON lampo.* TO 'lampo'@'127.0.0.1';
FLUSH PRIVILEGES;
