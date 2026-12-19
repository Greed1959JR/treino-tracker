"""Famílias de exercícios (variações) e duplicados a unificar.

Usado em dois lugares:
  * app.py → agrupa a biblioteca e oferece "Trocar variação" no treino.
    Se o banco já tiver as colunas `familia`/`variacao_rotulo` (migração
    sql/2026_12_variacoes.sql), elas mandam; senão usa o mapa abaixo.
  * tools/unificar_exercicios.py → grava esse mapa no banco e junta duplicados.

As chaves são o nome NORMALIZADO (minúsculo, sem acento, só letras/números),
o mesmo de `_normalize_exercise_name` no app.py.
"""
from __future__ import annotations

import re
import unicodedata


def normalizar(nome: str) -> str:
    nome = (nome or "").strip().lower()
    nome = unicodedata.normalize("NFKD", nome)
    nome = "".join(ch for ch in nome if not unicodedata.combining(ch))
    nome = re.sub(r"[^a-z0-9]+", " ", nome)
    return re.sub(r"\s+", " ", nome).strip()


# família → lista de (nome normalizado do exercício, rótulo da variação)
# A ordem define a ordem dos botões; o 1º é a variação "principal".
FAMILIAS: dict[str, list[tuple[str, str]]] = {
    "Rosca": [
        ("rosca direta", "Direta"),
        ("rosca alternada", "Alternada"),
        ("rosca martelo", "Martelo"),
        ("rosca scott", "Scott"),
        ("rosca concentrada", "Concentrada"),
        ("rosca no banco inclinada", "Inclinada"),
        ("rosca inversa", "Inversa"),
    ],
    "Supino": [
        ("supino reto", "Reto"),
        ("supino reto halter", "Reto halter"),
        ("supino inclinado", "Inclinado"),
        ("supino inclinado halter", "Inclinado halter"),
        ("supino declinado", "Declinado"),
    ],
    "Crucifixo": [
        ("crucifixo", "Reto"),
        ("crucifixo inclinado", "Inclinado"),
        ("crossover", "Crossover"),
    ],
    "Agachamento": [
        ("agachamento", "Livre"),
        ("agachamento sumo", "Sumô"),
        ("agachamento maquina", "Máquina"),
    ],
    "Flexão": [
        ("flexao de braco", "Comum"),
        ("flexao inclinada", "Inclinada"),
        ("flexao de joelhos", "De joelhos"),
    ],
    "Barra fixa": [
        ("barra fixa", "Pronada"),
        ("barra fixa supinada", "Supinada"),
    ],
    "Prancha": [
        ("prancha", "Frontal"),
        ("prancha lateral", "Lateral"),
    ],
    "Puxada": [
        ("puxada frontal", "Frontal"),
        ("puxada nuca", "Nuca"),
    ],
    "Remada": [
        ("remada baixa", "Baixa"),
        ("puxada baixa barra", "Baixa com barra"),
        ("remada curvada", "Curvada"),
        ("remada unilateral", "Unilateral"),
    ],
    "Tríceps na polia": [
        ("triceps corda", "Corda"),
        ("triceps corda na polia de costa", "Corda de costas"),
        ("triceps corda na polia de costas", "Corda de costas"),
        ("tripecs unilateral na polia", "Unilateral"),
        ("triceps unilateral na polia", "Unilateral"),
    ],
    "Panturrilha": [
        ("panturrilha em pe", "Em pé"),
        ("panturrilha", "Sentado"),
        ("panturrilha leg press", "No leg press"),
    ],
    "Elevação de ombro": [
        ("elevacao lateral", "Lateral"),
        ("elevacao frontal", "Frontal"),
    ],
    "Abdução de quadril": [
        ("cadeira abdutora", "Cadeira"),
        ("abdutora cross", "Cross"),
        ("abducao de quadril no cabo", "No cabo"),
    ],
    "Elevação de quadril": [
        ("elevacao quadril", "Bilateral"),
        ("elevacao pelvica unilateral", "Unilateral"),
    ],
    "Glúteo coice": [
        ("gluteo maquina", "Máquina"),
        ("gluteo no cross over", "No cross"),
    ],
}

# Duplicados: nome normalizado que SAI → nome normalizado que FICA.
# (Nomes repetidos com o mesmo normalizado, ex. "Puxada baixa Barra" x
#  "Puxada baixa barra", são detectados automaticamente pelo script.)
DUPLICADOS: dict[str, str] = {
    "bicpes no banco 45": "rosca no banco inclinada",
    "extensora": "cadeira extensora",
    "abdutora": "cadeira abdutora",
    "crunch": "abdominal supra",
    "encolhimento ombro": "encolhimento",
}

# índice rápido: nome normalizado → (família, rótulo, posição)
_POR_NOME: dict[str, tuple[str, str, int]] = {
    nn: (fam, rot, i) for fam, itens in FAMILIAS.items() for i, (nn, rot) in enumerate(itens)
}


def familia_de(ex: dict) -> tuple[str | None, str | None, int]:
    """(família, rótulo, ordem) de um exercício. Colunas do banco têm prioridade."""
    fam = (ex.get("familia") or "").strip() or None
    rot = (ex.get("variacao_rotulo") or "").strip() or None
    nn = (ex.get("nome_normalizado") or "").strip() or normalizar(ex.get("nome") or "")
    mapa = _POR_NOME.get(nn)
    if fam:
        return fam, rot or ex.get("nome"), mapa[2] if mapa and mapa[0] == fam else 99
    if mapa:
        return mapa[0], mapa[1], mapa[2]
    return None, None, 0


def agrupar(exs: list[dict]) -> list[dict]:
    """Agrupa uma lista de exercícios em itens para a biblioteca.

    Retorna, na ordem original da 1ª aparição, itens:
      {"familia": "Rosca", "variacoes": [ {ex..., "rotulo": "Direta"}, ... ]}
      {"familia": None,    "variacoes": [ex]}   ← exercício sem família
    Família com uma só variação vira item simples.
    """
    itens: list[dict] = []
    por_fam: dict[str, dict] = {}
    for ex in exs:
        if (ex.get("status") or "") == "merged":
            continue
        fam, rot, ordem = familia_de(ex)
        if not fam:
            itens.append({"familia": None, "variacoes": [dict(ex, rotulo=ex.get("nome"), _ordem=0)]})
            continue
        if fam not in por_fam:
            por_fam[fam] = {"familia": fam, "variacoes": []}
            itens.append(por_fam[fam])
        por_fam[fam]["variacoes"].append(dict(ex, rotulo=rot, _ordem=ordem))
    for it in itens:
        it["variacoes"].sort(key=lambda e: (e["_ordem"], e.get("nome") or ""))
        if it["familia"] and len(it["variacoes"]) == 1:
            it["familia"] = None
            it["variacoes"][0]["rotulo"] = it["variacoes"][0].get("nome")
    return itens
