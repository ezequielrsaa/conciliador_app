-- SOLO para tests contra un Postgres común (no Supabase).
-- Imita lo mínimo de Supabase que usan las migraciones: auth.users, auth.uid() y storage.buckets.
create extension if not exists pgcrypto;
create schema if not exists auth;
create table if not exists auth.users (id uuid primary key default gen_random_uuid(), email text);
create or replace function auth.uid() returns uuid language sql stable as $$
  select nullif(current_setting('request.jwt.claim.sub', true), '')::uuid
$$;
create schema if not exists storage;
create table if not exists storage.buckets (id text primary key, name text, public boolean);
