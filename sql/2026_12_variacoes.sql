-- =====================================================================
-- Variações de exercícios + unificação de duplicados
-- Como rodar: Supabase → SQL Editor → New query → colar tudo → Run.
-- Seguro: só ADICIONA colunas/índices (não apaga nem altera dados).
-- Pode rodar mais de uma vez sem problema.
-- =====================================================================

-- Nome da família (ex.: "Rosca") e da variação (ex.: "Martelo")
alter table public.exercicios add column if not exists familia text;
alter table public.exercicios add column if not exists variacao_rotulo text;

-- Quando um duplicado é unificado, ele fica com status = 'merged'
-- e aponta para o exercício que ficou (dá para desfazer).
alter table public.exercicios add column if not exists mesclado_em uuid
  references public.exercicios(id) on delete set null;

create index if not exists exercicios_familia_idx on public.exercicios (grupo, familia);

-- =====================================================================
-- DESFAZER (só se precisar): reaponta o histórico de volta não é
-- automático; use `python tools/unificar_exercicios.py --desfazer`.
-- Para remover as colunas:
--   alter table public.exercicios drop column if exists mesclado_em;
--   alter table public.exercicios drop column if exists variacao_rotulo;
--   alter table public.exercicios drop column if exists familia;
-- =====================================================================
