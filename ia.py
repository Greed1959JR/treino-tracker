"""Treino IA: a pessoa responde, vê a prévia, troca o que quiser e só então salva.

Faz parte do app.py (que importa este arquivo no final). As regras do treino ficam em
montador_treino.py e a conversa com a OpenAI em ai_coach.py.
"""
import threading

from flask import flash, jsonify, render_template, request, session, url_for

import ai_coach
import montador_treino as mt
from app import (
    _criar_treino_com,
    _exercicios_para_escolher,
    _ids_validos,
    _invalidate_treinos_cache,
    _normalize_exercise_name,
    _num,
    _rate_limit,
    app,
    ex_media,
    login_required,
    supabase,
)

# último "salvar" de cada pessoa: toque duplo ou reenvio não cria os treinos duas vezes
_SALVOS: dict = {}
_TRAVA = threading.Lock()


@app.get("/ia_treinos")
@login_required
def ia_treinos():
    return render_template("ia_treinos.html", mt=mt)


@app.post("/ia_treinos/gerar")
@login_required
def ia_treinos_gerar():
    d = request.get_json(silent=True)
    d = d if isinstance(d, dict) else {}
    p = mt.ler_pedido(d)
    evitar = [str(x) for x in d["evitar"][:60]] if isinstance(d.get("evitar"), list) else []
    uid = session["usuario_id"]
    # passou do limite? continua funcionando, só que sem gastar a IA
    usar_ia, _ = _rate_limit(f"ia:{uid}", limit=12, window_seconds=3600)
    if not usar_ia and not _rate_limit(f"ia-regras:{uid}", limit=60, window_seconds=3600)[0]:
        return jsonify({"ok": False, "error": "Muitos pedidos seguidos. Espere alguns minutos."}), 429

    base = [e for e in _exercicios_para_escolher()
            if e.get("is_global") and (e.get("status") or "approved") == "approved"]
    r = ai_coach.gerar(p, base, evitar, usar_ia)
    if not r["treinos"]:
        return jsonify({"ok": False, "error": "Não sobrou exercício com essas escolhas. Tire alguma dor ou mude o local."}), 422
    midia = {e["id"]: ex_media(e.get("gif"), e.get("nome")) for e in base if e["id"] in r["exercicios"]}
    r["exercicios"] = {i: {"nome": c["nome"], "grupo": c["grupo"],
                           "foto": midia[i].get("poster") or midia[i].get("anim") or ""}
                       for i, c in r["exercicios"].items()}
    for i, c in r.pop("novos").items():  # alguns dos que a IA cria já têm animação pronta
        m = ex_media(None, c["nome"])
        r["exercicios"][i] = {**c, "foto": m.get("poster") or ""}
    return jsonify({"ok": True, **r})


def _criar_novos(treinos) -> None:
    """Exercícios que a IA criou e a pessoa manteve: viram exercícios só dela, e o admin os vê para revisar
    e fazer a animação. Troca o id provisório ("novo-0") pelo de verdade."""
    uid, feitos = session["usuario_id"], {}
    for t in (treinos[:6] if isinstance(treinos, list) else []):
        exs = t.get("exercicios") if isinstance(t, dict) else None
        for e in (exs[:15] if isinstance(exs, list) else []):
            if not isinstance(e, dict) or not str(e.get("id")).startswith("novo-"):
                continue
            n = e.get("novo") if isinstance(e.get("novo"), dict) else {}
            nome = " ".join(str(n.get("nome") or "").replace("\x00", "").split())[:60]
            chave, passos = _normalize_exercise_name(nome), mt.limpar_passos(n.get("como"))
            if not chave or n.get("grupo") not in mt.GRUPOS_CRIADOS:
                continue
            if chave not in feitos:
                if len(feitos) >= mt.MAX_CRIADOS:
                    continue
                # já criou este antes (ou salvou duas vezes)? usa o mesmo
                ja = (supabase.table("exercicios").select("id").eq("owner_id", uid)
                      .eq("nome_normalizado", chave).limit(1).execute().data)
                feitos[chave] = (ja or supabase.table("exercicios").insert({
                    "nome": nome, "nome_normalizado": chave, "grupo": n["grupo"], "instrucoes": "\n".join(passos) or None,
                    "gif": None, "owner_id": uid, "is_global": False, "status": "pending",
                    "created_by": "ai"}).execute().data)[0]["id"]
            e["id"] = feitos[chave]


def _limpar_treinos(treinos) -> list[tuple[str, list[dict]]]:
    """O que veio da tela, conferido: só exercícios que a pessoa pode usar e números possíveis."""
    pedidos = []
    for t in (treinos[:6] if isinstance(treinos, list) else []):
        exs = t.get("exercicios") if isinstance(t, dict) else None
        itens = [e for e in exs[:15] if isinstance(e, dict) and isinstance(e.get("id"), str)] if isinstance(exs, list) else []
        if itens:
            pedidos.append((str(t.get("nome") or "").replace("\x00", "").strip()[:60] or "Treino IA", itens))
    validos = set(_ids_validos([e["id"] for _, itens in pedidos for e in itens])) if pedidos else set()
    prontos = []
    for nome, itens in pedidos:
        linhas = {}
        for e in itens:
            if e["id"] not in validos or e["id"] in linhas:
                continue
            linhas[e["id"]] = {
                "exercicio_id": e["id"],
                "series": max(1, min(10, int(_num(e.get("series")) or 3))),
                "repeticoes": max(1, min(100, int(_num(e.get("reps")) or 10))),
                "comentario": str(e.get("nota") or "").replace("\x00", "").strip()[:200] or None}
        if linhas:
            prontos.append((nome, list(linhas.values())))
    return prontos


@app.post("/ia_treinos/salvar")
@login_required
def ia_treinos_salvar():
    d = request.get_json(silent=True)
    d = d if isinstance(d, dict) else {}
    uid, ficha = session["usuario_id"], str(d.get("ficha") or "")[:60]
    destino = url_for("ver_treinos")
    try:
        _criar_novos(d.get("treinos"))
    except Exception:
        app.logger.exception("treino ia: criar exercício")
        return jsonify({"ok": False, "error": "Não consegui salvar agora. Seus treinos continuam aqui, tente de novo."}), 503
    prontos = _limpar_treinos(d.get("treinos"))
    if not prontos:
        return jsonify({"ok": False, "error": "Nenhum treino para salvar."}), 400

    with _TRAVA:
        if ficha and _SALVOS.get(uid) == ficha:
            return jsonify({"ok": True, "redirect": destino})
        if len(_SALVOS) > 500:
            _SALVOS.clear()
        _SALVOS[uid] = ficha
    criados = []
    try:
        for nome, linhas in prontos:
            criados.append(_criar_treino_com(nome, linhas))
    except Exception:
        app.logger.exception("treino ia: salvar")
        _SALVOS.pop(uid, None)
        try:  # não deixa metade dos treinos para trás
            if criados:
                supabase.table("treinos").delete().in_("id", criados).eq("usuario_id", uid).execute()
                _invalidate_treinos_cache(uid)
        except Exception:
            app.logger.exception("treino ia: desfazer")
        return jsonify({"ok": False, "error": "Não consegui salvar agora. Seus treinos continuam aqui, tente de novo."}), 503
    flash("Treino salvo! Ajuste as cargas na primeira vez." if len(criados) == 1 else
          f"{len(criados)} treinos salvos! Ajuste as cargas na primeira vez.", "success")
    return jsonify({"ok": True, "redirect": destino})
