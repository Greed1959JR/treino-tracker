"""Política de privacidade, "Apagar minha conta" e verificação do app da Play Store.

Apagar a conta:
- exige a senha e a palavra APAGAR;
- remove tudo que é da pessoa (treinos, histórico, medidas, fotos, convites, notas...);
- NÃO mexe no que é de outras pessoas: treino montado por um coach continua com o aluno, e
  exercício usado no treino de outra pessoa fica no banco, só que sem o dono;
- o login é a ÚLTIMA coisa apagada. Se algo falhar antes, a pessoa pode tentar de novo.
"""
import os

import requests
from flask import Blueprint, abort, flash, jsonify, make_response, redirect, render_template, request, session, url_for

bp = Blueprint("conta", __name__)
BUCKET_FOTOS = "progresso"
ATUALIZADA_EM = "18/12/2026"
_LOTE = 100     # ids por consulta (o endereço da API tem limite de tamanho)
_PAGINA = 1000  # o Supabase devolve no máximo 1000 linhas por vez
_d = {}         # dependências vindas do app.py (ver init)


def init(app, *, get_service_client, login, admin_headers, supabase_url, is_admin, rate_limit, ao_apagar):
    _d.update(servico=get_service_client, login=login, admin_headers=admin_headers, url=supabase_url,
              is_admin=is_admin, rate_limit=rate_limit, ao_apagar=ao_apagar)
    app.register_blueprint(bp)


# ---------------- ajudantes do banco ----------------
def _tabela_ausente(e) -> bool:
    """True só quando o erro é "essa tabela não existe" (SQL opcional ainda não rodado)."""
    return getattr(e, "code", None) in ("42P01", "PGRST205")


def _opcional(f, padrao=None):
    try:
        return f()
    except Exception as e:
        if _tabela_ausente(e):
            return padrao
        raise


def _lotes(ids):
    ids = list(ids)
    for i in range(0, len(ids), _LOTE):
        yield ids[i:i + _LOTE]


def _ids(sb, tabela, coluna, valores, campo="id"):
    """Todos os valores de `campo` onde `coluna` está em `valores` (com paginação)."""
    achados = set()
    for lote in _lotes(valores):
        ini = 0
        while True:
            rows = (sb.table(tabela).select(campo).in_(coluna, lote).order(campo)
                    .range(ini, ini + _PAGINA - 1).execute().data) or []
            achados.update(r[campo] for r in rows if r.get(campo) is not None)
            if len(rows) < _PAGINA:
                break
            ini += _PAGINA
    return achados


def _apagar(sb, tabela, coluna, valores):
    for lote in _lotes(valores):
        sb.table(tabela).delete().in_(coluna, lote).execute()


def _apagar_fotos(sb, uid):
    caminhos = _opcional(lambda: _ids(sb, "fotos_progresso", "usuario_id", [uid], "caminho"))
    if caminhos is None:
        return  # recurso de fotos ainda não ativado no banco
    # também o que estiver na pasta da pessoa sem registro na tabela (envio interrompido)
    while True:
        pasta = sb.storage.from_(BUCKET_FOTOS).list(uid, {"limit": 100}) or []
        lote = set(list(caminhos)[:_LOTE]) | {f"{uid}/{a['name']}" for a in pasta if a.get("id")}
        if not lote:
            break
        sb.storage.from_(BUCKET_FOTOS).remove(sorted(lote))
        caminhos -= lote
        sobrou = {a["name"] for a in (sb.storage.from_(BUCKET_FOTOS).list(uid, {"limit": 100}) or []) if a.get("id")}
        if sobrou & {c.split("/")[-1] for c in lote}:
            raise RuntimeError("o Storage não apagou todas as fotos")
    _apagar(sb, "fotos_progresso", "usuario_id", [uid])


def _apagar_desafios(sb, uid):
    _apagar(sb, "desafio_participantes", "usuario_id", [uid])
    meus = _ids(sb, "desafios", "criado_por", [uid])
    com_gente = _ids(sb, "desafio_participantes", "desafio_id", meus, "desafio_id")
    _apagar(sb, "desafios", "id", meus - com_gente)
    for lote in _lotes(com_gente):
        sb.table("desafios").update({"criado_por": None}).in_("id", lote).execute()


def _apagar_exercicios(sb, uid):
    meus = _ids(sb, "exercicios", "owner_id", [uid]) | _ids(sb, "exercicios", "created_by", [uid])
    em_uso = set()
    for tabela, coluna in (("treinos_exercicios", "exercicio_id"), ("treino_sessao_exercicios", "exercicio_id"),
                           ("exercise_aliases", "exercise_id"), ("exercicios", "mesclado_em")):
        em_uso |= _ids(sb, tabela, coluna, meus, coluna)
    globais = set()
    for lote in _lotes(meus):
        globais |= {r["id"] for r in (sb.table("exercicios").select("id").in_("id", lote)
                                      .eq("is_global", True).execute().data or [])}
    ficam = em_uso | globais
    for lote in _lotes(ficam):  # continuam no app, mas sem ligação com a pessoa
        sb.table("exercicios").update({"owner_id": None, "created_by": None}).in_("id", lote).execute()
    _apagar(sb, "exercicios", "id", meus - ficam)
    sb.table("exercise_aliases").update({"created_by": None}).eq("created_by", uid).execute()


def apagar_dados(sb, uid):
    """Apaga tudo que é da pessoa nas tabelas e no Storage (menos o login). Pode rodar de novo."""
    _apagar_fotos(sb, uid)
    for tabela in ("push_subscriptions", "avisos_preferencias", "avisos_enviados", "corpo_perfil"):
        _opcional(lambda: _apagar(sb, tabela, "usuario_id", [uid]))
    _opcional(lambda: _apagar_desafios(sb, uid))

    for tabela in ("personal_notes", "personal_invites", "personal_student_links"):
        _apagar(sb, tabela, "student_id", [uid])
        _apagar(sb, tabela, "personal_id", [uid])

    # treinos que a pessoa montou para ALUNOS: continuam com o aluno
    for coluna in ("created_by", "assigned_by_personal_id"):
        sb.table("treinos").update({coluna: None}).eq(coluna, uid).neq("usuario_id", uid).execute()

    # histórico e treinos, dos "filhos" para os "pais"
    treinos = _ids(sb, "treinos", "usuario_id", [uid])
    sessoes = _ids(sb, "treino_sessoes", "usuario_id", [uid]) | _ids(sb, "treino_sessoes", "treino_id", treinos)
    itens = _ids(sb, "treino_sessao_exercicios", "sessao_id", sessoes)
    _apagar(sb, "treino_sessao_series", "treino_sessao_exercicio_id", itens)
    _apagar(sb, "treino_sessao_exercicios", "sessao_id", sessoes)
    _apagar(sb, "treino_sessoes", "id", sessoes)
    _apagar(sb, "treinos_exercicios", "treino_id", treinos)
    _apagar(sb, "treinos", "id", treinos)
    _apagar_exercicios(sb, uid)

    for tabela, coluna in (("checkins", "usuario_id"), ("notification_dismissals", "usuario_id"),
                           ("notification_state", "usuario_id"), ("password_resets", "user_id"),
                           ("usuarios", "id"), ("perfis", "id")):
        _apagar(sb, tabela, coluna, [uid])


# ---------------- login (Supabase Auth) ----------------
def _usuario_auth(uid):
    r = requests.get(f"{_d['url']}/auth/v1/admin/users/{uid}", headers=_d["admin_headers"](), timeout=30)
    r.raise_for_status()
    return r.json() or {}


def _senha_confere(uid, senha) -> bool:
    email = _usuario_auth(uid).get("email")
    if not email or not senha:
        return False
    r = _d["login"](email, senha)
    if r.status_code >= 500 or r.status_code == 429:
        r.raise_for_status()
    return r.status_code < 400 and ((r.json() or {}).get("user") or {}).get("id") == uid


def _apagar_login(uid):
    r = requests.delete(f"{_d['url']}/auth/v1/admin/users/{uid}", headers=_d["admin_headers"](), timeout=30)
    if r.status_code != 404:
        r.raise_for_status()


# ---------------- páginas ----------------
@bp.get("/privacidade")
def privacidade():
    return render_template("privacidade.html", atualizada_em=ATUALIZADA_EM,
                           contato=(os.getenv("CONTATO_PRIVACIDADE") or "").strip())


@bp.route("/apagar-conta", methods=["GET", "POST"])
def apagar_conta():
    """GET é público (a Play Store exige um endereço que explique como apagar a conta)."""
    uid = session.get("usuario_id")
    admin = bool(uid) and _d["is_admin"]()
    if request.method == "GET":
        return render_template("apagar_conta.html", admin=admin)
    if not uid:
        return redirect(url_for("login"))
    if admin:
        flash("A conta de administrador não pode ser apagada por aqui.", "warning")
        return redirect(url_for("conta.apagar_conta"))

    ok, espera = _d["rate_limit"](f"apagar:{uid}", limit=5, window_seconds=600)
    if not ok:
        flash(f"Muitas tentativas. Tente de novo em {espera}s.", "warning")
        return render_template("apagar_conta.html", admin=False), 429
    if (request.form.get("confirmar") or "").strip().upper() != "APAGAR":
        flash("Para confirmar, escreva APAGAR no campo.", "warning")
        return render_template("apagar_conta.html", admin=False), 400
    from flask import current_app
    try:
        # mesmo tratamento da senha no login (sem espaços nas pontas)
        if not _senha_confere(uid, (request.form.get("senha") or "").strip()):
            flash("Senha incorreta. Nada foi apagado.", "danger")
            return render_template("apagar_conta.html", admin=False), 400
    except Exception:
        current_app.logger.exception("apagar conta: conferir senha")
        flash("Não consegui conferir a senha agora. Nada foi apagado. Tente daqui a pouco.", "danger")
        return render_template("apagar_conta.html", admin=False), 503
    try:
        apagar_dados(_d["servico"](), uid)
        _apagar_login(uid)
    except Exception:
        current_app.logger.exception("apagar conta: falhou no meio")
        flash("A exclusão não terminou: parte dos dados pode já ter sido apagada. "
              "Envie de novo para concluir.", "danger")
        return render_template("apagar_conta.html", admin=False), 500

    _d["ao_apagar"](uid)
    session.clear()
    resp = make_response(render_template("conta_apagada.html"))
    # limpa também as telas guardadas no aparelho para o modo sem internet
    resp.headers["Clear-Site-Data"] = '"cache", "storage"'
    resp.headers["Cache-Control"] = "no-store"
    return resp


@bp.get("/.well-known/assetlinks.json")
def assetlinks():
    """Prova para o Android que o app da Play Store é deste site (ver tools/PLAY_STORE.md)."""
    pacote = (os.getenv("ANDROID_PACKAGE") or "").strip()
    digitais = [d.strip() for d in (os.getenv("ANDROID_CERT_SHA256") or "").split(",") if d.strip()]
    if not pacote or not digitais:
        abort(404)
    return jsonify([{
        "relation": ["delegate_permission/common.handle_all_urls"],
        "target": {"namespace": "android_app", "package_name": pacote, "sha256_cert_fingerprints": digitais},
    }])
