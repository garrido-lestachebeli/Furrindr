-- Demo only. The anon key may read and write every row in this table.
-- That is too wide for real owners. Do not copy this policy onto photos or files.

create table if not exists public.messages (
  id uuid primary key default gen_random_uuid(),
  conversation_id text not null,
  sender_id text not null,
  recipient_id text not null,
  text text not null,
  created_at timestamptz not null default now(),
  status text not null default 'stored' check (status in ('stored', 'delivered'))
);

alter table public.messages enable row level security;
alter table public.messages replica identity full;

grant select, insert, update on public.messages to anon;

drop policy if exists "demo read messages" on public.messages;
drop policy if exists "demo insert messages" on public.messages;
drop policy if exists "demo update messages" on public.messages;

create policy "demo read messages"
  on public.messages
  for select
  to anon
  using (true);

create policy "demo insert messages"
  on public.messages
  for insert
  to anon
  with check (status in ('stored', 'delivered'));

create policy "demo update messages"
  on public.messages
  for update
  to anon
  using (true)
  with check (status in ('stored', 'delivered'));

do $$
begin
  if not exists (
    select 1
    from pg_publication_tables
    where pubname = 'supabase_realtime'
      and schemaname = 'public'
      and tablename = 'messages'
  ) then
    alter publication supabase_realtime add table public.messages;
  end if;
end $$;
