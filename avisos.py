"""Lembrete de treino e resumo da semana (tela + notificação).

- A pessoa liga no Perfil. Sem ligar, não recebe nada.
- Uma linha em segundo plano acorda a cada 5 minutos, só no site publicado (variável RENDER).
- Antes de enviar, grava em avisos_enviados. Se a linha já existir, outro envio já cuidou: assim
  ninguém recebe o mesmo aviso duas vezes, mesmo que o servidor reinicie.
- Tabelas: tools/sql/2026-12-avisos.sql.
"""
import threading
import time
from datetime import date, datetime, timedelta
from functools import wraps
from zoneinfo import ZoneInfo

from flask import Blueprint, current_app, jsonify, redirect, render_template, request, session, url_for

import estatisticas

bp = Blueprint("avisos", __name__)
TZ = ZoneInfo("America/Sao_Paulo")
INTERVALO = 300
JANELA = 2        # horas: se o servidor estava fora do ar na hora certa, ainda avisa até 2 h depois
HORA_RESUMO = 19  # domingo
_servico = _enviar = _foto = None
_ligado = False


def init(app, get_service_client, enviar, ex_media):
    global _servico, _enviar, _foto
    _servico, _enviar, _foto = get_service_client, enviar, ex_media
    app.register_blueprint(bp)


def _logado(f):
    @wraps(f)
    def dentro(*a, **k):
        if not session.get("usuario_id"):
            return redirect(url_for("login"))
        return f(*a, **k)
    return dentro


def _milhar(n):
    return f"{n:,}".replace(",", ".")


def _kg(v):
    return f"{v:g}".replace(".", ",")


def _plural(n, um, varios):
    return f"{n} {um if n == 1 else varios}"


# ---------------- dados ----------------
def _tudo(consulta):
    """Busca todas as páginas (o Supabase devolve no máximo 1000 linhas por vez)."""
    linhas, ini = [], 0
    while True:
        r = consulta().range(ini, ini + 999).execute().data or []
        linhas += r
        if len(r) < 1000:
            return linhas
        ini += 1000


def _sessoes(uid):
    """{id da sessão: dia em que terminou} (horário de Brasília)."""
    sb = _servico()
    rows = _tudo(lambda: sb.table("treino_sessoes").select("id,finalizado_em").eq("usuario_id", uid).order("id"))
    return {r["id"]: estatisticas.data_local(r["finalizado_em"], TZ) for r in rows if r.get("finalizado_em")}


def _por_lotes(tabela, campos, coluna, ids, ordem):
    sb, achou, ids = _servico(), [], list(ids)
    for i in range(0, len(ids), 100):
        lote = ids[i:i + 100]
        achou += _tudo(lambda: sb.table(tabela).select(campos).in_(coluna, lote).order(ordem))
    return achou


def execucoes_de(sessoes):
    """Exercícios feitos nessas sessões, cada um com a sua `series_lista`."""
    execs = _por_lotes("treino_sessao_exercicios", "id,sessao_id,exercicio_id,carga,series,repeticoes",
                       "sessao_id", sessoes, "id")
    series = {}
    for s in _por_lotes("treino_sessao_series", "id,treino_sessao_exercicio_id,carga,repeticoes,concluida,tipo",
                        "treino_sessao_exercicio_id", [e["id"] for e in execs], "id"):
        series.setdefault(s["treino_sessao_exercicio_id"], []).append(s)
    for e in execs:
        e["series_lista"] = series.get(e["id"], [])
    return execs


def exercicios_por_id(ids):
    return {x["id"]: x for x in _por_lotes("exercicios", "id,nome,grupo,gif", "id", {i for i in ids if i}, "id")}


def semana_de(uid, inicio):
    """Resumo da semana que começa em `inicio`, pronto para a tela e para a notificação."""
    sessoes = {s: d for s, d in _sessoes(uid).items() if d and d <= inicio + timedelta(days=6)}
    if not any(d >= inicio for d in sessoes.values()):
        sessoes = {}  # semana sem treino: não precisa buscar o histórico
    execs = execucoes_de(sessoes)
    ex_map = exercicios_por_id(e.get("exercicio_id") for e in execs if sessoes[e["sessao_id"]] >= inicio)
    return _para_tela(estatisticas.resumo_semana(execs, sessoes, ex_map, inicio), ex_map)


def _para_tela(r, ex_map):
    """Acrescenta os textos prontos e a figura do exercício de destaque."""
    r["volume_txt"] = _milhar(r["volume"])
    for rec in r["recordes"]:
        rec["carga"], rec["antes"] = _kg(rec["carga"]), _kg(rec["antes"])
    destaque = (r["recordes"][0]["exercicio_id"] if r["recordes"] else None) or next(iter(r["exercicios"]), None)
    ex = ex_map.get(destaque)
    r["figura"] = {"id": destaque, "gif": ex.get("gif"), "nome": ex.get("nome")} if ex else None
    r["nomes"] = [(ex_map.get(i) or {}).get("nome") or "Exercício" for i in r["exercicios"]]
    return r


# ---------------- telas ----------------
@bp.get("/semana")
@_logado
def semana():
    hoje = datetime.now(TZ).date()
    atual = estatisticas.inicio_semana(hoje)
    try:
        inicio = estatisticas.inicio_semana(date.fromisoformat(request.args.get("inicio") or ""))
    except ValueError:
        inicio = atual
    inicio = max(min(inicio, atual), atual - timedelta(days=7 * 260))
    r = semana_de(session["usuario_id"], inicio)
    periodo = f"{inicio:%d/%m} a {r['fim']:%d/%m}"
    fig = _foto(r["figura"]["gif"], r["figura"]["nome"]).get("full", "") if r["figura"] else ""
    cartao = {"treino": "Minha semana", "subtitulo": periodo, "data_txt": "", "volume_txt": r["volume_txt"],
              "stats": [[str(r["treinos"]), "treino" if r["treinos"] == 1 else "treinos"],
                        [r["volume_txt"] + " kg", "volume"], [str(r["series"]), "séries"]],
              "recordes": [{"nome": x["nome"], "carga": x["carga"]} for x in r["recordes"]],
              "exercicios": r["nomes"][:8], "n_exercicios": len(r["nomes"]), "figura": fig}
    cores, musculos = estatisticas.volume_na_tela(r["musculos"])
    return render_template("semana.html", r=r, cores=cores, musculos=[m for m in musculos if m["n"]], periodo=periodo, cartao=cartao, esta=inicio == atual,
                           anterior=(inicio - timedelta(days=7)).isoformat(),
                           proxima=(inicio + timedelta(days=7)).isoformat() if inicio < atual else None)


@bp.route("/avisos", methods=["GET", "POST"])
def preferencias():
    uid = session.get("usuario_id")
    if not uid:
        return jsonify({"ok": False}), 401
    padrao = {"lembrete": False, "hora": 18, "resumo": False}
    try:
        if request.method == "GET":
            r = (_servico().table("avisos_preferencias").select("lembrete,hora,resumo")
                 .eq("usuario_id", uid).limit(1).execute().data) or [padrao]
            return jsonify({"ok": True, **r[0]})
        d = request.get_json(silent=True) or {}
        hora = d.get("hora")
        if not isinstance(hora, int) or isinstance(hora, bool) or not 5 <= hora <= 22:
            return jsonify({"ok": False, "error": "Escolha um horário entre 5h e 22h."}), 400
        _servico().table("avisos_preferencias").upsert(
            {"usuario_id": uid, "lembrete": d.get("lembrete") is True, "hora": hora,
             "resumo": d.get("resumo") is True}, on_conflict="usuario_id").execute()
        return jsonify({"ok": True})
    except Exception:
        current_app.logger.exception("avisos: preferencias")
        return jsonify({"ok": False, "error": "Não consegui salvar agora. Tente mais tarde."}), 503


# ---------------- envio ----------------
def _reservar(uid, tipo, dia):
    """True se este aviso ainda não foi enviado hoje (e marca como enviado)."""
    try:
        _servico().table("avisos_enviados").insert(
            {"usuario_id": uid, "tipo": tipo, "dia": dia.isoformat()}).execute()
        return True
    except Exception as e:
        if getattr(e, "code", None) == "23505":  # já existe
            return False
        raise


def _lembrar(uid, hoje):
    if not estatisticas.precisa_lembrar(list(_sessoes(uid).values()), hoje):
        return False
    return _reservar(uid, "lembrete", hoje) and bool(
        _enviar(uid, "Hora do treino", "Hoje é um bom dia para treinar. Seu treino está pronto.",
                url="/ver_treinos", tag="tt-lembrete", ttl=JANELA * 3600))


def _resumir(uid, hoje):
    r = semana_de(uid, estatisticas.inicio_semana(hoje))
    if not r["treinos"] or not _reservar(uid, "resumo", hoje):
        return False
    partes = [_plural(r["treinos"], "treino", "treinos"), f"{r['volume_txt']} kg de volume"]
    if r["recordes"]:
        partes.append(_plural(len(r["recordes"]), "recorde novo", "recordes novos"))
    return bool(_enviar(uid, "Sua semana de treino", ", ".join(partes) + ". Toque para ver.",
                        url=f"/semana?inicio={r['inicio'].isoformat()}", tag="tt-semana", ttl=12 * 3600))


def rodada(agora):
    """Uma passada: envia o que está na hora. Devolve quantos avisos saíram."""
    prefs = (_servico().table("avisos_preferencias").select("usuario_id,lembrete,hora,resumo")
             .order("usuario_id").limit(1000).execute().data) or []
    if not prefs:
        return 0
    hoje, n = agora.date(), 0
    feitos = {(r["usuario_id"], r["tipo"]) for r in
              (_servico().table("avisos_enviados").select("usuario_id,tipo").eq("dia", hoje.isoformat())
               .limit(1000).execute().data or [])}
    for p in prefs:
        uid = p["usuario_id"]
        tarefas = []
        if p["lembrete"] and p["hora"] <= agora.hour < p["hora"] + JANELA and (uid, "lembrete") not in feitos:
            tarefas.append(_lembrar)
        if p["resumo"] and hoje.weekday() == 6 and HORA_RESUMO <= agora.hour < HORA_RESUMO + JANELA \
                and (uid, "resumo") not in feitos:
            tarefas.append(_resumir)
        for t in tarefas:
            try:
                n += bool(t(uid, hoje))
            except Exception as e:  # um erro com uma pessoa não atrapalha as outras
                print("avisos: erro em", t.__name__, type(e).__name__, flush=True)
    return n


def iniciar():
    """Liga a linha em segundo plano (uma vez por processo)."""
    global _ligado
    if _ligado:
        return
    _ligado = True

    def laco():
        while True:
            time.sleep(INTERVALO)
            try:
                rodada(datetime.now(TZ))
            except Exception as e:
                print("avisos: rodada falhou:", type(e).__name__, flush=True)

    threading.Thread(target=laco, name="avisos", daemon=True).start()
