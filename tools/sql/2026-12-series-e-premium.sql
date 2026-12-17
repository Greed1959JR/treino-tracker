-- =====================================================================
-- Treino Tracker - recursos "premium" (dez/2026)
-- Tudo aqui só ADICIONA colunas/tabelas. Nada é apagado ou alterado.
-- Rodar no Supabase: SQL Editor -> colar -> Run. Pode rodar mais de uma vez.
-- =====================================================================

-- 1) Tipo da série: N = normal, A = aquecimento, D = drop-set
alter table public.treino_sessao_series
  add column if not exists tipo text not null default 'N';

-- 2) Bi-set: exercícios com a mesma letra são feitos em sequência
alter table public.treino_sessao_exercicios
  add column if not exists superset text;

-- 3) Inscrições de notificação push (aviso de fim do descanso)
create table if not exists public.push_subscriptions (
  id          bigint generated always as identity primary key,
  usuario_id  text not null,
  endpoint    text not null unique,
  p256dh      text not null,
  auth        text not null,
  user_agent  text,
  criado_em   timestamptz not null default now()
);
create index if not exists push_subscriptions_usuario_idx on public.push_subscriptions (usuario_id);
-- Só o servidor (chave service-role) lê/grava. Com RLS ligado e sem políticas, ninguém mais acessa.
alter table public.push_subscriptions enable row level security;

-- 4) Meta de treinos por semana (1 a 7). Padrão 3.
alter table public.perfis
  add column if not exists meta_semanal smallint;

-- 5) Fotos de progresso (arquivos ficam no Storage, bucket PRIVADO "progresso")
insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values ('progresso', 'progresso', false, 5242880, array['image/jpeg'])
on conflict (id) do nothing;

create table if not exists public.fotos_progresso (
  id         bigint generated always as identity primary key,
  usuario_id text not null,
  data       date not null default current_date,
  pose       text not null default 'frente',
  caminho    text not null unique,
  criado_em  timestamptz not null default now()
);
create index if not exists fotos_progresso_usuario_idx on public.fotos_progresso (usuario_id, data desc);
-- Só o servidor (service-role) acessa. RLS ligado e sem políticas = bloqueado para o resto.
alter table public.fotos_progresso enable row level security;
