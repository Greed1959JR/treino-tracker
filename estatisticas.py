"""Contas de progresso do usuário (sem acesso a banco: recebe listas, devolve resultados).

- e1rm(carga, reps): 1RM estimado (fórmula de Epley) = carga × (1 + reps/30)
- recordes(...): melhor carga, mais reps, maior volume e melhor 1RM por exercício
- semanas(...): treinos por semana, sequência de semanas batendo a meta
- conquistas(...): medalhas desbloqueadas / bloqueadas com progresso
"""
from __future__ import annotations

import re
import unicodedata
from datetime import date, datetime, timedelta


def _f(v):
    try:
        if v is None or v == "":
            return None
        return float(str(v).replace(",", "."))
    except Exception:
        return None


def _i(v):
    try:
        return int(v) if v not in (None, "") else None
    except Exception:
        return None


def e1rm(carga, reps):
    c, r = _f(carga), _i(reps)
    if not c or not r or r <= 0:
        return None
    if r == 1:
        return c
    if r > 15:  # fórmula perde precisão com muitas reps
        r = 15
    return round(c * (1 + r / 30.0), 1)


def data_local(iso, tz=None):
    if not iso:
        return None
    try:
        dt = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
        if tz is not None and dt.tzinfo is not None:
            dt = dt.astimezone(tz)
        return dt.date()
    except Exception:
        try:
            return date.fromisoformat(str(iso)[:10])
        except Exception:
            return None


def recordes(execucoes, sessao_data, ex_map):
    """execucoes: linhas de treino_sessao_exercicios {sessao_id, exercicio_id, carga, series, repeticoes}
    (+ opcional "series_lista": [{carga, repeticoes, tipo, concluida}])
    sessao_data: {sessao_id: date}; ex_map: {exercicio_id: {nome, grupo}}
    """
    por_ex = {}
    for r in execucoes:
        ex = r.get("exercicio_id")
        if not ex:
            continue
        d = sessao_data.get(r.get("sessao_id"))
        series = r.get("series_lista") or []
        feitas = [s for s in series if s.get("concluida") and (s.get("tipo") or "N") != "A"]
        if feitas:
            pares = [(_f(s.get("carga")), _i(s.get("repeticoes"))) for s in feitas]
        else:
            n = _i(r.get("series")) or 1
            pares = [(_f(r.get("carga")), _i(r.get("repeticoes")))] * n
        volume = sum((c or 0) * (p or 0) for c, p in pares)
        p = por_ex.setdefault(ex, {"exercicio_id": ex, "max_carga": None, "max_reps": None, "max_volume": None,
                                    "e1rm": None, "data_carga": None, "vezes": 0, "ultima": None})
        p["vezes"] += 1
        if d and (p["ultima"] is None or d > p["ultima"]):
            p["ultima"] = d
        for c, reps in pares:
            if c is not None and (p["max_carga"] is None or c > p["max_carga"]):
                p["max_carga"], p["data_carga"] = c, d
            if reps is not None and (p["max_reps"] is None or reps > p["max_reps"]):
                p["max_reps"] = reps
            est = e1rm(c, reps)
            if est and (p["e1rm"] is None or est > p["e1rm"]):
                p["e1rm"] = est
        if volume and (p["max_volume"] is None or volume > p["max_volume"]):
            p["max_volume"] = round(volume, 1)
    out = []
    for ex, p in por_ex.items():
        info = ex_map.get(ex) or {}
        p["nome"] = info.get("nome") or "Exercício"
        p["grupo"] = info.get("grupo") or ""
        out.append(p)
    out.sort(key=lambda x: (x["ultima"] or date.min), reverse=True)
    return out


def inicio_semana(d):
    return d - timedelta(days=d.weekday())  # segunda-feira


def semanas(datas_treino, meta, hoje):
    """datas_treino: lista de date (um item por treino finalizado).
    Retorna {esta_semana, meta, sequencia, melhor_sequencia, dias_semana[7 bool], total}"""
    meta = max(1, min(7, int(meta or 3)))
    por_semana = {}
    dias = set()
    for d in datas_treino:
        if not d:
            continue
        dias.add(d)
    for d in dias:  # conta DIAS treinados (2 treinos no mesmo dia = 1)
        por_semana[inicio_semana(d)] = por_semana.get(inicio_semana(d), 0) + 1

    atual = inicio_semana(hoje)
    esta = por_semana.get(atual, 0)

    # sequência: semanas seguidas batendo a meta. A semana atual só conta se já bateu
    # (se ainda não bateu, não quebra a sequência: a semana não acabou).
    seq = 0
    w = atual if esta >= meta else atual - timedelta(days=7)
    while por_semana.get(w, 0) >= meta:
        seq += 1
        w -= timedelta(days=7)

    melhor, corrida = 0, 0
    if por_semana:
        w = min(por_semana)
        while w <= atual:
            corrida = corrida + 1 if por_semana.get(w, 0) >= meta else 0
            melhor = max(melhor, corrida)
            w += timedelta(days=7)

    dias_semana = [(atual + timedelta(days=i)) in dias for i in range(7)]
    return {"esta_semana": esta, "meta": meta, "sequencia": seq, "melhor_sequencia": max(melhor, seq),
            "dias_semana": dias_semana, "total": len(datas_treino), "dias_treinados": len(dias)}


# (id, título, descrição, ícone, função(ctx) -> (atual, alvo))
_CONQUISTAS = [
    ("primeiro", "Primeiro treino", "Finalize seu primeiro treino.", "play", lambda c: (c["total"], 1)),
    ("t10", "Pegando o ritmo", "Finalize 10 treinos.", "dumbbell", lambda c: (c["total"], 10)),
    ("t50", "Dedicação", "Finalize 50 treinos.", "medal", lambda c: (c["total"], 50)),
    ("t100", "Clube dos 100", "Finalize 100 treinos.", "trophy", lambda c: (c["total"], 100)),
    ("s2", "Constância", "Bata a meta semanal 2 semanas seguidas.", "flame", lambda c: (c["melhor_sequencia"], 2)),
    ("s4", "Um mês firme", "Bata a meta semanal 4 semanas seguidas.", "flame", lambda c: (c["melhor_sequencia"], 4)),
    ("s12", "Imparável", "Bata a meta semanal 12 semanas seguidas.", "zap", lambda c: (c["melhor_sequencia"], 12)),
    ("ex10", "Variado", "Treine 10 exercícios diferentes.", "layers", lambda c: (c["exercicios"], 10)),
    ("ton", "Uma tonelada", "Some 1.000 kg de volume num só treino.", "weight", lambda c: (c["maior_volume_treino"], 1000)),
    ("ton5", "Caminhão", "Some 5.000 kg de volume num só treino.", "weight", lambda c: (c["maior_volume_treino"], 5000)),
    ("check", "De olho no corpo", "Faça 4 check-ins de peso/medidas.", "scale", lambda c: (c["checkins"], 4)),
]


def conquistas(ctx):
    """ctx: total, melhor_sequencia, exercicios, maior_volume_treino, checkins"""
    out = []
    for cid, titulo, desc, ic, fn in _CONQUISTAS:
        try:
            atual, alvo = fn(ctx)
        except Exception:
            atual, alvo = 0, 1
        atual = atual or 0
        out.append({"id": cid, "titulo": titulo, "desc": desc, "icone": ic, "ok": atual >= alvo,
                    "atual": min(atual, alvo), "alvo": alvo, "pct": int(min(100, 100 * atual / alvo)) if alvo else 100})
    out.sort(key=lambda x: (not x["ok"], -x["pct"]))
    return out


def precisa_lembrar(datas_treino, hoje):
    """Hoje é dia de lembrar a pessoa de treinar?

    - já treinou hoje: não;
    - costuma treinar neste dia da semana (2 ou mais vezes nas últimas 4 semanas): sim;
    - ainda não tem dias fixos: só quando completa 3 ou 7 dias parada (para não incomodar).
    """
    dias = {d for d in datas_treino if d and d <= hoje}
    if not dias or hoje in dias:
        return False
    costume = {}
    for d in dias:
        if 0 < (hoje - d).days <= 28:
            costume[d.weekday()] = costume.get(d.weekday(), 0) + 1
    fixos = {w for w, n in costume.items() if n >= 2}
    if fixos:
        return hoje.weekday() in fixos
    return (hoje - max(dias)).days in (3, 7)


def series_feitas(e):
    """[(carga, reps)] das séries de trabalho feitas num exercício (sem aquecimento)."""
    lst = e.get("series_lista") or []
    if any(s.get("concluida") for s in lst):
        return [(_f(s.get("carga")) or 0, _i(s.get("repeticoes")) or 0) for s in lst
                if s.get("concluida") and (s.get("tipo") or "N") != "A"]
    return [(_f(e.get("carga")) or 0, _i(e.get("repeticoes")) or 0)] * (_i(e.get("series")) or 0)


def resumo_semana(execucoes, sessao_data, ex_map, inicio):
    """Números da semana que começa em `inicio` (segunda). Mesmo formato de execucoes do recordes()."""
    r = resumo_periodo(execucoes, sessao_data, ex_map, inicio, inicio + timedelta(days=6))
    r["dias_semana"] = [(inicio + timedelta(days=i)) in r["datas"] for i in range(7)]
    return r


def resumo_periodo(execucoes, sessao_data, ex_map, inicio, fim):
    """Números entre `inicio` e `fim` (dias inclusos). Recorde = carga maior que tudo antes de `inicio`."""
    no_periodo = {s for s, d in sessao_data.items() if d and inicio <= d <= fim}
    dias = {sessao_data[s] for s in no_periodo}

    volume, series, antes, agora, grupos, musc, por_ex = 0.0, 0, {}, {}, {}, {}, {}
    for e in execucoes:
        d, ex = sessao_data.get(e.get("sessao_id")), e.get("exercicio_id")
        if not d or not ex or d > fim:
            continue
        pares = series_feitas(e)
        top = max([c for c, _ in pares] or [0])
        if d < inicio:
            antes[ex] = max(antes.get(ex, 0), top)
            continue
        agora[ex] = max(agora.get(ex, 0), top)
        volume += sum(c * r for c, r in pares)
        series += len(pares)
        info = ex_map.get(ex) or {}
        g = info.get("grupo") or "Outros"
        grupos[g] = grupos.get(g, 0) + len(pares)
        por_ex[ex] = por_ex.get(ex, 0) + len(pares)
        somar_musculos(musc, info, len(pares))
    recs = [{"exercicio_id": ex, "nome": (ex_map.get(ex) or {}).get("nome") or "Exercício",
             "carga": c, "antes": antes[ex]} for ex, c in agora.items() if antes.get(ex) and c > antes[ex]]
    recs.sort(key=lambda r: r["carga"] / r["antes"], reverse=True)
    return {"inicio": inicio, "fim": fim, "treinos": len(no_periodo), "dias": len(dias), "datas": dias, "volume": int(round(volume)),
            "series": series, "recordes": recs, "grupos": sorted(grupos.items(), key=lambda g: -g[1]),
            "musculos": musc, "exercicios": list(agora),
            "mais_feitos": sorted(por_ex.items(), key=lambda x: -x[1])}


# ---------------- mapa muscular ----------------
MUSCULOS = {"peito": "Peito", "ombro": "Ombros", "triceps": "Tríceps", "biceps": "Bíceps", "antebraco": "Antebraços",
            "abdomen": "Abdômen", "trapezio": "Trapézio", "costas": "Costas", "gluteo": "Glúteos",
            "quadriceps": "Quadríceps", "adutor": "Parte interna da coxa", "posterior": "Posterior de coxa",
            "panturrilha": "Panturrilhas"}

# Vale a primeira linha desta lista que aparecer no nome do exercício (por isso as mais específicas vêm
# antes). 1 = músculo principal, 0.5 = ajuda. Sem nenhuma, usa o grupo do exercício (_POR_GRUPO).
_POR_NOME = [
    ("crucifixo invertido", {"ombro": 1, "costas": .5}),
    ("pull over", {"costas": 1, "peito": .5}),
    ("crucifixo", {"peito": 1}), ("crossover", {"peito": 1}),
    ("supino fechado", {"triceps": 1, "peito": .5}),
    ("supino", {"peito": 1, "triceps": .5, "ombro": .5}), ("flexao", {"peito": 1, "triceps": .5, "ombro": .5}),
    ("encolhimento", {"trapezio": 1}),
    ("remada alta", {"ombro": 1, "trapezio": .5}),
    ("remada", {"costas": 1, "biceps": .5}), ("puxada", {"costas": 1, "biceps": .5}),
    ("barra fixa", {"costas": 1, "biceps": .5}),
    ("rosca inversa", {"antebraco": 1, "biceps": .5}), ("rosca martelo", {"biceps": 1, "antebraco": .5}),
    ("panturrilha", {"panturrilha": 1}),
    ("adutora", {"adutor": 1}), ("abdutora", {"gluteo": 1}), ("abducao", {"gluteo": 1}),
    ("flexora", {"posterior": 1}), ("extensora", {"quadriceps": 1}),
    ("stiff", {"posterior": 1, "gluteo": .5}), ("terra", {"posterior": 1, "gluteo": .5, "costas": .5}),
    ("sumo", {"quadriceps": 1, "adutor": .5, "gluteo": .5}),
    ("agachamento", {"quadriceps": 1, "gluteo": .5}), ("leg press", {"quadriceps": 1, "gluteo": .5}),
    ("bulgaro", {"quadriceps": 1, "gluteo": .5}), ("passada", {"quadriceps": 1, "gluteo": .5}),
    ("afundo", {"quadriceps": 1, "gluteo": .5}), ("hack", {"quadriceps": 1, "gluteo": .5}),
]
_POR_GRUPO = {"peito": {"peito": 1}, "ombro": {"ombro": 1}, "triceps": {"triceps": 1}, "biceps": {"biceps": 1},
              "antebraco": {"antebraco": 1}, "abdomen": {"abdomen": 1}, "trapezio": {"trapezio": 1},
              "costas": {"costas": 1}, "gluteo": {"gluteo": 1}, "panturrilha": {"panturrilha": 1},
              "perna": {"quadriceps": 1, "posterior": .5}}


def _simples(txt):
    t = unicodedata.normalize("NFD", str(txt or "").lower())
    return "".join(c for c in t if unicodedata.category(c) != "Mn").replace("-", " ").strip()


def musculos_de(info):
    """{músculo: peso} trabalhados por um exercício {nome, grupo}."""
    nome, grupo = _simples(info.get("nome")), _simples(info.get("grupo"))
    for chave, pesos in _POR_NOME:
        if re.search(r"\b" + chave + r"\b", nome):
            return pesos
    return _POR_GRUPO.get(grupo) or _POR_GRUPO.get(grupo.rstrip("s")) or {}


def somar_musculos(acum, info, n):
    for m, peso in musculos_de(info).items():
        acum[m] = acum.get(m, 0) + n * peso


def nivel_volume(series, semanas=1):
    """Séries no período -> intensidade da cor: 0 (nada) a 4 (10+ por semana)."""
    n = series / max(semanas, 1e-9)
    return 0 if n <= 0 else 1 if n < 4 else 2 if n < 7 else 3 if n < 10 else 4


def volume_na_tela(musc, semanas=1):
    """(classes de cor para o desenho, lista da maior para a menor)."""
    lista = [{"id": m, "nome": nome, "n": musc.get(m, 0), "txt": f"{musc.get(m, 0):g}".replace(".", ",")}
             for m, nome in MUSCULOS.items()]
    lista.sort(key=lambda x: -x["n"])
    return {m: f"v{nivel_volume(n, semanas)}" for m, n in musc.items()}, lista


def recuperacao(execucoes, sessao_data, ex_map, hoje):
    """Dias desde que cada músculo foi o principal de algum exercício: {músculo: dias}."""
    out = {}
    for e in execucoes:
        d = sessao_data.get(e.get("sessao_id"))
        if not d or d > hoje or not series_feitas(e):
            continue
        for m, peso in musculos_de(ex_map.get(e.get("exercicio_id")) or {}).items():
            if peso >= 1:
                out[m] = min(out.get(m, 9999), (hoje - d).days)
    return out
