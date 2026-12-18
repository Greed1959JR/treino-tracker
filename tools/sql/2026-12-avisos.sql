-- =====================================================================
-- Treino Tracker - lembrete de treino e resumo da semana (dez/2026)
-- Só ADICIONA tabelas. Nada é apagado ou alterado. Pode rodar mais de uma vez.
-- Rodar no Supabase: SQL Editor -> colar -> Run.
-- =====================================================================

-- O que cada pessoa escolheu receber (sem linha aqui = não recebe nada)
create table if not exists public.avisos_preferencias (
  usuario_id text primary key,
  lembrete   boolean not null default false,
  hora       smallint not null default 18 check (hora between 5 and 22),
  resumo     boolean not null default false
);

-- O que já foi enviado em cada dia: impede aviso repetido se o servidor reiniciar
create table if not exists public.avisos_enviados (
  usuario_id text not null,
  tipo       text not null,
  dia        date not null,
  primary key (usuario_id, tipo, dia)
);

-- Só o servidor (service-role) acessa. RLS ligado e sem políticas = bloqueado para o resto.
alter table public.avisos_preferencias enable row level security;
alter table public.avisos_enviados enable row level security;

notify pgrst, 'reload schema';
