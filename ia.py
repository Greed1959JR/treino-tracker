"""IA Treinos: gera o treino, casa os nomes com a biblioteca de exercícios e salva.

Faz parte do app.py (que importa este arquivo no final); ficou separado para ser mais fácil de achar.
"""
from ai_coach import ai_extract_count_from_text, ai_generate_workouts
from supabase_client import get_supabase_client
from flask import flash, jsonify, redirect, render_template, request, session, url_for

from app import (
    _invalidate_treinos_cache,
    _normalize_exercise_name,
    app,
    login_required,
    supabase,
)

def _rpc_find_similar_exercises(q_normalizado: str, grupo: str | None = None, limit_n: int = 5) -> list[dict]:
    """Busca candidatos parecidos usando pg_trgm no Postgres/Supabase.

    Preferimos a RPC `find_similar_exercises_v2` (que considera nome + aliases).
    Faz fallback para `find_similar_exercises` se a v2 não existir.
    Retorna lista de dicts com pelo menos: id (uuid), score (real), opcional matched_on.
    """
    q_normalizado = (q_normalizado or "").strip()
    if not q_normalizado:
        return []
    payload = {"q": q_normalizado, "limit_n": int(limit_n or 5)}
    if grupo:
        payload["grupo"] = str(grupo)

    # v2: nome + aliases
    try:
        r = supabase.rpc("find_similar_exercises_v2", payload).execute()
        return r.data or []
    except Exception:
        pass

    # fallback: só nome_normalizado
    try:
        r = supabase.rpc("find_similar_exercises", payload).execute()
        return r.data or []
    except Exception:
        return []


def _fetch_alias_norm_map() -> dict[str, str]:
    """Carrega aliases (alias_normalizado -> exercise_id) que o usuário tem acesso.

    Se a tabela não existir ou houver erro, retorna {}.
    """
    try:
        rows = (
            supabase.table("exercise_aliases")
            .select("exercise_id,alias_normalizado")
            .execute()
            .data
            or []
        )
        out: dict[str, str] = {}
        for r in rows:
            if not r:
                continue
            ex_id = r.get("exercise_id")
            an = (r.get("alias_normalizado") or "").strip()
            if ex_id and an:
                out[an] = ex_id
        return out
    except Exception:
        return {}


def _ensure_alias(exercise_id: str, alias_text: str, created_by: str = "ai") -> None:
    """Garante que um alias exista apontando para o exercício.

    - Normaliza no client para minimizar inserts ruins.
    - Usa insert e ignora erro (por unique constraint).
    """
    exercise_id = str(exercise_id or "").strip()
    alias_text = (alias_text or "").strip()
    if not exercise_id or not alias_text:
        return
    an = _normalize_exercise_name(alias_text)
    if not an:
        return
    try:
        # service_role: a tabela é só de leitura para quem usa o app
        get_supabase_client(use_service_role=True).table("exercise_aliases").insert({
            "exercise_id": exercise_id,
            "alias": alias_text,
            "alias_normalizado": an,
            "created_by": created_by,
        }).execute()
    except Exception:
        # Se já existe (unique), ou RLS bloqueou, ignore silenciosamente.
        return

def _insert_exercicio_ai(nome: str, grupo: str | None, instrucoes: str | None, owner_id: str | None) -> dict | None:
    """Insere exercício (sem GIF) com fallback caso colunas novas ainda não existam."""
    nome = (nome or "").strip()
    if not nome:
        return None
    grupo = (grupo or "").strip() or None
    instrucoes = (instrucoes or "").strip() or None

    base_payload = {
        "nome": nome,
        "grupo": grupo,
        "instrucoes": instrucoes,
        "gif": None,
        # Para não vazar para todos antes de você adicionar GIF / aprovar:
        "is_global": False,
        # Mantém compatível com a política atual (usuário criador):
        "owner_id": owner_id,
    }

    # Payload "profissional" (se as colunas existirem no banco)
    rich_payload = dict(base_payload)
    rich_payload.update({
        "status": "pending",
        "created_by": "ai",
        "nome_normalizado": _normalize_exercise_name(nome),
    })

    try:
        res = supabase.table("exercicios").insert(rich_payload).execute()
        return (res.data or [None])[0]
    except Exception:
        # fallback para bancos que ainda não rodaram a migration
        try:
            res = supabase.table("exercicios").insert(base_payload).execute()
            return (res.data or [None])[0]
        except Exception:
            return None



def _save_ia_preview_to_db(preview):
    """Salva a prévia de treinos gerada pela IA no banco.

    Regras principais:
    - Se já existir exercício com mesmo nome/alias (inclusive pendente), reaproveita.
    - Se não existir, cria pendente com created_by='ai' para revisão no admin.
    - Evita fuzzy-match agressivo para não colar exercícios novos em parecidos antigos.
    """
    if (preview or {}).get("type") != "workouts":
        return {"ok": False, "error": "no_preview", "saved": 0}

    workouts = (preview or {}).get("workouts") or []
    if not workouts:
        return {"ok": False, "error": "empty_workouts", "saved": 0}

    try:
        try:
            exercicios = (
                supabase.table("exercicios")
                .select("id,nome,grupo,nome_normalizado,status,is_global,created_by")
                .order("nome")
                .execute()
                .data
                or []
            )
        except Exception:
            exercicios = (
                supabase.table("exercicios")
                .select("id,nome,grupo,is_global")
                .order("nome")
                .execute()
                .data
                or []
            )

        alias_norm_to_id = _fetch_alias_norm_map()
        user_id = session.get("usuario_id")

        name_to_id = {}
        norm_to_id = {}
        for e in exercicios:
            if not e or not e.get("id") or not e.get("nome"):
                continue
            ex_id = e.get("id")
            nome = str(e.get("nome") or "").strip()
            if not nome:
                continue
            name_to_id[nome.lower()] = ex_id
            nn = (e.get("nome_normalizado") or "").strip() or _normalize_exercise_name(nome)
            if nn:
                norm_to_id[nn] = ex_id

        def _resolve_existing_id(nome: str, aliases: list[str] | None = None) -> str | None:
            nome = (nome or "").strip()
            if not nome:
                return None
            nn = _normalize_exercise_name(nome)
            if nn and norm_to_id.get(nn):
                return norm_to_id[nn]
            if nn and alias_norm_to_id.get(nn):
                return alias_norm_to_id[nn]
            existing_id = name_to_id.get(nome.lower())
            if existing_id:
                return existing_id
            for alias in (aliases or []):
                al = str(alias or "").strip()
                if not al:
                    continue
                an = _normalize_exercise_name(al)
                if an and norm_to_id.get(an):
                    return norm_to_id[an]
                if an and alias_norm_to_id.get(an):
                    return alias_norm_to_id[an]
                existing_id = name_to_id.get(al.lower())
                if existing_id:
                    return existing_id
            return None

        def _remember_exercicio(ex_id: str, nome: str, aliases: list[str] | None = None) -> None:
            nome = (nome or "").strip()
            if not ex_id or not nome:
                return
            name_to_id[nome.lower()] = ex_id
            nn = _normalize_exercise_name(nome)
            if nn:
                norm_to_id[nn] = ex_id
                alias_norm_to_id[nn] = ex_id
            for alias in (aliases or []):
                al = str(alias or "").strip()
                if not al:
                    continue
                an = _normalize_exercise_name(al)
                if an:
                    alias_norm_to_id[an] = ex_id

        new_ex_meta = {}
        new_exercises = (preview or {}).get("new_exercises") or []
        if isinstance(new_exercises, list):
            for ex in new_exercises:
                if not isinstance(ex, dict):
                    continue
                ex_nome = (ex.get("nome") or ex.get("name") or "").strip()
                if not ex_nome:
                    continue
                aliases = [str(al).strip() for al in (ex.get("aliases") or []) if str(al).strip()]
                ex_grupo = (ex.get("grupo") or ex.get("muscle_group") or "").strip() or None
                ex_instr = (ex.get("instrucoes") or ex.get("instructions") or "").strip() or None
                nn = _normalize_exercise_name(ex_nome)
                if not nn:
                    continue
                new_ex_meta[nn] = {
                    "grupo": ex_grupo,
                    "instrucoes": ex_instr,
                    "aliases": aliases,
                }
                existing_id = _resolve_existing_id(ex_nome, aliases)
                if existing_id:
                    _remember_exercicio(existing_id, ex_nome, aliases)
                    _ensure_alias(existing_id, ex_nome, created_by="ai")
                    for al in aliases:
                        _ensure_alias(existing_id, al, created_by="ai")
                    continue

                created = _insert_exercicio_ai(ex_nome, ex_grupo, ex_instr, owner_id=user_id)
                if created and created.get("id"):
                    ex_id = created["id"]
                    _remember_exercicio(ex_id, ex_nome, aliases)
                    for al in aliases:
                        _ensure_alias(ex_id, al, created_by="ai")

        last = supabase.table("treinos").select("ordem").eq("usuario_id", session["usuario_id"]).order("ordem", desc=True).limit(1).execute()
        last_ordem = last.data[0].get("ordem") if last.data else None
        next_ordem = (last_ordem + 1) if isinstance(last_ordem, int) else 1
        saved_count = 0

        for w in workouts:
            nome = (w.get("nome") or w.get("nome_treino") or "").strip() or f"Treino IA {saved_count+1}"
            treino_resp = supabase.table("treinos").insert({"nome": nome, "usuario_id": session["usuario_id"], "ordem": next_ordem}).execute()
            treino_id = treino_resp.data[0]["id"]
            next_ordem += 1
            ordem = 1
            for item in (w.get("exercicios") or []):
                ex_nome = (item.get("nome") or item.get("exercicio_nome") or "").strip()
                if not ex_nome:
                    continue
                nn = _normalize_exercise_name(ex_nome)
                meta = new_ex_meta.get(nn) or {}
                aliases = [str(al).strip() for al in (meta.get("aliases") or []) if str(al).strip()]
                ex_id = _resolve_existing_id(ex_nome, aliases)

                if not ex_id:
                    created = _insert_exercicio_ai(
                        ex_nome,
                        grupo=meta.get("grupo"),
                        instrucoes=meta.get("instrucoes"),
                        owner_id=session.get("usuario_id"),
                    )
                    if created and created.get("id"):
                        ex_id = created["id"]
                        _remember_exercicio(ex_id, ex_nome, aliases)
                        for al in aliases:
                            _ensure_alias(ex_id, al, created_by="ai")

                if not ex_id:
                    continue

                series = item.get("series")
                reps = item.get("reps") or item.get("repeticoes")
                comentario = item.get("observacao") or item.get("comentario")
                payload = {"treino_id": treino_id, "exercicio_id": ex_id, "ordem": ordem}
                try:
                    if series not in (None, "", "nao_sei", "não sei"):
                        payload["series"] = int(series)
                except Exception:
                    pass
                if reps not in (None, "", "nao_sei", "não sei"):
                    try:
                        payload["repeticoes"] = int(reps)
                    except Exception:
                        comentario = ((comentario or "") + (" | " if comentario else "") + f"Reps: {reps}").strip()
                if comentario:
                    payload["comentario"] = str(comentario).strip()
                supabase.table("treinos_exercicios").insert(payload).execute()
                ordem += 1
            saved_count += 1

        _invalidate_treinos_cache(session.get("usuario_id"))
        _PREVIAS.pop(session.get("usuario_id"), None)
        return {"ok": True, "saved": saved_count, "redirect": url_for("ver_treinos")}
    except Exception as e:
        app.logger.exception("Erro ao salvar prévia da IA")
        return {"ok": False, "error": str(e), "saved": 0}


# Última prévia de cada pessoa (no servidor: dentro do cookie ela passava do tamanho
# que o navegador aceita, e aí o login renovado na mesma resposta se perdia).
_PREVIAS: dict = {}


@app.route("/ia_treinos", methods=["GET", "POST"])
@login_required
def ia_treinos():
    """
    Personal IA: coleta preferências do usuário e gera 1..N treinos.
    - Se o texto do usuário não for sobre treino, não quebra: mostra mensagem amigável.
    - Treinos gerados preferem exercícios existentes, mas podem sugerir NOVOS exercícios (sem GIF) para criação.
    """
    if request.method == "POST":
        # Texto livre (pode estar vazio)
        pedido = (request.form.get("pedido") or "").strip()

        # Quantidade: pode vir do select; se vazio, tenta extrair do texto; fallback 1
        qtd_raw = (request.form.get("quantidade") or "").strip()
        qtd = None
        if qtd_raw.isdigit():
            qtd = int(qtd_raw)
        else:
            qtd = ai_extract_count_from_text(pedido)

        if not isinstance(qtd, int) or qtd < 1:
            qtd = 1
        qtd = min(qtd, 10)  # limite de segurança

        # Perfil/inputs (todos opcionais; "Não sei" vem como vazio)
        perfil = {
            "idade": (request.form.get("idade") or "").strip() or None,
            "altura_cm": (request.form.get("altura_cm") or "").strip() or None,
            "peso_kg": (request.form.get("peso_kg") or "").strip() or None,
            "gordura_percent": (request.form.get("gordura_percent") or "").strip() or None,
            "nivel": (request.form.get("nivel") or "").strip() or None,
            "objetivo": (request.form.get("objetivo") or "").strip() or None,
            "dias_semana": (request.form.get("dias_semana") or "").strip() or None,
            "tempo_min": (request.form.get("tempo_min") or "").strip() or None,
            "local": (request.form.get("local") or "").strip() or None,
            "equipamentos": (request.form.get("equipamentos") or "").strip() or None,
            "restricoes": (request.form.get("restricoes") or "").strip() or None,
            "divisao": (request.form.get("divisao") or "").strip() or None,
            "foco": (request.form.get("foco") or "").strip() or None,
        }

                # Exercícios existentes (para a IA preferir). Em bancos com coluna `status`,
        # filtramos para não incluir pendentes/rejeitados.
        try:
            exercicios = (
                supabase.table("exercicios")
                .select("id,nome,grupo,status")
                .order("nome")
                .execute()
                .data
                or []
            )
        except Exception:
            exercicios = (
                supabase.table("exercicios")
                .select("id,nome,grupo")
                .order("nome")
                .execute()
                .data
                or []
            )

        allowed = []
        for e in exercicios:
            if not e or not e.get("nome"):
                continue
            st = str(e.get("status") or "").strip().lower()
            # Se não existir coluna status, st == "" e deixamos passar
            if st and st not in ("approved", "aprovado"):
                continue
            allowed.append({"id": e["id"], "nome": e["nome"], "grupo": e.get("grupo")})

        try:
            result = ai_generate_workouts(
                pedido=pedido[:2000],
                perfil=perfil,
                allowed_exercises=allowed,
                quantidade=qtd,
            )
        except Exception:
            app.logger.exception("ia: gerar treinos")
            result = {"type": "non_workout", "message": "A IA não respondeu agora. Tente de novo em alguns minutos."}

        if len(_PREVIAS) > 200:
            _PREVIAS.clear()
        _PREVIAS[session["usuario_id"]] = result

        is_ajax = request.headers.get("X-Requested-With") == "XMLHttpRequest" or request.accept_mimetypes.best == "application/json"
        if is_ajax:
            if isinstance(result, dict) and result.get("type") == "workouts" and (result.get("workouts") or []):
                save_res = _save_ia_preview_to_db(result)
                payload = dict(result)
                payload.update(save_res)
                return jsonify(payload), (200 if save_res.get("ok") else 500)
            return jsonify(result)

        if isinstance(result, dict) and result.get("type") == "workouts" and (result.get("workouts") or []):
            save_res = _save_ia_preview_to_db(result)
            if save_res.get("ok"):
                flash(f"{save_res.get('saved', 0)} treino(s) criado(s) com a ajuda da IA!", "success")
                return redirect(save_res.get("redirect") or url_for("ver_treinos"))
            flash("A IA gerou a prévia, mas não consegui salvar os treinos.", "warning")

        return render_template("ia_treinos.html", preview=result)

    # GET
    _PREVIAS.pop(session["usuario_id"], None)
    return render_template("ia_treinos.html", preview=None)


@app.route("/ia_treinos/salvar", methods=["POST"])
@login_required
def ia_treinos_salvar():
    preview = _PREVIAS.get(session["usuario_id"]) or {}
    save_res = _save_ia_preview_to_db(preview)
    if save_res.get("ok"):
        flash(f"{save_res.get('saved', 0)} treino(s) criado(s) com a ajuda da IA!", "success")
        if request.headers.get("X-Requested-With") == "XMLHttpRequest" or request.accept_mimetypes.best == "application/json":
            return jsonify(save_res)
        return redirect(save_res.get("redirect") or url_for("ver_treinos"))

    flash("Nenhum treino para salvar. Gere um treino primeiro.", "warning")
    if request.headers.get("X-Requested-With") == "XMLHttpRequest" or request.accept_mimetypes.best == "application/json":
        return jsonify(save_res), 400
    return redirect(url_for("ia_treinos"))
