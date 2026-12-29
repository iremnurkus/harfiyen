-- Harfiyen: hangi cevabın en son ne zaman sorulduğu. API yeniden başlasa da son sorulanlar unutulmaz.
-- Supabase > SQL Editor'de bir kez çalıştırılır; tekrar çalıştırmak zararsızdır.

create table if not exists public.harfiyen_sorulanlar (
  cevap        text primary key,
  soruldu      timestamptz not null
);

-- Erişim: yalnızca sunucu (diğer harfiyen_ tablolarıyla aynı)
alter table public.harfiyen_sorulanlar enable row level security;

do $$
begin
  if exists (select 1 from pg_roles where rolname = 'anon') then
    revoke all on public.harfiyen_sorulanlar from anon, authenticated;
  end if;
  if exists (select 1 from pg_roles where rolname = 'service_role') then
    grant select, insert, update, delete on public.harfiyen_sorulanlar to service_role;
  end if;
end;
$$;
