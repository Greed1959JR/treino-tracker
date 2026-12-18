-- =====================================================================
-- Treino Tracker - desafio entre amigos (dez/2026)
-- Só ADICIONA tabelas. Nada é apagado ou alterado. Pode rodar mais de uma vez.
-- Rodar no Supabase: SQL Editor -> colar -> Run.
-- =====================================================================
create table if not exists public.desafios (
  id         uuid primary key default gen_random_uuid(),
  codigo     text not null unique,
  nome       text not null,
  inicio     date not null,
  fim        date not null check (fim >= inicio),
  criado_por uuid,
  criado_em  timestamptz not null default now()
);

create table if not exists public.desafio_participantes (
  desafio_id uuid not null references public.desafios (id) on delete cascade,
  usuario_id uuid not null,
  apelido    text not null,
  entrou_em  timestamptz not null default now(),
  primary key (desafio_id, usuario_id)
);
create index if not exists desafio_participantes_usuario_idx on public.desafio_participantes (usuario_id);

-- Só o servidor (service-role) acessa. RLS ligado e sem políticas = bloqueado para o resto.
alter table public.desafios enable row level security;
alter table public.desafio_participantes enable row level security;

-- Faz a API enxergar as tabelas novas na hora
notify pgrst, 'reload schema';
