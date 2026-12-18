"""Telas "Seu corpo" (mapa muscular e recuperação) e "Seu mês" (relatório mensal).

Só leem dados. As contas ficam em estatisticas.py e as buscas no banco em avisos.py.
"""
from datetime import date, datetime, timedelta

from flask import Blueprint, render_template, request, session

import avisos
import estatisticas as E

bp = Blueprint("relatorios", __name__)
MESES = ["Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho", "Julho", "Agosto", "Setembro", "Outubro",
         "Novembro", "Dezembro"]


def init(app):
    app.register_blueprint(bp)


def _hoje():
    return datetime.now(avisos.TZ).date()


def _estado(dias):
    if dias is None:
        return "parado", "Sem treino direto há 30 dias"
    quando = "hoje" if dias == 0 else "ontem" if dias == 1 else f"há {dias} dias"
    if dias <= 1:
        return "cansado", f"Treinado {quando}: descanse"
    if dias == 2:
        return "quase", f"Treinado {quando}: quase pronto"
    if dias <= 7:
        return "pronto", f"Treinado {quando}: pronto"
    return "parado", f"Sem treino direto {quando}"


def corpo_de(uid, hoje):
    """Últimos 30 dias: séries por músculo nos últimos 7 e há quanto tempo cada um foi treinado."""
    sessoes = {s: d for s, d in avisos._sessoes(uid).items() if d and hoje - timedelta(days=30) <= d <= hoje}
    execs = avisos.execucoes_de(sessoes)
    ex_map = avisos.exercicios_por_id(e.get("exercicio_id") for e in execs)
    semana = E.resumo_periodo(execs, sessoes, ex_map, hoje - timedelta(days=6), hoje)
    return semana["musculos"], E.recuperacao(execs, sessoes, ex_map, hoje)


@bp.get("/corpo")
@avisos._logado
def corpo():
    musc, dias = corpo_de(session["usuario_id"], _hoje())
    cores, lista = E.volume_na_tela(musc)
    estados = []
    for m, nome in E.MUSCULOS.items():
        cor, txt = _estado(dias.get(m))
        estados.append({"id": m, "nome": nome, "cor": cor, "txt": txt, "dias": dias.get(m, 99)})
    estados.sort(key=lambda x: -x["dias"])
    return render_template("corpo.html", cores=cores, lista=lista, estados=estados,
                           cores_rec={x["id"]: x["cor"] for x in estados}, vazio=not dias)


def _mes(d, passo):
    """Primeiro dia do mês `passo` meses depois (ou antes) de d."""
    n = d.year * 12 + d.month - 1 + passo
    return date(n // 12, n % 12 + 1, 1)


def _comparar(agora, antes):
    """'+12%' em relação ao mês anterior; None quando não há com o que comparar."""
    if not antes:
        return None
    p = round(100 * (agora - antes) / antes)
    return {"txt": f"{p:+d}%", "subiu": p >= 0}


def mes_de(uid, inicio, hoje):
    fim = min(_mes(inicio, 1) - timedelta(days=1), hoje)
    todas = {s: d for s, d in avisos._sessoes(uid).items() if d}
    sessoes = {s: d for s, d in todas.items() if d <= fim}
    if not any(d >= inicio for d in sessoes.values()):
        sessoes = {}  # mês sem treino: não precisa buscar o histórico
    execs = avisos.execucoes_de(sessoes)
    ex_map = avisos.exercicios_por_id(e.get("exercicio_id") for e in execs if sessoes[e["sessao_id"]] >= inicio)
    r = avisos._para_tela(E.resumo_periodo(execs, sessoes, ex_map, inicio, fim), ex_map)
    # mês em andamento: compara só com os mesmos dias do mês anterior
    passado_ini = _mes(inicio, -1)
    passado_fim = inicio - timedelta(days=1)
    if fim == hoje:
        passado_fim = min(passado_fim, passado_ini + (fim - inicio))
    passado = E.resumo_periodo(execs, sessoes, {}, passado_ini, passado_fim)
    r["comp"] = {k: _comparar(r[k], passado[k]) for k in ("treinos", "volume", "series")}
    r["mais_feitos"] = [((ex_map.get(i) or {}).get("nome") or "Exercício", n) for i, n in r["mais_feitos"][:5]]
    r["ano_dias"] = {d for d in todas.values() if d.year == inicio.year}
    return r


def grade_do_ano(ano, treinados, hoje):
    """Quadradinhos do ano, um por dia, em colunas de segunda a domingo (None = espaço vazio)."""
    ini = date(ano, 1, 1)
    dias = [ini + timedelta(days=i) for i in range((date(ano + 1, 1, 1) - ini).days)]
    return [None] * ini.weekday() + [{"txt": f"{d:%d/%m}", "on": d in treinados, "futuro": d > hoje} for d in dias]


@bp.get("/mes")
@avisos._logado
def mes():
    hoje = _hoje()
    atual = hoje.replace(day=1)
    try:
        inicio = date.fromisoformat((request.args.get("m") or "") + "-01")
    except ValueError:
        inicio = atual
    inicio = max(min(inicio, atual), _mes(atual, -60))
    r = mes_de(session["usuario_id"], inicio, hoje)
    titulo = f"{MESES[inicio.month - 1]} de {inicio.year}"
    cores, lista = E.volume_na_tela(r["musculos"], ((r["fim"] - inicio).days + 1) / 7)
    fig = avisos._foto(r["figura"]["gif"], r["figura"]["nome"]).get("full", "") if r["figura"] else ""
    cartao = {"treino": "Meu mês", "subtitulo": titulo, "data_txt": "", "volume_txt": r["volume_txt"],
              "stats": [[str(r["treinos"]), "treino" if r["treinos"] == 1 else "treinos"],
                        [r["volume_txt"] + " kg", "volume"], [str(r["series"]), "séries"]],
              "recordes": [{"nome": x["nome"], "carga": x["carga"]} for x in r["recordes"]],
              "exercicios": [n for n, _ in r["mais_feitos"]], "n_exercicios": len(r["exercicios"]), "figura": fig}
    return render_template("mes.html", r=r, titulo=titulo, cores=cores, lista=[x for x in lista if x["n"]],
                           cartao=cartao, ano=inicio.year, grade=grade_do_ano(inicio.year, r["ano_dias"], hoje),
                           esta=inicio == atual, anterior=f"{_mes(inicio, -1):%Y-%m}",
                           proxima=f"{_mes(inicio, 1):%Y-%m}" if inicio < atual else None)
