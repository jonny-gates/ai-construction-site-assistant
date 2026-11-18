-- Runs once, when the db volume is first created.
-- The app database (POSTGRES_DB) is created by the image; this adds Langfuse's own database.
CREATE USER langfuse WITH PASSWORD 'langfuse';
CREATE DATABASE langfuse OWNER langfuse;
