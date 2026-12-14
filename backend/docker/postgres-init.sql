-- Runs once, when the database volume is first created (before the ERP
-- schema). The document index stores its vectors with pgvector.
CREATE EXTENSION IF NOT EXISTS vector;
