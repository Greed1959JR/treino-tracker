"""Contas de progresso do usuário (sem acesso a banco: recebe listas, devolve resultados).

- e1rm(carga, reps): 1RM estimado (fórmula de Epley) = carga × (1 + reps/30)
- recordes(...): melhor carga, mais reps, maior volume e melhor 1RM por exercício
- semanas(...): treinos por semana, sequência de semanas batendo a meta
- conquistas(...): medalhas desbloqueadas / bloqueadas com progresso
"""
from __future__ import annotations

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
