-- The database of TrackPulse and its own role, which is no superuser and cannot create databases.
-- Run once as the postgres superuser, with the password from /etc/trackpulse/trackpulse.env:
--   sudo -u postgres psql -v ON_ERROR_STOP=1 -v password='...' -f create-database.sql
-- PostgreSQL itself listens on 127.0.0.1 only, which is the default of the Ubuntu package.

CREATE ROLE trackpulse_app LOGIN PASSWORD :'password' NOSUPERUSER NOCREATEDB NOCREATEROLE;
CREATE DATABASE trackpulse OWNER trackpulse_app ENCODING 'UTF8' TEMPLATE template0;
-- Nobody else may connect. The owner keeps every right on its own tables.
REVOKE ALL ON DATABASE trackpulse FROM PUBLIC;
