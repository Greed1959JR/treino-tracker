"""Unifica exercícios duplicados e grava as famílias de variações no banco.

Por padrão SÓ MOSTRA o que faria (simulação). Nada é alterado.

  .venv\\Scripts\\python.exe tools\\unificar_exercicios.py            # simulação
  .venv\\Scripts\\python.exe tools\\unificar_exercicios.py --aplicar  # aplica
  .venv\\Scripts\\python.exe tools\\unificar_exercicios.py --desfazer # volta atrás

Antes de --aplicar, rode sql/2026_12_variacoes.sql no Supabase (SQL Editor).

O que --aplicar faz:
  1. Duplicados: os treinos e o histórico que usam o exercício repetido passam a
     usar o que fica; o repetido NÃO é apagado: fica com status='merged' e
     mesclado_em=<id do que ficou>; o nome antigo vira apelido (busca continua
     achando).
  2. Famílias: preenche `familia` e `variacao_rotulo` conforme variacoes.py.
Tudo que muda é registrado em tools/unificar_log.json → usado pelo --desfazer.
"""
from __future__ import annotations

import collections
import json
import os
import sys
from datetime import datetime

import requests
from dotenv import load_dotenv

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
from variacoes import DUPLICADOS, _POR_NOME, normalizar  # noqa: E402

load_dotenv(os.path.join(ROOT, ".env"))
BASE = os.environ["SUPABASE_URL"].rstrip("/") + "/rest/v1/"
KEY = os.environ["SUPABASE_SERVICE_ROLE_KEY"]
H = {"apikey": KEY, "Authorization": f"Bearer {KEY}", "Content-Type": "application/json"}
LOG = os.path.join(ROOT, "tools", "unificar_log.json")
REF_TABLES = ("treinos_exercicios", "treino_sessao_exercicios")
PAI = {"treinos_exercicios": "treino_id", "treino_sessao_exercicios": "sessao_id"}


# ----------------------------------------------------------------- REST
def get(table: str, params: dict | None = None) -> list[dict]:
    p = {"select": "*", "limit": "100000"}
    p.update(params or {})
    r = requests.get(BASE + table, headers=H, params=p, timeout=60)
    r.raise_for_status()
    return r.json()


def patch(table: str, ids: list[str], data: dict):
    for i in range(0, len(ids), 100):
        chunk = ids[i:i + 100]
        r = requests.patch(BASE + table, headers={**H, "Prefer": "return=minimal"},
                           params={"id": f"in.({','.join(chunk)})"}, data=json.dumps(data), timeout=60)
        r.raise_for_status()


def insert(table: str, row: dict) -> bool:
    r = requests.post(BASE + table, headers={**H, "Prefer": "return=minimal"}, data=json.dumps(row), timeout=60)
    return r.status_code in (200, 201)


# ----------------------------------------------------------------- plano
def montar_plano():
    exs = [e for e in get("exercicios") if (e.get("status") or "") != "merged"]
    refs = {t: get(t, {"select": f"id,exercicio_id,{PAI[t]}"}) for t in REF_TABLES}
    uso = collections.Counter(r["exercicio_id"] for t in REF_TABLES for r in refs[t])
    for e in exs:
        e["_nn"] = (e.get("nome_normalizado") or "").strip() or normalizar(e.get("nome"))
        e["_uso"] = uso.get(e["id"], 0)

    def melhor(rows):  # qual fica entre iguais: mais usado, com GIF, global, mais antigo
        return sorted(rows, key=lambda e: (-e["_uso"], not e.get("gif"), not e.get("is_global"),
                                           e.get("criado_em") or ""))[0]

    por_nn = collections.defaultdict(list)
    for e in exs:
        por_nn[e["_nn"]].append(e)
    canon = {nn: melhor(rows) for nn, rows in por_nn.items()}

    merges = []  # (sai, fica)
    for nn, rows in por_nn.items():               # mesmo nome normalizado
        for e in rows:
            if e is not canon[nn]:
                merges.append((e, canon[nn]))
    for sai_nn, fica_nn in DUPLICADOS.items():    # nomes diferentes, mesmo exercício
        if sai_nn in por_nn and fica_nn in canon:
            for e in por_nn[sai_nn]:
                merges.append((e, canon[fica_nn]))

    saindo = {s["id"] for s, _ in merges}
    familias = []
    for e in exs:
        if e["id"] in saindo:
            continue
        m = _POR_NOME.get(e["_nn"])
        if m and (e.get("familia") != m[0] or e.get("variacao_rotulo") != m[1]):
            familias.append((e, m[0], m[1]))
    return exs, refs, merges, familias


def mostrar(exs, refs, merges, familias):
    tem_colunas = any("familia" in e for e in exs)
    print("=" * 70)
    print("UNIFICAR DUPLICADOS")
    print("=" * 70)
    for s, f in merges:
        n = {t: sum(1 for r in refs[t] if r["exercicio_id"] == s["id"]) for t in REF_TABLES}
        gif = "  (+ copia o GIF)" if s.get("gif") and not f.get("gif") else ""
        print(f'  "{s["nome"]}" ({s["grupo"]})  ->  "{f["nome"]}" ({f["grupo"]})')
        print(f'      move {n["treinos_exercicios"]} itens de treino e {n["treino_sessao_exercicios"]} do histórico{gif}')
    print("\n" + "=" * 70)
    print("FAMÍLIAS DE VARIAÇÕES")
    print("=" * 70)
    atual = None
    for e, fam, rot in sorted(familias, key=lambda x: (x[1], _POR_NOME[x[0]["_nn"]][2])):
        if fam != atual:
            print(f"  {fam}:")
            atual = fam
        print(f'      {rot:20s} <- "{e["nome"]}"')
    print("\nresumo:", len(merges), "duplicados,", len(familias), "exercícios em famílias")
    if not tem_colunas:
        print("\n(!) As colunas novas ainda não existem no banco. Antes de --aplicar,")
        print("    rode sql/2026_12_variacoes.sql no Supabase (SQL Editor).")
    return tem_colunas


# ----------------------------------------------------------------- aplicar / desfazer
def aplicar(exs, refs, merges, familias):
    log = {"quando": datetime.now().isoformat(timespec="seconds"), "refs": [], "exercicios": []}

    def salvar_log():
        with open(LOG, "w", encoding="utf-8") as fh:
            json.dump(log, fh, ensure_ascii=False, indent=1)

    for s, f in merges:
        for t in REF_TABLES:
            # Se o mesmo treino/sessão já tem o exercício que fica, o banco não aceita
            # o exercício repetido ali. Essas linhas continuam apontando para o antigo
            # (que fica no banco, só escondido das listas) — nada é apagado.
            col = PAI[t]
            ja_tem = {r[col] for r in refs[t] if r["exercicio_id"] == f["id"]}
            pulados = [r for r in refs[t] if r["exercicio_id"] == s["id"] and r[col] in ja_tem]
            if pulados:
                print(f'  aviso: {len(pulados)} linha(s) de {t} já tinham "{f["nome"]}" no mesmo {col}; ficam como estão')
            ids = [r["id"] for r in refs[t] if r["exercicio_id"] == s["id"] and r[col] not in ja_tem]
            if ids:
                patch(t, ids, {"exercicio_id": f["id"]})
                log["refs"].append({"tabela": t, "ids": ids, "de": s["id"], "para": f["id"]})
                salvar_log()
        if s.get("gif") and not f.get("gif"):
            patch("exercicios", [f["id"]], {"gif": s["gif"]})
            log["exercicios"].append({"id": f["id"], "antes": {"gif": f.get("gif")}})
            f["gif"] = s["gif"]
        patch("exercicios", [s["id"]], {"status": "merged", "mesclado_em": f["id"]})
        log["exercicios"].append({"id": s["id"], "antes": {"status": s.get("status"), "mesclado_em": None}})
        insert("exercise_aliases", {"exercise_id": f["id"], "alias": s["nome"],
                                    "alias_normalizado": s["_nn"], "created_by": "merge"})
        salvar_log()
        print(f'  ok: "{s["nome"]}" -> "{f["nome"]}"')
    for e, fam, rot in familias:
        patch("exercicios", [e["id"]], {"familia": fam, "variacao_rotulo": rot})
        log["exercicios"].append({"id": e["id"], "antes": {"familia": e.get("familia"),
                                                           "variacao_rotulo": e.get("variacao_rotulo")}})
    salvar_log()
    print(f"\npronto. Registro salvo em {LOG}")


def desfazer():
    if not os.path.exists(LOG):
        print("Nada para desfazer (sem tools/unificar_log.json).")
        return
    with open(LOG, encoding="utf-8") as fh:
        log = json.load(fh)
    for r in reversed(log["refs"]):
        patch(r["tabela"], r["ids"], {"exercicio_id": r["de"]})
    for e in reversed(log["exercicios"]):
        patch("exercicios", [e["id"]], e["antes"])
    os.replace(LOG, LOG.replace(".json", f"_desfeito_{datetime.now():%Y%m%d%H%M%S}.json"))
    print("Desfeito. (Os apelidos criados continuam, não atrapalham.)")


def main(argv):
    if "--desfazer" in argv:
        return desfazer()
    plano = montar_plano()
    tem_colunas = mostrar(*plano)
    if "--aplicar" not in argv:
        print("\nSIMULAÇÃO: nada foi alterado. Para aplicar use --aplicar.")
        return
    if not tem_colunas:
        sys.exit("Abortado: rode o SQL primeiro.")
    if os.path.exists(LOG):
        sys.exit("Já existe tools/unificar_log.json (já aplicado). Use --desfazer antes de aplicar de novo.")
    aplicar(*plano)


if __name__ == "__main__":
    main(sys.argv[1:])
