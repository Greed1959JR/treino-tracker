"""Verificador automático: abre todas as telas principais e avisa se alguma quebrou.

Rode ANTES de publicar:

  .venv\\Scripts\\python.exe tools\\verificar_telas.py
  .venv\\Scripts\\python.exe tools\\verificar_telas.py --usuario "nome do usuário"

- Entra como um usuário que já tenha treino (ou o que você indicar com --usuario).
- Qualquer gravação no banco (insert/update/upsert/delete) é BLOQUEADA: só lê.
- Também compila todos os templates (acha erro de digitação no HTML/Jinja).
- Sai com código 1 se algo falhou (útil para automatizar depois).
Com o banco de teste: $env:TT_ENV_FILE=".env.teste" antes de rodar.
"""
from __future__ import annotations

import argparse
import os
import sys
import time

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
os.chdir(ROOT)
sys.path.insert(0, ROOT)

import logging  # noqa: E402

logging.disable(logging.WARNING)  # esconde o log [perf] de cada página

import werkzeug  # noqa: E402

# o cliente de teste do Flask 2.2 lê werkzeug.__version__, que não existe no Werkzeug 3.x
werkzeug.__version__ = getattr(werkzeug, "__version__", "3")

import postgrest  # noqa: E402

_Req = postgrest._sync.request_builder.SyncRequestBuilder
_tentativas: list[str] = []


def _bloqueia(nome):
    def f(self, *a, **k):
        _tentativas.append(nome)
        raise RuntimeError(f"gravação bloqueada pelo verificador ({nome})")
    return f


for _m in ("insert", "update", "upsert", "delete"):
    setattr(_Req, _m, _bloqueia(_m))

import app as A  # noqa: E402

VERDE, VERMELHO, FIM = "\033[32m", "\033[31m", "\033[0m"


def abrir(c, url) -> bool:
    """Abre a tela, mostra o resultado e diz se deu certo."""
    t0 = time.perf_counter()
    try:
        r = c.get(url)
        ok, info = r.status_code == 200, f"{r.status_code}"
        if url == "/desafios" and r.status_code == 503:
            ok, info = True, "falta rodar o SQL dos desafios"
        if url == "/corpo/perguntas" and r.status_code == 302:
            ok, info = True, "falta rodar o SQL 2026-12-corpo.sql"
    except Exception as e:  # noqa: BLE001
        ok, info = False, f"erro: {e}"
    ms = int((time.perf_counter() - t0) * 1000)
    print(f"{VERDE if ok else VERMELHO}{'✓' if ok else '✗'}{FIM} {url:<60} {info:>4}  {ms:>5} ms")
    return ok


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--usuario", help="nome de usuário para entrar (padrão: dono de algum treino)")
    args = ap.parse_args(argv)

    svc = A.get_supabase_client(use_service_role=True)
    for modulo in (A, A.coach, A.admin):
        modulo.get_supabase_client = lambda *a, **k: svc  # lê tudo com a chave de serviço (só leitura, ver acima)

    if args.usuario:
        p = svc.table("perfis").select("id").eq("nome", args.usuario).limit(1).execute().data
        if not p:
            print(f"Usuário '{args.usuario}' não encontrado.")
            return 1
        uid = p[0]["id"]
    else:
        t = svc.table("treinos").select("usuario_id").limit(1).execute().data
        if not t:
            print("Nenhum treino no banco para usar de exemplo. Use --usuario.")
            return 1
        uid = t[0]["usuario_id"]

    treino = (svc.table("treinos").select("id").eq("usuario_id", uid).limit(1).execute().data or [{}])[0].get("id")
    sessao = (svc.table("treino_sessoes").select("id").eq("usuario_id", uid)
              .order("iniciado_em", desc=True).limit(1).execute().data or [{}])[0].get("id")
    ex = (svc.table("exercicios").select("id").eq("is_global", True).neq("status", "merged")
          .limit(1).execute().data or [{}])[0].get("id")

    telas = ["/menu", "/ver_treinos", "/historico", "/analytics", "/prs", "/checkins", "/programas",
             "/perfil", "/boas-vindas", "/criar_treino", "/push/chave", "/notificacoes/painel",
             "/exportar/historico.csv", "/privacidade", "/apagar-conta", "/desafios", "/semana", "/corpo", "/mes", "/corpo/perguntas", "/ia_treinos"]
    if treino:
        telas += [f"/treino/{treino}", f"/treino/{treino}/editar", f"/treino/{treino}/adicionar_exercicios"]
    if sessao:
        telas += [f"/sessao/{sessao}", f"/sessao/{sessao}/finalizado_v2"]
    if ex:
        telas += [f"/analytics/exercicio/{ex}", f"/api/exercicio/{ex}/evolucao"]

    falhas = 0

    # 1) templates
    erros_tpl = []
    for f in sorted(os.listdir(os.path.join(ROOT, "templates"))):
        if f.endswith(".html"):
            try:
                A.app.jinja_env.get_template(f)
            except Exception as e:  # noqa: BLE001
                erros_tpl.append(f"{f}: {e}")
    if erros_tpl:
        falhas += len(erros_tpl)
        print(f"{VERMELHO}✗ templates com erro:{FIM}")
        for e in erros_tpl:
            print("   ", e)
    else:
        print(f"{VERDE}✓{FIM} todos os templates compilam")

    # 2) telas
    c = A.app.test_client()
    with c.session_transaction() as s:
        s["usuario_id"] = uid
        s["csrf_token"] = "verificador"
        s["onboarding"] = {"objetivo": "massa", "nivel": "iniciante", "dias": 3}
    telas.append("/boas-vindas?passo=sugestao")

    for url in telas:
        falhas += not abrir(c, url)

    # 3) telas do coach, com um vínculo SIMULADO (o usuário de teste como aluno dele mesmo)
    if treino:
        A._is_coach_mode = lambda: True
        A._coach_has_permission = A.coach._coach_has_permission = lambda *a, **k: True
        for url in ("/coach", "/coach/notas", f"/coach/aluno/{uid}", f"/coach/aluno/{uid}/criar-treino",
                    f"/coach/aluno/{uid}/treino/{treino}", f"/coach/aluno/{uid}/treino/{treino}/adicionar"):
            telas.append(url)
            falhas += not abrir(c, url)

    # 4) tela do admin, com o acesso SIMULADO
    A._is_admin = lambda: True
    telas.append("/admin/exercicios")
    falhas += not abrir(c, "/admin/exercicios")

    print()
    if _tentativas:
        print(f"(gravações bloqueadas durante o teste: {len(_tentativas)} — normal em telas que marcam 'visto')")
    if falhas:
        print(f"{VERMELHO}{falhas} problema(s). Não publique antes de corrigir.{FIM}")
        return 1
    print(f"{VERDE}Tudo certo: {len(telas)} telas abriram sem erro.{FIM}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
