-- Treino Tracker — índices/constraints recomendados para produção
-- Objetivo: melhorar performance com muitos usuários e evitar duplicidades.
-- Aplique no Supabase SQL Editor (ideal em horário de menor tráfego).

-- =========================================
-- PERFIS / USUÁRIOS
-- =========================================
-- Busca por usuário_id é muito frequente
CREATE INDEX IF NOT EXISTS idx_perfis_usuario_id ON public.perfis (usuario_id);

-- email_recuperacao usado em reset
CREATE INDEX IF NOT EXISTS idx_perfis_email_recuperacao ON public.perfis (email_recuperacao);

-- =========================================
-- TREINOS / EXERCÍCIOS
-- =========================================
CREATE INDEX IF NOT EXISTS idx_treinos_usuario_id ON public.treinos (usuario_id);
CREATE INDEX IF NOT EXISTS idx_treinos_created_at ON public.treinos (created_at);

CREATE INDEX IF NOT EXISTS idx_treinos_exercicios_treino_id ON public.treinos_exercicios (treino_id);
CREATE INDEX IF NOT EXISTS idx_treinos_exercicios_exercicio_id ON public.treinos_exercicios (exercicio_id);

CREATE INDEX IF NOT EXISTS idx_exercicios_grupo_id ON public.exercicios (grupo_muscular_id);

-- Evita duplicar o mesmo exercício no mesmo treino (se a sua lógica permitir)
-- (Se você usa ordem/variações e precisa duplicar, comente este UNIQUE)
-- ALTER TABLE public.treinos_exercicios
--   ADD CONSTRAINT uq_treino_exercicio UNIQUE (treino_id, exercicio_id);

-- =========================================
-- SESSÕES (EXECUÇÃO DO TREINO)
-- =========================================
CREATE INDEX IF NOT EXISTS idx_treino_sessoes_usuario_id ON public.treino_sessoes (usuario_id);
CREATE INDEX IF NOT EXISTS idx_treino_sessoes_treino_id ON public.treino_sessoes (treino_id);
CREATE INDEX IF NOT EXISTS idx_treino_sessoes_data ON public.treino_sessoes (data);

CREATE INDEX IF NOT EXISTS idx_sessao_exercicios_sessao_id ON public.treino_sessao_exercicios (sessao_id);
CREATE INDEX IF NOT EXISTS idx_sessao_series_sessao_exercicio_id ON public.treino_sessao_series (sessao_exercicio_id);

-- =========================================
-- CHECKINS / PROGRESSO
-- =========================================
CREATE INDEX IF NOT EXISTS idx_checkins_usuario_id ON public.checkins (usuario_id);
CREATE INDEX IF NOT EXISTS idx_checkins_data ON public.checkins (data);

-- Evita múltiplos checkins no mesmo dia (se essa for a regra do app)
-- ALTER TABLE public.checkins
--   ADD CONSTRAINT uq_checkin_usuario_data UNIQUE (usuario_id, data);

-- =========================================
-- PERSONAL (COACH / ALUNO)
-- =========================================
CREATE INDEX IF NOT EXISTS idx_personal_invites_personal_id ON public.personal_invites (personal_id);
CREATE INDEX IF NOT EXISTS idx_personal_invites_student_email ON public.personal_invites (student_email);

CREATE INDEX IF NOT EXISTS idx_personal_links_personal_id ON public.personal_student_links (personal_id);
CREATE INDEX IF NOT EXISTS idx_personal_links_student_id ON public.personal_student_links (student_id);

-- Evita duplicar vínculo personal-aluno
ALTER TABLE public.personal_student_links
  ADD CONSTRAINT IF NOT EXISTS uq_personal_student UNIQUE (personal_id, student_id);

CREATE INDEX IF NOT EXISTS idx_personal_notes_personal_id ON public.personal_notes (personal_id);
CREATE INDEX IF NOT EXISTS idx_personal_notes_student_id ON public.personal_notes (student_id);
CREATE INDEX IF NOT EXISTS idx_personal_notes_created_at ON public.personal_notes (created_at);

-- =========================================
-- RESET DE SENHA
-- =========================================
CREATE INDEX IF NOT EXISTS idx_password_resets_usuario_id ON public.password_resets (usuario_id);
CREATE INDEX IF NOT EXISTS idx_password_resets_expires_at ON public.password_resets (expires_at);

-- Opcional: garantir que só exista 1 token ativo por usuário (se fizer sentido)
-- CREATE UNIQUE INDEX IF NOT EXISTS uq_password_resets_usuario_ativo
--   ON public.password_resets (usuario_id)
--   WHERE used = false;

-- =========================================
-- NOTIFICAÇÕES (estado/dismiss)
-- =========================================
CREATE INDEX IF NOT EXISTS idx_notification_state_usuario_id ON public.notification_state (usuario_id);
CREATE INDEX IF NOT EXISTS idx_notification_dismissals_usuario_id ON public.notification_dismissals (usuario_id);

-- Fim
