"""Desenho do corpo que muda a cada check-in.

1. A pessoa responde perguntas rápidas (tela /corpo/perguntas). Isso também vira o primeiro check-in.
2. Cada check-in vira um conjunto de proporções (ombro, peito, cintura, quadril, braço, perna).
   O que foi medido com fita vale como está; o que falta é ESTIMADO pelo peso e pela pergunta das roupas.
3. static/js/corpo_vivo.js estica o desenho de templates/_corpo.html com essas proporções.

É uma ilustração, não uma avaliação física. Tabela: tools/sql/2026-12-corpo.sql.
"""
from datetime import date, datetime, timedelta

from flask import Blueprint, current_app, flash, redirect, render_template, request, session, url_for

import avisos

bp = Blueprint("corpo_vivo", __name__)
_servico = None

MEDIDAS = ("peito", "cintura", "quadril", "braco")
NOMES = {"peso": "Peso", "peito": "Peito", "cintura": "Cintura", "quadril": "Quadril", "braco": "Braço"}
LIMITES = {"peso": (30, 300), "peito": (50, 200), "cintura": (40, 200), "quadril": (50, 200), "braco": (15, 70)}
OBJETIVOS = {"massa": "Ganhar músculo", "gordura": "Perder gordura", "ambos": "Os dois", "manter": "Manter"}

# Corpo de referência do desenho: medidas (cm) para a altura indicada, e como cada figura difere dele
_REF = {"m": {"altura": 175, "imc": 23.5, "peito": 98, "cintura": 84, "quadril": 97, "braco": 32},
        "f": {"altura": 163, "imc": 22.5, "peito": 88, "cintura": 72, "quadril": 98, "braco": 27}}
_FIGURA = {"m": {"ombro": 1, "peito": 1, "cintura": 1, "quadril": 1, "braco": 1, "perna": 1},
           "f": {"ombro": .84, "peito": .86, "cintura": .80, "quadril": 1.05, "braco": .80, "perna": 1.03}}
_SILHUETA = {1: .88, 2: .96, 3: 1.06, 4: 1.19, 5: 1.35}  # cintura em relação à referência
_DEFINICAO = {1: -.04, 2: 0, 3: .07}                      # músculo a mais (ou a menos) em peito e braço
# quanto cada medida muda quando o peso muda 1% (aproximado)
_POR_PESO = {"peito": .5, "cintura": .9, "quadril": .6, "braco": .5}
_ROUPA = .02     # roupa mais folgada/apertada = cintura 2% menor/maior
REALCE = 1.8     # o desenho exagera as diferenças, para dar para ver (a tela avisa)
MAX_PASSOS = 40


def init(app, get_service_client):
    global _servico
    _servico = get_service_client
    app.register_blueprint(bp)


def _n(v):
    try:
        return float(str(v).strip().replace(",", ".")) if v not in (None, "") else None
    except ValueError:
        return None


# ---------------- contas ----------------
def medidas_iniciais(perfil, peso):
    """Estimativa das medidas (cm) só com as respostas."""
    ref, alt = _REF[perfil["figura"]], float(perfil["altura_cm"])
    imc = peso / (alt / 100) ** 2 if peso else None
    gordo = imc / ref["imc"] - 1 if imc else 0
    musculo = _DEFINICAO[perfil["definicao"]]
    sil = _SILHUETA[perfil["silhueta"]]
    cintura = (sil + 1 + .75 * gordo) / 2 if imc else sil
    if not imc:
        gordo = sil - 1
    fator = {"cintura": cintura, "peito": 1 + .45 * gordo + musculo, "quadril": 1 + .5 * gordo,
             "braco": 1 + .5 * gordo + musculo}
    return {m: ref[m] * alt / ref["altura"] * fator[m] for m in MEDIDAS}


def passos(perfil, checkins):
    """Um passo por check-in, do mais antigo ao mais novo:
    {data, peso, medidas: {m: cm}, medido: [m...]}. Valores sem medição são estimados a partir do anterior."""
    linhas = sorted((c for c in checkins if any(_n(c.get(k)) for k in ("peso",) + MEDIDAS) or c.get("roupa") is not None),
                    key=lambda c: str(c["data"]))
    if not linhas:
        return []
    peso = next((_n(c.get("peso")) for c in linhas if _n(c.get("peso"))), None)
    atual, out = medidas_iniciais(perfil, peso), []
    # medida feita só mais tarde é melhor ponto de partida que a estimativa
    for m in MEDIDAS:
        atual[m] = next((_n(c.get(m)) for c in linhas if _n(c.get(m))), atual[m])
    for i, c in enumerate(linhas):
        novo = _n(c.get("peso")) or peso
        dp = novo / peso - 1 if novo and peso else 0
        medido = [m for m in MEDIDAS if _n(c.get(m))]
        for m in MEDIDAS:
            atual[m] = _n(c.get(m)) or atual[m] * (1 + _POR_PESO[m] * dp)
        if i and c.get("roupa") and "cintura" not in medido:
            # se o peso já mexeu a cintura para o mesmo lado, não soma duas vezes
            if dp * c["roupa"] <= 0 or abs(_POR_PESO["cintura"] * dp) < _ROUPA:
                atual["cintura"] *= (1 + _ROUPA * c["roupa"]) / (1 + _POR_PESO["cintura"] * dp)
        peso = novo
        out.append({"data": str(c["data"])[:10], "peso": novo, "medidas": dict(atual), "medido": medido})
    return out


def proporcoes(perfil, medidas):
    """Medidas em cm -> quanto esticar cada parte do desenho, e `musculo`: 0 (liso) a 1 (bem marcado)."""
    ref, fig = _REF[perfil["figura"]], _FIGURA[perfil["figura"]]
    alt = float(perfil["altura_cm"])
    s = {}
    for m in MEDIDAS:
        s[m] = 1 + ((medidas[m] / alt) / (ref[m] / ref["altura"]) - 1) * REALCE
        s[m] = max(.7, min(1.75, s[m]))
    s["ombro"] = 1 + (s["peito"] - 1) * .6 + (s["braco"] - 1) * .2
    s["perna"] = 1 + (s["quadril"] - 1) * .8
    forma = {k: round(v * fig[k], 3) for k, v in s.items()}
    marca = {1: .2, 2: .5, 3: .85}[perfil["definicao"]] - .7 * (s["cintura"] - 1) + .5 * (s["braco"] - s["cintura"])
    forma["musculo"] = round(max(.06, min(1, marca)), 3)
    return forma


def opcoes_silhueta():
    """Proporções das 5 figuras da pergunta "qual parece mais com você?", para cada figura."""
    out = {}
    for f in _REF:
        out[f] = []
        for i in _SILHUETA:
            p = {"figura": f, "altura_cm": _REF[f]["altura"], "silhueta": i, "definicao": 2}
            out[f].append(proporcoes(p, medidas_iniciais(p, None)))
    return out


def _amostra(lista, n):
    """No máximo n itens espalhados, sempre com o primeiro e o último."""
    if len(lista) <= n:
        return lista
    return [lista[round(i * (len(lista) - 1) / (n - 1))] for i in range(n)]


def _mudancas(a, b, objetivo):
    """O que mudou entre dois passos. `bom`: anda na direção do objetivo da pessoa."""
    itens = []
    desejo = {"massa": {"peso": 1, "peito": 1, "braco": 1}, "gordura": {"peso": -1, "cintura": -1},
              "ambos": {"cintura": -1, "peito": 1, "braco": 1}}.get(objetivo, {})
    for k, nome in NOMES.items():
        if k == "peso":
            x, y, un, estimado = a["peso"], b["peso"], "kg", False
        else:
            x, y, un = a["medidas"][k], b["medidas"][k], "cm"
            estimado = k not in a["medido"] or k not in b["medido"]
        if x is None or y is None:
            continue
        d = round(y - x, 1)
        if estimado and abs(d) < .5:
            continue
        if estimado:
            d = round(d)
        if not d and estimado:
            continue
        txt = "igual" if not d else f"{d:+g} {un}".replace(".", ",").replace("-", "−")
        itens.append({"nome": nome, "txt": ("≈ " if estimado else "") + txt, "bom": bool(d and d * desejo.get(k, 0) > 0)})
    return itens


def montar(perfil, checkins, hoje):
    """Tudo que a tela precisa."""
    ps = _amostra(passos(perfil, checkins), MAX_PASSOS)
    if not ps:
        return {"perfil": perfil, "passos": []}
    saida = [{"data": datetime.fromisoformat(p["data"]).strftime("%d/%m/%y"),
              "forma": proporcoes(perfil, p["medidas"]),
              "mudou": _mudancas(ps[0], p, perfil["objetivo"]) if i else []} for i, p in enumerate(ps)]
    proximo = date.fromisoformat(ps[-1]["data"]) + timedelta(days=7)  # igual ao lembrete do sininho
    falta = (proximo - hoje).days
    peso = ps[-1]["peso"]
    magro = peso and peso / (float(perfil["altura_cm"]) / 100) ** 2 < 18.5
    aviso = ("Seu peso já está baixo para a sua altura. Antes de tentar perder mais, converse com um médico ou "
             "nutricionista.") if magro and perfil["objetivo"] in ("gordura", "ambos") else None
    return {"perfil": perfil, "passos": saida, "aviso": aviso,
            "proximo": "hoje" if falta <= 0 else "amanhã" if falta == 1 else f"em {falta} dias", "na_hora": falta <= 0}


# ---------------- banco ----------------
def _sem_tabela(e):
    return getattr(e, "code", None) in ("42P01", "PGRST205")


def perfil_de(uid):
    """(perfil ou None, recurso ligado?). Desligado = o SQL ainda não foi rodado."""
    try:
        r = _servico().table("corpo_perfil").select("*").eq("usuario_id", uid).limit(1).execute().data
        return (r[0] if r else None), True
    except Exception as e:
        if not _sem_tabela(e):
            current_app.logger.exception("corpo_vivo: perfil")
        return None, False


def para_tela(uid, checkins):
    """Dados do cartão no topo da tela de medidas; None esconde o cartão."""
    perfil, ligado = perfil_de(uid)
    if not ligado:
        return None
    return montar(perfil, checkins, datetime.now(avisos.TZ).date()) if perfil else {"perfil": None, "passos": []}


def ler_respostas(f):
    """Valida o formulário. Devolve (perfil, medidas, erro)."""
    alt = _n(f.get("altura_cm"))
    if alt and alt < 3:  # digitou em metros
        alt *= 100
    if not alt or not 120 <= alt <= 230:
        return None, None, "Confira a altura. Exemplo: 175."
    try:
        perfil = {"figura": f.get("figura"), "altura_cm": round(alt, 1), "silhueta": int(f.get("silhueta") or 0),
                  "definicao": int(f.get("definicao") or 0), "objetivo": f.get("objetivo")}
    except ValueError:
        return None, None, "Responda todas as perguntas."
    if (perfil["figura"] not in _REF or perfil["silhueta"] not in _SILHUETA or perfil["definicao"] not in _DEFINICAO
            or perfil["objetivo"] not in OBJETIVOS):
        return None, None, "Responda todas as perguntas."
    medidas = {}
    for k, (a, b) in LIMITES.items():
        v = _n(f.get(k))
        if v is None and not (f.get(k) or "").strip():
            continue
        if v is None or not a <= v <= b:
            return None, None, f"Confira: {NOMES[k].lower()}."
        medidas[k] = v
    if "peso" not in medidas:
        return None, None, "Escreva seu peso. Pode ser aproximado."
    return perfil, medidas, None


# ---------------- telas ----------------
@bp.route("/corpo/perguntas", methods=["GET", "POST"])
@avisos._logado
def perguntas():
    uid = session["usuario_id"]
    perfil, ligado = perfil_de(uid)
    if not ligado:
        flash("O desenho do corpo ainda não está disponível.", "warning")
        return redirect(url_for("checkins"))
    if request.method == "POST":
        novo, medidas, erro = ler_respostas(request.form)
        if not erro:
            hoje = datetime.now(avisos.TZ).date().isoformat()
            try:
                _servico().table("corpo_perfil").upsert({"usuario_id": uid, **novo}, on_conflict="usuario_id").execute()
                _servico().table("checkins").upsert({"usuario_id": uid, "data": hoje, **medidas},
                                                    on_conflict="usuario_id,data").execute()
                flash("Pronto! Este é o seu ponto de partida.", "success")
                return redirect(url_for("checkins"))
            except Exception:
                current_app.logger.exception("corpo_vivo: salvar")
                erro = "Não consegui salvar agora. Tente mais tarde."
        flash(erro, "warning")
    valores = request.form if request.method == "POST" else (perfil or {})
    return render_template("corpo_perguntas.html", v=valores, opcoes=opcoes_silhueta(), objetivos=OBJETIVOS,
                           tem_perfil=bool(perfil))


@bp.post("/corpo/perguntas/apagar")
@avisos._logado
def apagar():
    try:
        _servico().table("corpo_perfil").delete().eq("usuario_id", session["usuario_id"]).execute()
        flash("Respostas apagadas. Seus check-ins continuam salvos.", "success")
    except Exception:
        current_app.logger.exception("corpo_vivo: apagar")
        flash("Não consegui apagar agora. Tente mais tarde.", "danger")
    return redirect(url_for("checkins"))
