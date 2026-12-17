-- Limpeza da biblioteca de exercícios (dezembro/2026)
-- Rode no Supabase → SQL Editor → New query → cole tudo → Run.
-- Só ATUALIZA 6 exercícios globais; não apaga nada. Para desfazer, veja o fim do arquivo.

begin;

-- 1) Crucifixo Invertido trabalha a parte de trás do ombro, não o peito
update public.exercicios set grupo = 'Ombro'
 where nome = 'Crucifixo Invertido' and coalesce(status, '') <> 'merged';

-- 2) Puxada baixa com barra = mesmo movimento da Remada Baixa (só muda a pegada):
--    usa a mesma animação
update public.exercicios
   set gif = (select gif from public.exercicios
               where nome = 'Remada Baixa' and coalesce(status, '') <> 'merged' and gif is not null
               limit 1)
 where nome = 'Puxada baixa Barra' and coalesce(status, '') <> 'merged' and (gif is null or gif = '');

-- 3) Nomes com erro de digitação / sem acento
update public.exercicios set nome = 'Agachamento máquina'
 where nome = 'Agachamento maquina' and coalesce(status, '') <> 'merged';
update public.exercicios set nome = 'Ombro máquina'
 where nome = 'Ombro maquina' and coalesce(status, '') <> 'merged';
update public.exercicios set nome = 'Tríceps unilateral na polia'
 where nome = 'Tripecs unilateral na polia' and coalesce(status, '') <> 'merged';
update public.exercicios set nome = 'Tríceps corda na polia (de costas)'
 where nome = 'Triceps corda na polia(de costa)' and coalesce(status, '') <> 'merged';

commit;

-- Conferência (deve listar os 6 com os valores novos):
select nome, grupo, (gif is not null and gif <> '') as tem_gif
  from public.exercicios
 where nome in ('Crucifixo Invertido', 'Puxada baixa Barra', 'Agachamento máquina', 'Ombro máquina',
                'Tríceps unilateral na polia', 'Tríceps corda na polia (de costas)')
   and coalesce(status, '') <> 'merged';

-- ===== DESFAZER (só se precisar) =====
-- update public.exercicios set grupo = 'Peito' where nome = 'Crucifixo Invertido';
-- update public.exercicios set gif = null where nome = 'Puxada baixa Barra';
-- update public.exercicios set nome = 'Agachamento maquina' where nome = 'Agachamento máquina';
-- update public.exercicios set nome = 'Ombro maquina' where nome = 'Ombro máquina';
-- update public.exercicios set nome = 'Tripecs unilateral na polia' where nome = 'Tríceps unilateral na polia';
-- update public.exercicios set nome = 'Triceps corda na polia(de costa)' where nome = 'Tríceps corda na polia (de costas)';
