-- SOLO para tests contra un Postgres común (no Supabase).
-- Imita lo mínimo de Supabase que usan las migraciones: auth.users, auth.uid(), storage.buckets,
-- los roles anon / authenticated y los permisos amplios que Supabase les da sobre public.
-- Se puede correr más de una vez.
create extension if not exists pgcrypto;
create schema if not exists auth;
create table if not exists auth.users (id uuid primary key default gen_random_uuid(), email text);
create or replace function auth.uid() returns uuid language sql stable as $$
  select nullif(current_setting('request.jwt.claim.sub', true), '')::uuid
$$;
create schema if not exists storage;
create table if not exists storage.buckets (id text primary key, name text, public boolean);

do $$ begin
  if not exists (select from pg_roles where rolname = 'anon') then create role anon nologin; end if;
  if not exists (select from pg_roles where rolname = 'authenticated') then create role authenticated nologin; end if;
end $$;
grant usage on schema public, auth to anon, authenticated;
alter default privileges in schema public grant all on tables to anon, authenticated;
