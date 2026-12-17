-- Estrutura do banco do Treino Tracker para um projeto Supabase de TESTE.
-- Gerado por tools/gerar_schema_teste.py (sem dados). Rode no SQL Editor do projeto de teste.
-- Sem RLS de propósito: é um banco só para testes.

create table if not exists public."checkins" (
  "id" uuid default gen_random_uuid(),
  "usuario_id" uuid not null,
  "data" date not null,
  "peso" numeric,
  "cintura" numeric,
  "peito" numeric,
  "braco" numeric,
  "quadril" numeric,
  "created_at" timestamptz default now() not null,
  primary key ("id")
);

create table if not exists public."exercicios" (
  "id" uuid default gen_random_uuid(),
  "nome" text not null,
  "gif" text,
  "criado_em" timestamptz default now(),
  "grupo" text not null,
  "owner_id" uuid,
  "is_global" boolean not null,
  "instrucoes" text,
  "nome_normalizado" text,
  "status" text,
  "created_by" text,
  "familia" text,
  "variacao_rotulo" text,
  "mesclado_em" uuid,
  primary key ("id")
);

create table if not exists public."exercise_aliases" (
  "id" uuid default gen_random_uuid(),
  "exercise_id" uuid not null,
  "alias" text not null,
  "alias_normalizado" text,
  "created_by" text,
  "created_at" timestamptz default now() not null,
  primary key ("id")
);

create table if not exists public."grupos_musculares" (
  "id" uuid default gen_random_uuid(),
  "nome" text not null,
  primary key ("id")
);

create table if not exists public."notification_dismissals" (
  "usuario_id" uuid default gen_random_uuid(),
  "notif_id" text not null,
  "dismissed_at" timestamptz default now() not null,
  primary key ("usuario_id", "notif_id")
);

create table if not exists public."notification_state" (
  "usuario_id" uuid default gen_random_uuid(),
  "last_seen_at" timestamptz,
  primary key ("usuario_id")
);

create table if not exists public."password_resets" (
  "token" text not null,
  "user_id" uuid not null,
  "expires_at" timestamptz not null,
  "created_at" timestamptz default now() not null,
  primary key ("token")
);

create table if not exists public."perfis" (
  "id" uuid default gen_random_uuid(),
  "nome" text not null,
  "email_recuperacao" text,
  "criado_em" timestamptz default now() not null,
  "is_personal" boolean not null,
  "active_role" text not null,
  "personal_display_name" text,
  "personal_bio" text,
  "personal_contact" text,
  "ia_idade" integer,
  "ia_altura_cm" integer,
  "ia_peso_kg" integer,
  "ia_gordura_percent" integer,
  "ia_objetivo" text,
  "ia_nivel" text,
  "ia_dias_semana" integer,
  "ia_tempo_min" integer,
  "ia_local_treino" text,
  "ia_equipamentos" text,
  "ia_restricoes" text,
  "ia_divisao" text,
  "ia_foco" text,
  primary key ("id")
);

create table if not exists public."personal_invites" (
  "id" uuid default gen_random_uuid(),
  "personal_id" uuid not null,
  "student_id" uuid not null,
  "status" text not null,
  "created_at" timestamptz default now() not null,
  "responded_at" timestamptz,
  primary key ("id")
);

create table if not exists public."personal_notes" (
  "id" uuid default gen_random_uuid(),
  "personal_id" uuid not null,
  "student_id" uuid not null,
  "treino_id" uuid,
  "sessao_id" uuid,
  "note" text not null,
  "created_at" timestamptz default now() not null,
  "updated_at" timestamptz,
  "student_read_at" timestamptz,
  primary key ("id")
);

create table if not exists public."personal_student_links" (
  "id" uuid default gen_random_uuid(),
  "personal_id" uuid not null,
  "student_id" uuid not null,
  "permissions" jsonb not null,
  "created_at" timestamptz default now() not null,
  "revoked_at" timestamptz,
  primary key ("id")
);

create table if not exists public."treino_sessao_exercicios" (
  "id" uuid default gen_random_uuid(),
  "sessao_id" uuid not null,
  "exercicio_id" uuid not null,
  "carga" numeric,
  "repeticoes" integer,
  "comentario" text,
  "ordem" integer,
  "criado_em" timestamptz default now() not null,
  "series" integer,
  "concluido" boolean not null,
  "concluido_em" timestamptz,
  primary key ("id")
);

create table if not exists public."treino_sessao_series" (
  "id" uuid default gen_random_uuid(),
  "treino_sessao_exercicio_id" uuid not null,
  "numero_serie" integer not null,
  "carga" numeric,
  "repeticoes" integer,
  "concluida" boolean,
  "criado_em" timestamptz default now(),
  primary key ("id")
);

create table if not exists public."treino_sessoes" (
  "id" uuid default gen_random_uuid(),
  "usuario_id" uuid not null,
  "treino_id" uuid not null,
  "iniciado_em" timestamptz default now() not null,
  "finalizado_em" timestamptz,
  "observacao" text,
  primary key ("id")
);

create table if not exists public."treinos" (
  "id" uuid default gen_random_uuid(),
  "usuario_id" uuid not null,
  "nome" text not null,
  "criado_em" timestamptz default now(),
  "ordem" integer not null,
  "created_by" uuid,
  "assigned_by_personal_id" uuid,
  primary key ("id")
);

create table if not exists public."treinos_exercicios" (
  "id" uuid default gen_random_uuid(),
  "exercicio_id" uuid not null,
  "carga" numeric,
  "repeticoes" integer,
  "criado_em" timestamptz default now(),
  "treino_id" uuid not null,
  "comentario" text,
  "series" integer,
  "ordem" integer,
  primary key ("id")
);

create table if not exists public."usuarios" (
  "id" uuid default gen_random_uuid(),
  "nome" text not null,
  "criado_em" timestamptz default now(),
  primary key ("id")
);
