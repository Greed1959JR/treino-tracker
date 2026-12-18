-- Apagar um treino da lista não pode apagar os treinos que a pessoa já fez.
-- Antes: apagar "Treino A" levava junto todo o histórico, recordes e gráficos dele.
-- Agora: o histórico fica, com o nome do treino guardado em treino_sessoes.treino_nome.
alter table public.treino_sessoes add column if not exists treino_nome text;
alter table public.treino_sessoes alter column treino_id drop not null;

create or replace function public.guardar_nome_do_treino() returns trigger
language plpgsql security definer set search_path = public as $$
begin
  -- treino que ficou aberto (nunca finalizado) vai embora junto
  delete from public.treino_sessoes where treino_id = old.id and finalizado_em is null;
  update public.treino_sessoes set treino_nome = old.nome where treino_id = old.id;
  return old;
end $$;
revoke all on function public.guardar_nome_do_treino() from public, anon, authenticated;

drop trigger if exists treinos_guardar_nome on public.treinos;
create trigger treinos_guardar_nome before delete on public.treinos
  for each row execute function public.guardar_nome_do_treino();

alter table public.treino_sessoes drop constraint if exists treino_sessoes_treino_id_fkey;
alter table public.treino_sessoes add constraint treino_sessoes_treino_id_fkey
  foreign key (treino_id) references public.treinos(id) on delete set null;

-- Segurança: esta tabela estava aberta para qualquer pessoa ler e mudar pela internet.
-- O app só precisa ler, e gravar quando a IA aprende um nome novo.
alter table public.exercise_aliases enable row level security;
drop policy if exists aliases_ler on public.exercise_aliases;
create policy aliases_ler on public.exercise_aliases for select to authenticated using (true);
