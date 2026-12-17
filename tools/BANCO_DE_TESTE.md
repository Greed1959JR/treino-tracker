# Banco de teste (para testar sem mexer nos dados reais)

Hoje o app no seu computador usa o **mesmo banco** dos usuários reais. Com um banco de
teste, você (e o Claude) podem cadastrar, apagar e bagunçar à vontade sem risco.

Leva uns 10 minutos e é grátis.

## 1. Criar o projeto de teste no Supabase

1. Entre em https://supabase.com/dashboard e clique em **New project**.
2. Nome: `treino-tracker-teste`. Senha do banco: crie uma e guarde. Região: a mesma do projeto atual.
3. Espere o projeto ficar pronto (1–2 min).
4. Em **Authentication → Sign In / Providers → Email**, desligue **Confirm email**
   (igual ao projeto de produção, senão o cadastro pede confirmação por e-mail).

## 2. Criar as tabelas

No projeto **de teste**, abra **SQL Editor → New query** e rode, um de cada vez:

1. `tools/sql/schema_banco_teste.sql` — cria as tabelas (sem nenhum dado).
2. `tools/sql/exercicios_banco_teste.sql` — coloca a biblioteca de exercícios.
3. `tools/sql/2026-12-series-e-premium.sql` — colunas novas (séries, fotos, notificações).

> Para atualizar esses arquivos depois de mudanças no banco real:
> `.venv\Scripts\python.exe tools\gerar_schema_teste.py` (só lê; não copia dado de usuário).

## 3. Criar o arquivo de chaves do teste

1. No projeto de teste: **Project Settings → API**. Copie a **Project URL**, a chave **anon**
   e a chave **service_role**.
2. Na pasta do projeto, copie o `.env` para um arquivo novo chamado **`.env.teste`**.
3. Em `.env.teste`, troque `SUPABASE_URL`, `SUPABASE_KEY` e `SUPABASE_ANON_KEY` (as duas com a chave anon)
   e `SUPABASE_SERVICE_ROLE_KEY`
   pelos valores do projeto de teste. O resto pode ficar igual.

O `.env.teste` nunca vai para o GitHub (está no `.gitignore`).

## 4. Rodar o app com o banco de teste

No PowerShell, dentro da pasta do projeto:

```powershell
$env:TT_ENV_FILE = ".env.teste"; .venv\Scripts\python.exe app.py
```

Uma faixa laranja **BANCO DE TESTE** aparece no canto da tela: é o sinal de que está tudo
separado. Sem a faixa = banco real.

Para voltar ao banco real, feche e abra o PowerShell (ou rode `Remove-Item Env:TT_ENV_FILE`).
