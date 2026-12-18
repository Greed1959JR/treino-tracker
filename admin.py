"""Admin: revisar, aprovar e excluir exercícios criados por usuários.

Faz parte do app.py (que importa este arquivo no final); ficou separado para ser mais fácil de achar.
"""
from flask import flash, redirect, render_template, request, url_for
from supabase_client import get_supabase_client

from app import (
    _normalize_exercise_name,
    admin_required,
    app,
)

@app.route("/admin/exercicios", methods=["GET"])
@admin_required
def admin_exercicios():
    """Lista exercícios pendentes e aprovados sem GIF para revisão do admin."""
    debug = {
        "service_role_ok": False,
        "pending_count": None,
        "missing_gif_count": None,
        "total_count": None,
        "error": None,
    }

    exercicios = []
    try:
        admin_sb = get_supabase_client(use_service_role=True)
        debug["service_role_ok"] = True

        try:
            total_res = admin_sb.table("exercicios").select("id", count="exact").limit(1).execute()
            debug["total_count"] = getattr(total_res, "count", None)
        except Exception:
            pass

        try:
            res = (admin_sb.table("exercicios")
                   .select("id,nome,grupo,instrucoes,gif,owner_id,criado_em,is_global,created_by,status")
                   .order("criado_em", desc=True)
                   .limit(3000)
                   .execute())
        except Exception:
            res = (admin_sb.table("exercicios")
                   .select("id,nome,grupo,instrucoes,gif,owner_id,criado_em,is_global")
                   .order("criado_em", desc=True)
                   .limit(3000)
                   .execute())
        _all_rows = res.data or []

        def _missing_gif(row):
            return not (row.get("gif") or "").strip()

        debug["pending_count"] = sum(1 for r in _all_rows if r.get("is_global") is not True)
        debug["missing_gif_count"] = sum(1 for r in _all_rows if _missing_gif(r))

        def _missing_text(value):
            return not (value or "").strip()

        filtro = (request.args.get("filter") or "").strip().lower()
        exercicios = [
            e for e in _all_rows
            if (e.get("is_global") is not True) or _missing_gif(e)
        ]
        if filtro == "pendente":
            exercicios = [e for e in exercicios if e.get("is_global") is not True]
        elif filtro == "no_gif":
            exercicios = [e for e in exercicios if _missing_gif(e)]
        elif filtro == "no_instrucao":
            exercicios = [e for e in exercicios if _missing_text(e.get("instrucoes"))]
        elif filtro == "incompleto":
            exercicios = [e for e in exercicios if _missing_gif(e) or _missing_text(e.get("instrucoes")) or _missing_text(e.get("grupo"))]
        exercicios = exercicios[:500]

    except Exception as e:
        debug["error"] = str(e)
        flash(f"Admin/Exercícios: falha ao consultar Supabase (service_role). Detalhe: {e}", "danger")

    owner_ids = sorted({e.get("owner_id") for e in exercicios if e.get("owner_id")})
    owners_map = {}
    if owner_ids and debug.get("service_role_ok"):
        try:
            admin_sb = get_supabase_client(use_service_role=True)
            pres = (admin_sb.table("perfis")
                    .select("id,nome")
                    .in_("id", owner_ids)
                    .execute())
            for p in (pres.data or []):
                owners_map[p.get("id")] = p.get("nome") or p.get("id")
        except Exception:
            pass

    grupos_all = []
    if debug.get("service_role_ok"):
        try:
            admin_sb = get_supabase_client(use_service_role=True)
            grupos_all = (admin_sb.table('grupos_musculares')
                          .select('nome')
                          .order('nome')
                          .execute()
                          .data) or []
            grupos_all = [g.get('nome') for g in grupos_all if g.get('nome')]
        except Exception:
            pass

    return render_template(
        "admin_exercicios.html",
        exercicios=exercicios,
        owners_map=owners_map,
        grupos_all=grupos_all,
        debug=debug,
        current_filter=(request.args.get("filter") or "").strip().lower(),
    )


@app.route("/admin/exercicio/<exercicio_id>/gif", methods=["POST"])
@admin_required
def admin_set_exercicio_gif(exercicio_id):
    """Define/atualiza os campos principais de um exercício no admin."""
    nome_value = (request.form.get("nome") or "").strip()
    gif_value = (request.form.get("gif") or "").strip()
    grupo_value = (request.form.get("grupo") or "").strip()
    instrucoes_value = (request.form.get("instrucoes") or "").strip()

    payload = {
        "gif": gif_value or None,
        "instrucoes": instrucoes_value or None,
    }
    if nome_value:
        payload["nome"] = nome_value
        payload["nome_normalizado"] = _normalize_exercise_name(nome_value)
    if grupo_value:
        payload["grupo"] = grupo_value

    try:
        admin_sb = get_supabase_client(use_service_role=True)
        try:
            admin_sb.table("exercicios").update(payload).eq("id", exercicio_id).execute()
        except Exception:
            payload_fallback = dict(payload)
            payload_fallback.pop("nome_normalizado", None)
            admin_sb.table("exercicios").update(payload_fallback).eq("id", exercicio_id).execute()
        flash("Exercício atualizado!", "success")
    except Exception as e:
        flash(f"Erro ao atualizar exercício: {e}", "danger")

    return redirect(url_for("admin_exercicios"))


@app.route("/admin/exercicio/<exercicio_id>/aprovar", methods=["POST"])
@admin_required
def admin_aprovar_exercicio(exercicio_id):
    """Aprova e libera um exercício pendente sem exigir GIF imediato."""
    nome_value = (request.form.get("nome") or "").strip()
    gif_value = (request.form.get("gif") or "").strip()
    grupo_value = (request.form.get("grupo") or "").strip()
    instrucoes_value = (request.form.get("instrucoes") or "").strip()

    payload = {
        "is_global": True,
        "status": "approved",
        "gif": gif_value or None,
        "instrucoes": instrucoes_value or None,
    }
    if nome_value:
        payload["nome"] = nome_value
        payload["nome_normalizado"] = _normalize_exercise_name(nome_value)
    if grupo_value:
        payload["grupo"] = grupo_value

    try:
        admin_sb = get_supabase_client(use_service_role=True)
        try:
            admin_sb.table("exercicios").update(payload).eq("id", exercicio_id).execute()
        except Exception:
            payload_fallback = dict(payload)
            payload_fallback.pop("nome_normalizado", None)
            payload_fallback.pop("status", None)
            admin_sb.table("exercicios").update(payload_fallback).eq("id", exercicio_id).execute()
        flash("Exercício aprovado!", "success")
    except Exception as e:
        flash(f"Erro ao aprovar exercício: {e}", "danger")

    return redirect(url_for("admin_exercicios"))


@app.route("/admin/exercicio/<exercicio_id>/delete", methods=["POST"])
@admin_required
def admin_delete_exercicio(exercicio_id):
    """Remove um exercício pendente criado por usuário/IA."""
    try:
        admin_sb = get_supabase_client(use_service_role=True)
        admin_sb.table("exercicios").delete().eq("id", exercicio_id).execute()
        flash("Exercício excluído.", "success")
    except Exception as e:
        flash(f"Erro ao excluir exercício: {e}", "danger")

    return redirect(url_for("admin_exercicios"))
