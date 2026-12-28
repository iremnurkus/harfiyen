-- Harfiyen: oyuncuların oyun içinden gönderdiği hata bildirimleri ("Hata bildir" düğmesi).
-- Supabase > SQL Editor'de bir kez çalıştırılır; tekrar çalıştırmak zararsızdır.

create table if not exists public.harfiyen_bildirimler (
  id           bigint generated always as identity primary key,
  anahtar      text not null,                  -- aynı oyuncunun aynı soruya ikinci bildirimi ilkini günceller
  tanim        text not null,
  cevap        text not null,
  sebep        text not null,
  aciklama     text,
  oyuncu       text,                           -- antrenmanda boş
  oda_kodu     text,                           -- antrenmanda boş
  durum        text not null default 'yeni',   -- inceleyince elle 'incelendi' yapılabilir
  created_at   timestamptz not null default now(),
  constraint harfiyen_bildirimler_anahtar_key unique (anahtar),
  constraint harfiyen_bildirimler_sebep_check check (sebep in ('tanim', 'cevap', 'yazim', 'diger')),
  constraint harfiyen_bildirimler_durum_check check (durum in ('yeni', 'incelendi'))
);

create index if not exists harfiyen_bildirimler_durum_idx on public.harfiyen_bildirimler (durum, created_at desc);

-- Erişim: yalnızca sunucu (diğer harfiyen_ tablolarıyla aynı)
alter table public.harfiyen_bildirimler enable row level security;

do $$
begin
  if exists (select 1 from pg_roles where rolname = 'anon') then
    revoke all on public.harfiyen_bildirimler from anon, authenticated;
  end if;
end;
$$;
