-- Limpeza da biblioteca de exercícios (dezembro/2026)
-- Rode no Supabase → SQL Editor → New query → cole tudo → Run.
-- Só ATUALIZA 5 exercícios globais; não apaga nada. Para desfazer, veja o fim do arquivo.

begin;

-- 1) Crucifixo Invertido trabalha a parte de trás do ombro, não o peito
update public.exercicios set grupo = 'Ombro'
 where nome = 'Crucifixo Invertido' and coalesce(status, '') <> 'merged';

-- 2) (retirado) Puxada baixa Barra agora tem animação própria, que o app acha pelo nome.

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

-- Conferência (deve listar os 6; tem_gif pode ser false: o app usa a animação pelo nome):
select nome, grupo, (gif is not null and gif <> '') as tem_gif
  from public.exercicios
 where nome in ('Crucifixo Invertido', 'Puxada baixa Barra', 'Agachamento máquina', 'Ombro máquina',
                'Tríceps unilateral na polia', 'Tríceps corda na polia (de costas)')
   and coalesce(status, '') <> 'merged';

-- ===== DESFAZER (só se precisar) =====
-- update public.exercicios set grupo = 'Peito' where nome = 'Crucifixo Invertido';
-- update public.exercicios set nome = 'Agachamento maquina' where nome = 'Agachamento máquina';
-- update public.exercicios set nome = 'Ombro maquina' where nome = 'Ombro máquina';
-- update public.exercicios set nome = 'Tripecs unilateral na polia' where nome = 'Tríceps unilateral na polia';
-- update public.exercicios set nome = 'Triceps corda na polia(de costa)' where nome = 'Tríceps corda na polia (de costas)';
