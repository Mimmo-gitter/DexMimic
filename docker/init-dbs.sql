CREATE EXTENSION IF NOT EXISTS timescaledb;
CREATE EXTENSION IF NOT EXISTS pgcrypto;

SELECT 'CREATE DATABASE dexmimic_test OWNER dexmimic'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'dexmimic_test')\gexec

\connect dexmimic_test

CREATE EXTENSION IF NOT EXISTS timescaledb;
CREATE EXTENSION IF NOT EXISTS pgcrypto;
