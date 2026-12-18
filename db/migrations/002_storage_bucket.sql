-- Bucket privado para guardar los .xlsx originales (solo Supabase).
-- Ruta de cada archivo: <sucursal_id>/<AAAA-MM>/mp_<hash>.xlsx y bc_<hash>.xlsx
-- Solo el backend (service role) lee y escribe; sin políticas para usuarios por ahora.
insert into storage.buckets (id, name, public)
values ('reportes', 'reportes', false)
on conflict (id) do nothing;
