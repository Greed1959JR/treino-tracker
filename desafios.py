"""Desafio entre amigos: quem treina em mais dias no período.

- Entra só quem tem o código/link e aceita aparecer no ranking (com o apelido que escolher).
- O ranking mostra apelido e número de dias treinados. Nada de carga, peso ou fotos.
- Tabelas: tools/sql/2026-12-desafios.sql. Só o servidor lê/grava (service-role), então toda
  consulta aqui precisa conferir antes se a pessoa participa do desafio.
"""
import secrets
import uuid
from datetime import date, datetime, timedelta, timezone
from functools import wraps
from zoneinfo import ZoneInfo

from flask import Blueprint, abort, flash, redirect, render_template, request, session, url_for

bp = Blueprint("desafios", __name__)
TZ = ZoneInfo("America/Sao_Paulo")
DURACOES = {7: "1 semana", 14: "2 semanas", 30: "30 dias", 60: "60 dias"}
MAX_PESSOAS = 30
MAX_ATIVOS = 10
_LETRAS = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # sem O/0, I/1 e L, que confundem
_servico = None
_limite = None


def init(app, get_service_client, rate_limit):
    global _servico, _limite
    _servico, _limite = get_service_client, rate_limit
    app.register_blueprint(bp)


def _hoje():
    return datetime.now(TZ).date()


def _logado(f):
    @wraps(f)
    def dentro(*a, **k):
        if not session.get("usuario_id"):
            return redirect(url_for("login"))
        try:
            return f(*a, **k)
        except Exception as e:
            if getattr(e, "code", None) in ("42P01", "PGRST205"):  # SQL dos desafios ainda não rodado
                return render_template("desafios.html", indisponivel=True), 503
            raise
    return dentro


def contar_dias(sessoes, inicio, fim):
    """{usuario_id: dias diferentes com treino finalizado entre inicio e fim} (horário de Brasília)."""
    dias = {}
    for s in sessoes:
        try:
            dt = datetime.fromisoformat(str(s["finalizado_em"]).replace("Z", "+00:00"))
        except ValueError:
            continue
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        d = dt.astimezone(TZ).date()
        if inicio <= d <= fim:
            dias.setdefault(s["usuario_id"], set()).add(d)
    return {u: len(v) for u, v in dias.items()}


def montar_ranking(pessoas, dias, eu):
    """Ordena por dias; empate divide a mesma posição."""
    linhas = sorted(({"apelido": p["apelido"], "dias": dias.get(p["usuario_id"], 0), "eu": p["usuario_id"] == eu}
                     for p in pessoas), key=lambda x: (-x["dias"], x["apelido"].lower()))
    for i, l in enumerate(linhas):
        l["pos"] = linhas[i - 1]["pos"] if i and linhas[i - 1]["dias"] == l["dias"] else i + 1
    return linhas


def _com_datas(d):
    d = dict(d, ini=date.fromisoformat(d["inicio"]), ate=date.fromisoformat(d["fim"]))
    faltam = (d["ate"] - _hoje()).days
    d["acabou"] = faltam < 0
    d["situacao"] = "Terminou" if faltam < 0 else "Último dia" if faltam == 0 else \
        "Falta 1 dia" if faltam == 1 else f"Faltam {faltam} dias"
    return d


def _meus(sb, uid):
    ids = [r["desafio_id"] for r in (sb.table("desafio_participantes").select("desafio_id")
                                     .eq("usuario_id", uid).execute().data or [])]
    if not ids:
        return []
    rows = sb.table("desafios").select("*").in_("id", ids).order("fim", desc=True).execute().data or []
    return [_com_datas(r) for r in rows]


def _por_codigo(sb, codigo):
    codigo = "".join(c for c in (codigo or "").upper() if c.isalnum())[:12]
    if not codigo:
        return None
    rows = sb.table("desafios").select("*").eq("codigo", codigo).limit(1).execute().data
    return _com_datas(rows[0]) if rows else None


def _apelido():
    return " ".join((request.form.get("apelido") or session.get("nome") or "").split())[:30]


def _entrar(sb, desafio_id, uid, apelido):
    sb.table("desafio_participantes").insert(
        {"desafio_id": desafio_id, "usuario_id": uid, "apelido": apelido}).execute()


@bp.get("/desafios")
@_logado
def lista():
    return render_template("desafios.html", desafios=_meus(_servico(), session["usuario_id"]),
                           duracoes=DURACOES, apelido=session.get("nome") or "")


@bp.post("/desafios/criar")
@_logado
def criar():
    uid, sb = session["usuario_id"], _servico()
    nome, apelido = " ".join((request.form.get("nome") or "").split())[:50], _apelido()
    dias = request.form.get("dias", type=int)
    if not nome or not apelido or dias not in DURACOES:
        flash("Preencha o nome do desafio, seu apelido e a duração.", "warning")
        return redirect(url_for("desafios.lista"))
    if sum(not d["acabou"] for d in _meus(sb, uid)) >= MAX_ATIVOS:
        flash(f"Você já está em {MAX_ATIVOS} desafios. Espere um terminar ou saia de um.", "warning")
        return redirect(url_for("desafios.lista"))
    hoje, novo = _hoje(), str(uuid.uuid4())
    sb.table("desafios").insert({
        "id": novo, "codigo": "".join(secrets.choice(_LETRAS) for _ in range(8)), "nome": nome,
        "inicio": hoje.isoformat(), "fim": (hoje + timedelta(days=dias - 1)).isoformat(), "criado_por": uid,
    }).execute()
    try:
        _entrar(sb, novo, uid, apelido)
    except Exception:
        sb.table("desafios").delete().eq("id", novo).execute()  # não deixa desafio vazio para trás
        raise
    flash("Desafio criado! Agora convide seus amigos.", "success")
    return redirect(url_for("desafios.ver", desafio_id=novo))


@bp.route("/desafios/entrar", methods=["GET", "POST"])
@_logado
def entrar():
    uid, sb = session["usuario_id"], _servico()
    ok, espera = _limite(f"desafio:{uid}", limit=20, window_seconds=600)
    if not ok:
        flash(f"Muitas tentativas. Tente de novo em {espera}s.", "warning")
        return redirect(url_for("desafios.lista"))
    d = _por_codigo(sb, request.values.get("codigo"))
    if not d:
        flash("Não achei desafio com esse código. Confira com seu amigo.", "warning")
        return redirect(url_for("desafios.lista"))
    pessoas = sb.table("desafio_participantes").select("usuario_id").eq("desafio_id", d["id"]).execute().data or []
    if any(p["usuario_id"] == uid for p in pessoas):
        return redirect(url_for("desafios.ver", desafio_id=d["id"]))
    if d["acabou"] or len(pessoas) >= MAX_PESSOAS:
        flash("Esse desafio já terminou." if d["acabou"] else "Esse desafio já está cheio.", "warning")
        return redirect(url_for("desafios.lista"))
    if request.method == "GET":
        return render_template("desafio_entrar.html", d=d, pessoas=len(pessoas), apelido=session.get("nome") or "")
    apelido = _apelido()
    if not apelido:
        flash("Escolha um apelido.", "warning")
        return redirect(url_for("desafios.entrar", codigo=d["codigo"]))
    if sum(not x["acabou"] for x in _meus(sb, uid)) >= MAX_ATIVOS:
        flash(f"Você já está em {MAX_ATIVOS} desafios. Saia de um para entrar neste.", "warning")
        return redirect(url_for("desafios.lista"))
    _entrar(sb, d["id"], uid, apelido)
    flash("Você entrou no desafio. Bora treinar!", "success")
    return redirect(url_for("desafios.ver", desafio_id=d["id"]))


def _participo(sb, desafio_id, uid):
    """Devolve os participantes, ou 404 se a pessoa não faz parte (não revela que o desafio existe)."""
    pessoas = (sb.table("desafio_participantes").select("usuario_id,apelido")
               .eq("desafio_id", str(desafio_id)).execute().data) or []
    if not any(p["usuario_id"] == uid for p in pessoas):
        abort(404)
    return pessoas


@bp.get("/desafios/<uuid:desafio_id>")
@_logado
def ver(desafio_id):
    uid, sb = session["usuario_id"], _servico()
    pessoas = _participo(sb, desafio_id, uid)
    d = _com_datas(sb.table("desafios").select("*").eq("id", str(desafio_id)).limit(1).execute().data[0])
    de = datetime.combine(d["ini"], datetime.min.time(), TZ).astimezone(timezone.utc)
    ate = datetime.combine(d["ate"] + timedelta(days=1), datetime.min.time(), TZ).astimezone(timezone.utc)
    sessoes, pag = [], 1000
    while True:
        rows = (sb.table("treino_sessoes").select("id,usuario_id,finalizado_em")
                .in_("usuario_id", [p["usuario_id"] for p in pessoas])
                .gte("finalizado_em", de.isoformat()).lt("finalizado_em", ate.isoformat())
                .order("id").range(len(sessoes), len(sessoes) + pag - 1).execute().data) or []
        sessoes += rows
        if len(rows) < pag:
            break
    return render_template("desafio.html", d=d, ranking=montar_ranking(
        pessoas, contar_dias(sessoes, d["ini"], d["ate"]), uid),
        link=url_for("desafios.entrar", codigo=d["codigo"], _external=True))


@bp.post("/desafios/<uuid:desafio_id>/sair")
@_logado
def sair(desafio_id):
    uid, sb = session["usuario_id"], _servico()
    pessoas = _participo(sb, desafio_id, uid)
    sb.table("desafio_participantes").delete().eq("desafio_id", str(desafio_id)).eq("usuario_id", uid).execute()
    if len(pessoas) == 1:  # era a última pessoa
        sb.table("desafios").delete().eq("id", str(desafio_id)).execute()
    flash("Você saiu do desafio.", "success")
    return redirect(url_for("desafios.lista"))
