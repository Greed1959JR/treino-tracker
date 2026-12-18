-- =====================================================================
-- Treino Tracker - desenho do corpo que evolui com o check-in (dez/2026)
-- Só ADICIONA. Nada é apagado ou alterado. Pode rodar mais de uma vez.
-- Rodar no Supabase: SQL Editor -> colar -> Run.
-- =====================================================================

-- Respostas das perguntas sobre o corpo (sem linha aqui = a pessoa não respondeu)
create table if not exists public.corpo_perfil (
  usuario_id    text primary key,
  figura        text not null check (figura in ('m', 'f')),
  altura_cm     numeric not null check (altura_cm between 120 and 230),
  silhueta      smallint not null check (silhueta between 1 and 5),
  definicao     smallint not null check (definicao between 1 and 3),
  objetivo      text not null check (objetivo in ('massa', 'gordura', 'ambos', 'manter'))
);

-- "Como estão as roupas na cintura?" -1 = mais folgadas, 0 = iguais, 1 = mais apertadas
alter table public.checkins add column if not exists roupa smallint;

-- Só o servidor (service-role) acessa. RLS ligado e sem políticas = bloqueado para o resto.
alter table public.corpo_perfil enable row level security;

notify pgrst, 'reload schema';
