-- Runs once, the first time the database volume is created.
-- pgvector is switched on now so v0.2 (vector search) needs no database change.
CREATE EXTENSION IF NOT EXISTS vector;

-- A separate database for the test suite, so tests never touch development data.
CREATE DATABASE support_ops_test OWNER support_ops;
