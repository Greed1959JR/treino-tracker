# Trecho corrigido da rota /admin/exercicios

@app.route("/admin/exercicios")
@login_required
def admin_exercicios():
    if not current_user_is_admin():
        return redirect(url_for("dashboard"))

    debug = request.args.get("debug") == "1"

    try:
        admin_sb = get_admin_supabase()

        # Buscar todos não globais
        res = (admin_sb.table("exercicios")
               .select("id,nome,grupo,instrucoes,gif,owner_id,criado_em,is_global")
               .neq("is_global", True)
               .order("criado_em", desc=True)
               .limit(500)
               .execute())

        todos = res.data or []

        # Filtrar no Python (sem usar .or_)
        exercicios = [
            e for e in todos
            if not e.get("gif")
        ]

        diagnostico = None
        if debug:
            diagnostico = {
                "service_role": "OK",
                "total": len(todos),
                "pendentes": len(exercicios)
            }

        return render_template(
            "admin_exercicios.html",
            exercicios=exercicios,
            diagnostico=diagnostico
        )

    except Exception as e:
        if debug:
            return render_template(
                "admin_exercicios.html",
                exercicios=[],
                diagnostico={
                    "service_role": "OK",
                    "erro": str(e)
                }
            )
        flash("Erro ao consultar exercícios.", "error")
        return render_template("admin_exercicios.html", exercicios=[])
