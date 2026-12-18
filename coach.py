"""Modo personal: painel, alunos, treinos montados para alunos, notas e convites.

Faz parte do app.py (que importa este arquivo no final); ficou separado para ser mais fácil de achar.
"""
import re
from datetime import datetime, timezone
from flask import abort, flash, redirect, render_template, request, session, url_for
from supabase_client import get_supabase_client

from app import (
    _SP_TZ,
    _coach_has_permission,
    _current_profile,
    _get_grupos_cached,
    _ids_validos,
    _sem_mesclados,
    _texto,
    _todos_exercicios_cached,
    _validate_exec_fields,
    app,
    coach_mode_required,
    login_required,
    student_mode_required,
    supabase,
)

@app.route("/perfil/modo", methods=["POST"])
@login_required
def alternar_modo_perfil():
    """Alterna entre modo Aluno e Coach (somente se is_personal=true)."""
    uid = session.get("usuario_id")
    if not uid:
        return redirect(url_for("login"))

    alvo = (request.form.get("alvo") or "").strip().lower()
    if alvo not in ("student", "coach"):
        alvo = "student"

    # Só pode entrar em coach se for personal
    prof = _current_profile()
    is_personal = bool((prof or {}).get("is_personal"))
    if alvo == "coach" and not is_personal:
        flash("Ative o modo Personal antes de usar o painel de Coach.", "warning")
        return redirect(url_for("perfil"))

    # Atualiza no banco (RLS permite apenas o próprio)
    try:
        supabase.table("perfis").update({"active_role": alvo}).eq("id", uid).execute()
    except Exception:
        flash("Não foi possível trocar o modo agora. Tente novamente.", "danger")
        return redirect(url_for("perfil"))

    flash("Modo atualizado!", "success")
    return redirect(url_for("menu"))


@app.route("/perfil/virar-coach", methods=["POST"])
@login_required
def virar_coach():
    """Ativa o usuário como personal/coach (uma vez)."""
    uid = session.get("usuario_id")
    if not uid:
        return redirect(url_for("login"))

    display = (request.form.get("personal_display_name") or "").strip()
    contact = (request.form.get("personal_contact") or "").strip()
    bio = (request.form.get("personal_bio") or "").strip()

    # validações leves
    if len(display) < 2:
        flash("Informe um nome profissional (mín. 2 caracteres).", "warning")
        return redirect(url_for("perfil"))

    payload = {
        "id": uid,
        "nome": session.get("nome") or "",
        "is_personal": True,
        "active_role": "coach",
        "personal_display_name": display,
        "personal_contact": contact or None,
        "personal_bio": bio or None,
    }

    try:
        supabase.table("perfis").upsert(payload).execute()
    except Exception:
        flash("Não foi possível ativar o modo Personal agora.", "danger")
        return redirect(url_for("perfil"))

    flash("Modo Personal ativado! Você já está no modo Personal.", "success")
    return redirect(url_for("coach_dashboard"))


@app.route("/coach")
@coach_mode_required
def coach_dashboard():
    """Dashboard do coach: lista alunos e convites pendentes."""
    coach_id = session.get("usuario_id")

    # alunos ativos
    links = (
        supabase.table("personal_student_links")
        .select("student_id,permissions,created_at")
        .eq("personal_id", coach_id)
        .is_("revoked_at", "null")
        .order("created_at", desc=True)
        .execute()
        .data
        or []
    )
    student_ids = [l.get("student_id") for l in links if l.get("student_id")]
    students_by_id = {}
    if student_ids:
        rows = (
            supabase.table("perfis")
            .select("id,nome,email_recuperacao")
            .in_("id", student_ids)
            .execute()
            .data
            or []
        )
        students_by_id = {r["id"]: r for r in rows if r.get("id")}

    # convites pendentes enviados
    invites = (
        supabase.table("personal_invites")
        .select("id,student_id,status,created_at")
        .eq("personal_id", coach_id)
        .eq("status", "pending")
        .order("created_at", desc=True)
        .execute()
        .data
        or []
    )
    invite_student_ids = [i.get("student_id") for i in invites if i.get("student_id")]
    invite_students_by_id = {}
    if invite_student_ids:
        rows = (
            supabase.table("perfis")
            .select("id,nome,email_recuperacao")
            .in_("id", invite_student_ids)
            .execute()
            .data
            or []
        )
        invite_students_by_id = {r["id"]: r for r in rows if r.get("id")}

    # contagem de notas não lidas por aluno (para badge no painel)
    unread_by_student = {}
    unread_total = 0
    try:
        notes = (
            supabase.table("personal_notes")
            .select("id,student_id")
            .eq("personal_id", coach_id)
            .is_("student_read_at", "null")
            .limit(1000)
            .execute()
            .data
            or []
        )
        for n in notes:
            sid = n.get("student_id")
            if not sid:
                continue
            unread_by_student[sid] = unread_by_student.get(sid, 0) + 1
        unread_total = sum(unread_by_student.values())
    except Exception:
        unread_by_student = {}
        unread_total = 0

    return render_template(
        "coach_dashboard.html",
        links=links,
        students_by_id=students_by_id,
        invites=invites,
        invite_students_by_id=invite_students_by_id,
        unread_by_student=unread_by_student,
        unread_total=unread_total,
    )



@app.route("/coach/notas")
@coach_mode_required
def coach_notas():
    """Central de notificações do personal (por aluno / treino / sessão)."""
    coach_id = session.get("usuario_id")
    student_filter = (request.args.get("student_id") or "").strip() or None

    # alunos vinculados
    links = (
        supabase.table("personal_student_links")
        .select("student_id,created_at,permissions")
        .eq("personal_id", coach_id)
        .is_("revoked_at", "null")
        .order("created_at", desc=True)
        .execute()
        .data
        or []
    )
    student_ids = [l.get("student_id") for l in links if l.get("student_id")]
    students_by_id = {}
    if student_ids:
        rows = (
            supabase.table("perfis")
            .select("id,nome")
            .in_("id", student_ids)
            .execute()
            .data
            or []
        )
        students_by_id = {r["id"]: r for r in rows if r.get("id")}

    # notas do personal (últimas 300)
    q = (
        supabase.table("personal_notes")
        .select("id,student_id,treino_id,sessao_id,note,created_at,student_read_at")
        .eq("personal_id", coach_id)
        .order("created_at", desc=True)
        .limit(300)
    )
    if student_filter:
        q = q.eq("student_id", student_filter)
    notes = q.execute().data or []

    # contadores por aluno (total e não lidas)
    unread_by_student = {}
    total_by_student = {}
    for n in notes:
        sid = n.get("student_id")
        if not sid:
            continue
        total_by_student[sid] = total_by_student.get(sid, 0) + 1
        if not n.get("student_read_at"):
            unread_by_student[sid] = unread_by_student.get(sid, 0) + 1

    # map treino_id -> nome
    treino_ids = sorted({n.get("treino_id") for n in notes if n.get("treino_id")})
    treinos_by_id = {}
    if treino_ids:
        rows = (
            supabase.table("treinos")
            .select("id,nome,usuario_id")
            .in_("id", treino_ids)
            .execute()
            .data
            or []
        )
        treinos_by_id = {r["id"]: r for r in rows if r.get("id")}

    # map sessao_id -> {iniciado_em, treino_id, treino_nome}
    sessao_ids = sorted({n.get("sessao_id") for n in notes if n.get("sessao_id")})
    sessoes_by_id = {}
    if sessao_ids:
        rows = (
            supabase.table("treino_sessoes")
            .select("id,iniciado_em,treino_id,usuario_id")
            .in_("id", sessao_ids)
            .execute()
            .data
            or []
        )
        # pega nomes dos treinos das sessões
        sessao_treino_ids = sorted({r.get("treino_id") for r in rows if r.get("treino_id")})
        treino_nome_by_id = {}
        if sessao_treino_ids:
            trows = (
                supabase.table("treinos")
                .select("id,nome")
                .in_("id", sessao_treino_ids)
                .execute()
                .data
                or []
            )
            treino_nome_by_id = {t["id"]: t.get("nome") for t in trows if t.get("id")}
        for r in rows:
            tid = r.get("treino_id")
            r["treino_nome"] = treino_nome_by_id.get(tid) if tid else None
            sessoes_by_id[r["id"]] = r

    # separa por tipo
    notes_treinos = [n for n in notes if n.get("treino_id")]
    notes_sessoes = [n for n in notes if n.get("sessao_id")]

    return render_template(
        "coach_notas.html",
        links=links,
        students_by_id=students_by_id,
        student_filter=student_filter,
        notes_treinos=notes_treinos,
        notes_sessoes=notes_sessoes,
        treinos_by_id=treinos_by_id,
        sessoes_by_id=sessoes_by_id,
        unread_by_student=unread_by_student,
        total_by_student=total_by_student,
    )


@app.route("/coach/invite", methods=["POST"])
@coach_mode_required
def coach_invite_student():
    """Coach envia convite para um aluno (por nome exato)."""
    coach_id = session.get("usuario_id")
    student_name = (request.form.get("student_name") or "").strip()
    if not student_name:
        flash("Informe o nome do aluno.", "warning")
        return redirect(url_for("coach_dashboard"))

    # Busca aluno por nome usando service_role (evita depender de policy e evita enumerar por client)
    try:
        admin_sb = get_supabase_client(use_service_role=True)
        res = (
            admin_sb.table("perfis")
            .select("id,nome")
            .ilike("nome", re.sub(r"([%_\\])", r"\\\1", student_name))  # "maria" acha "Maria"
            .limit(1)
            .execute()
        )
        row = (res.data or [None])[0]
    except Exception:
        row = None

    if not row:
        flash("Aluno não encontrado. Peça para ele se cadastrar com esse nome.", "danger")
        return redirect(url_for("coach_dashboard"))

    student_id = row.get("id")
    if not student_id:
        flash("Aluno inválido.", "danger")
        return redirect(url_for("coach_dashboard"))

    if student_id == coach_id:
        flash("Você não pode convidar a si mesmo.", "warning")
        return redirect(url_for("coach_dashboard"))

    # Verifica se já existe vínculo ativo
    try:
        existing = (
            supabase.table("personal_student_links")
            .select("id")
            .eq("personal_id", coach_id)
            .eq("student_id", student_id)
            .is_("revoked_at", "null")
            .limit(1)
            .execute()
            .data
            or []
        )
        if existing:
            flash("Esse aluno já está vinculado a você.", "info")
            return redirect(url_for("coach_dashboard"))
    except Exception:
        pass

    # Cria convite (RLS: personal_id=auth.uid)
    try:
        supabase.table("personal_invites").insert({
            "personal_id": coach_id,
            "student_id": student_id,
            "status": "pending",
        }).execute()
    except Exception:
        flash("Não foi possível enviar o convite agora. Tente novamente.", "danger")
        return redirect(url_for("coach_dashboard"))

    flash(f"Convite enviado para {student_name}!", "success")
    return redirect(url_for("coach_dashboard"))


@app.route("/coach/aluno/<student_id>")
@coach_mode_required
def coach_aluno(student_id):
    """Página do aluno: lista treinos do aluno."""
    coach_id = session.get("usuario_id")

    if not _coach_has_permission(student_id, "manage_workouts"):
        abort(403)

    # dados do aluno
    aluno = (
        supabase.table("perfis")
        .select("id,nome")
        .eq("id", student_id)
        .single()
        .execute()
        .data
        or {}
    )

    treinos = (
        supabase.table("treinos")
        .select("id,nome,criado_em,ordem,created_by")
        .eq("usuario_id", student_id)
        .order("ordem")
        .execute()
        .data
        or []
    )
    sessoes = []
    if _coach_has_permission(student_id, "coach_notes"):
        try:
            sessoes = (
                supabase.table("treino_sessoes")
                .select("id,treino_id,iniciado_em,finalizado_em,observacao, treinos(nome)")
                .eq("usuario_id", student_id)
                .order("iniciado_em", desc=True)
                .limit(10)
                .execute()
                .data
                or []
            )
            for s in sessoes:
                tr = s.get("treinos")
                if isinstance(tr, list):
                    s["treinos"] = tr[0] if tr else {}
                elif tr is None:
                    s["treinos"] = {}
        except Exception:
            sessoes = []

    return render_template("coach_aluno.html", aluno=aluno, treinos=treinos, sessoes=sessoes)


@app.route("/coach/aluno/<student_id>/criar-treino", methods=["GET", "POST"])
@coach_mode_required
def coach_criar_treino(student_id):
    """Coach cria um treino para um aluno (o aluno é o owner/usuario_id)."""
    coach_id = session.get("usuario_id")

    if not _coach_has_permission(student_id, "manage_workouts"):
        abort(403)

    aluno = (
        supabase.table("perfis")
        .select("id,nome")
        .eq("id", student_id)
        .single()
        .execute()
        .data
        or {}
    )

    if request.method == "POST":
        nome = _texto(request.form.get("nome"), 80)
        if not nome:
            flash("Nome do treino é obrigatório.", "warning")
            return render_template("coach_criar_treino.html", aluno=aluno), 400

        # ordem: último + 1
        try:
            ult = (
                supabase.table("treinos")
                .select("ordem")
                .eq("usuario_id", student_id)
                .order("ordem", desc=True)
                .limit(1)
                .execute()
                .data
                or []
            )
            ultima_ordem = int(ult[0].get("ordem") or 0) if ult else 0
        except Exception:
            ultima_ordem = 0

        payload = {
            "usuario_id": student_id,
            "nome": nome,
            "ordem": ultima_ordem + 1,
            "created_by": coach_id,
            "assigned_by_personal_id": coach_id,
        }

        try:
            treino = supabase.table("treinos").insert(payload).execute().data
            treino_id = (treino or [{}])[0].get("id")
        except Exception:
            app.logger.exception("coach: criar treino")
            flash("Não consegui criar o treino agora. Tente de novo.", "danger")
            return render_template("coach_criar_treino.html", aluno=aluno), 400

        flash("Treino criado! Agora adicione exercícios.", "success")
        return redirect(url_for("coach_adicionar_exercicios_treino", student_id=student_id, treino_id=treino_id))

    return render_template("coach_criar_treino.html", aluno=aluno)


@app.route("/coach/aluno/<student_id>/treino/<treino_id>/adicionar", methods=["GET"])
@coach_mode_required
def coach_adicionar_exercicios_treino(student_id, treino_id):
    """Coach adiciona exercícios ao treino do aluno."""
    if not _coach_has_permission(student_id, "manage_workouts"):
        abort(403)

    # garante que o treino realmente é do aluno
    try:
        t = (
            supabase.table("treinos")
            .select("id,usuario_id,nome")
            .eq("id", treino_id)
            .single()
            .execute()
        ).data
    except Exception:
        t = None

    if not t or t.get("usuario_id") != student_id:
        abort(404)

    grupo = (request.args.get("grupo") or "").strip()

    grupos = _get_grupos_cached()
    # globais + os criados pelo próprio coach, sem os repetidos que foram unificados
    coach_id = str(session.get("usuario_id"))
    exercicios = sorted((e for e in _sem_mesclados(_todos_exercicios_cached())
                         if e.get("is_global") or str(e.get("owner_id") or "") == coach_id),
                        key=lambda e: (e.get("nome") or "").lower())

    if grupo:
        exercicios = [e for e in exercicios if (e.get("grupo") or "") == grupo]

    return render_template(
        "coach_adicionar_exercicios_treino.html",
        treino=t,
        grupos=grupos,
        exercicios=exercicios,
        grupo_atual=grupo,
        aluno_id=student_id,
    )

@app.route("/coach/aluno/<student_id>/treino/<treino_id>/adicionar", methods=["POST"])
@coach_mode_required
def coach_adicionar_exercicios_treino_post(student_id, treino_id):
    if not _coach_has_permission(student_id, "manage_workouts"):
        abort(403)

    # garantir treino do aluno
    try:
        t = (
            supabase.table("treinos")
            .select("id,usuario_id")
            .eq("id", treino_id)
            .single()
            .execute()
        ).data
    except Exception:
        t = None
    if not t or t.get("usuario_id") != student_id:
        abort(404)

    exercicios_ids = request.form.getlist("exercicios") or []
    ja_tem = {r["exercicio_id"] for r in (supabase.table("treinos_exercicios").select("exercicio_id")
                                          .eq("treino_id", treino_id).execute().data or [])}
    marcados = _ids_validos(exercicios_ids)
    exercicios_ids = [e for e in marcados if e not in ja_tem]
    if marcados and not exercicios_ids:
        flash("Esses exercícios já estavam no treino.", "info")
        return redirect(url_for("coach_adicionar_exercicios_treino", student_id=student_id, treino_id=treino_id))
    if not exercicios_ids:
        flash("Selecione pelo menos um exercício.", "warning")
        return redirect(url_for("coach_adicionar_exercicios_treino", student_id=student_id, treino_id=treino_id))

    # ordem inicial: último + 1
    try:
        ult = (
            supabase.table("treinos_exercicios")
            .select("ordem")
            .eq("treino_id", treino_id)
            .order("ordem", desc=True)
            .limit(1)
            .execute()
            .data
            or []
        )
        ordem_atual = int(ult[0].get("ordem") or 0) if ult else 0
    except Exception:
        ordem_atual = 0

    # insere em lote
    rows = []
    for ex_id in exercicios_ids:
        ordem_atual += 1
        rows.append({
            "treino_id": treino_id,
            "exercicio_id": ex_id,
            "ordem": ordem_atual,
        })

    try:
        supabase.table("treinos_exercicios").insert(rows).execute()
        flash(f"{len(rows)} exercício(s) adicionados!", "success")
    except Exception:
        app.logger.exception("coach: adicionar exercícios")
        flash("Não consegui adicionar os exercícios agora. Tente de novo.", "danger")

    return redirect(url_for("coach_adicionar_exercicios_treino", student_id=student_id, treino_id=treino_id))


@app.route("/coach/aluno/<student_id>/vinculo/revogar", methods=["POST"])
@coach_mode_required
def coach_revogar_vinculo(student_id):
    """Coach revoga (desvincula) um aluno."""
    coach_id = session.get("usuario_id")
    if not _coach_has_permission(student_id, "manage_workouts"):
        abort(403)

    try:
        supabase.table("personal_student_links").update({
            "revoked_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat()
        }).eq("personal_id", coach_id).eq("student_id", student_id).execute()
        flash("Aluno desvinculado.", "success")
    except Exception:
        flash("Não foi possível desvincular agora.", "danger")

    return redirect(url_for("coach_dashboard"))



@app.route("/coach/aluno/<student_id>/treino/<treino_id>", methods=["GET"])
@coach_mode_required
def coach_ver_treino(student_id, treino_id):
    """Visualiza e gerencia um treino de um aluno (lista de exercícios, editar, remover, reordenar)."""
    if not _coach_has_permission(student_id, "manage_workouts"):
        abort(403)

    # treino precisa ser do aluno
    treino = (
        supabase.table("treinos")
        .select("*")
        .eq("id", treino_id)
        .eq("usuario_id", student_id)
        .single()
        .execute()
        .data
    )
    if not treino:
        abort(404)

    associados = (
        supabase.table("treinos_exercicios")
        .select("id, carga, series, repeticoes, comentario, ordem, exercicio_id, exercicios!fk_exercicio(nome, gif, grupo)")
        .eq("treino_id", treino_id)
        .order("ordem")
        .execute()
        .data
        or []
    )

    for a in associados:
        ex = a.get("exercicios")
        if isinstance(ex, list):
            a["exercicios"] = ex[0] if ex else {}
        elif ex is None:
            a["exercicios"] = {}

    aluno = (
        supabase.table("perfis")
        .select("id,nome")
        .eq("id", student_id)
        .single()
        .execute()
        .data
    ) or {"id": student_id, "nome": "Aluno"}

    notas = (
        supabase.table("personal_notes")
        .select("id,note,created_at,student_read_at")
        .eq("treino_id", treino_id)
        .order("created_at", desc=True)
        .execute()
        .data
        or []
    )

    return render_template(
        "coach_ver_treino.html",
        aluno=aluno,
        treino=treino,
        associados=associados,
        notas=notas,
    )




@app.route("/coach/aluno/<student_id>/treino/<treino_id>/duplicar", methods=["POST"])
@coach_mode_required
def coach_duplicar_treino(student_id, treino_id):
    """Duplica um treino do aluno (com todos os exercícios)."""
    if not _coach_has_permission(student_id, "manage_workouts"):
        abort(403)

    coach_id = session.get("usuario_id")

    treino = (
        supabase.table("treinos")
        .select("*")
        .eq("id", treino_id)
        .eq("usuario_id", student_id)
        .single()
        .execute()
        .data
    )
    if not treino:
        abort(404)

    associados = (
        supabase.table("treinos_exercicios")
        .select("exercicio_id,carga,series,repeticoes,comentario,ordem")
        .eq("treino_id", treino_id)
        .order("ordem")
        .execute()
        .data
        or []
    )

    # nova ordem no fim da lista de treinos do aluno
    try:
        last = (
            supabase.table("treinos")
            .select("ordem")
            .eq("usuario_id", student_id)
            .order("ordem", desc=True)
            .limit(1)
            .execute()
            .data
        )
        last_ordem = (last[0].get("ordem") if last else 0) or 0
    except Exception:
        last_ordem = 0

    data_tag = datetime.now(_SP_TZ).strftime('%d/%m')

    novo_nome = f"{treino.get('nome','Treino')} - {data_tag} (Cópia)"

    novo = (
        supabase.table("treinos")
        .insert({
            "usuario_id": student_id,
            "nome": novo_nome,
            "ordem": int(last_ordem) + 1,
            "created_by": coach_id,
            "assigned_by_personal_id": coach_id,
        })
        .execute()
        .data
    )
    if not novo:
        flash("Não foi possível duplicar o treino agora.", "danger")
        return redirect(url_for("coach_ver_treino", student_id=student_id, treino_id=treino_id))

    novo_treino_id = novo[0]["id"]

    if associados:
        payload = []
        for a in associados:
            payload.append({
                "treino_id": novo_treino_id,
                "exercicio_id": a.get("exercicio_id"),
                "carga": a.get("carga"),
                "series": a.get("series"),
                "repeticoes": a.get("repeticoes"),
                "comentario": a.get("comentario"),
                "ordem": a.get("ordem"),
            })
        try:
            supabase.table("treinos_exercicios").insert(payload).execute()
        except Exception:
            # se falhar, ainda deixa o treino duplicado sem itens
            pass

    flash("Treino duplicado com sucesso.", "success")
    return redirect(url_for("coach_ver_treino", student_id=student_id, treino_id=novo_treino_id))


@app.route("/coach/aluno/<student_id>/treino/<treino_id>/copiar", methods=["GET", "POST"])
@coach_mode_required
def coach_copiar_treino(student_id, treino_id):
    """Copia um treino de um aluno para outro(s) aluno(s) do mesmo Personal."""
    if not _coach_has_permission(student_id, "manage_workouts"):
        abort(403)

    coach_id = session.get("usuario_id")

    treino = (
        supabase.table("treinos")
        .select("*")
        .eq("id", treino_id)
        .eq("usuario_id", student_id)
        .single()
        .execute()
        .data
    )
    if not treino:
        abort(404)

    # alunos vinculados ao coach (para escolher destino)
    alunos_links = (
        supabase.table("personal_student_links")
        .select("student_id,permissions,revoked_at")
        .eq("personal_id", coach_id)
        .is_("revoked_at", "null")
        .execute()
        .data
        or []
    )
    alunos_ids = [a.get("student_id") for a in alunos_links if a.get("student_id")]
    alunos = []
    if alunos_ids:
        alunos = (
            supabase.table("perfis")
            .select("id,nome")
            .in_("id", alunos_ids)
            .execute()
            .data
            or []
        )

    aluno_origem = (
        supabase.table("perfis")
        .select("id,nome")
        .eq("id", student_id)
        .single()
        .execute()
        .data
        or {"id": student_id, "nome": "Aluno"}
    )

    if request.method == "GET":
        return render_template(
            "coach_copiar_treino.html",
            aluno_origem=aluno_origem,
            treino=treino,
            alunos=alunos,
        )

    # POST: destinos selecionados
    target_ids = request.form.getlist("target_student_ids")
    single = request.form.get("target_student_id")
    if single:
        target_ids.append(single)
    target_ids = [tid for tid in target_ids if tid]

    if not target_ids:
        flash("Selecione pelo menos um aluno de destino.", "warning")
        return redirect(url_for("coach_copiar_treino", student_id=student_id, treino_id=treino_id))

    # valida permissão em todos
    for tid in target_ids:
        if not _coach_has_permission(tid, "manage_workouts"):
            abort(403)

    associados = (
        supabase.table("treinos_exercicios")
        .select("exercicio_id,carga,series,repeticoes,comentario,ordem")
        .eq("treino_id", treino_id)
        .order("ordem")
        .execute()
        .data
        or []
    )

    data_tag = datetime.now(_SP_TZ).strftime("%d/%m")
    sucesso = []

    for target_student_id in target_ids:
        # nova ordem no fim da lista de treinos do aluno destino
        try:
            last = (
                supabase.table("treinos")
                .select("ordem")
                .eq("usuario_id", target_student_id)
                .order("ordem", desc=True)
                .limit(1)
                .execute()
                .data
                or []
            )
            last_ordem = (last[0].get("ordem") if last else 0) or 0
        except Exception:
            last_ordem = 0

        novo_nome = f"{treino.get('nome','Treino')} - {data_tag} (Copiado)"
        novo = (
            supabase.table("treinos")
            .insert({
                "usuario_id": target_student_id,
                "nome": novo_nome,
                "ordem": int(last_ordem) + 1,
                "created_by": coach_id,
                "assigned_by_personal_id": coach_id,
            })
            .execute()
            .data
        )
        if not novo:
            continue

        novo_treino_id = novo[0]["id"]

        if associados:
            rows = []
            for a in associados:
                rows.append({
                    "treino_id": novo_treino_id,
                    "exercicio_id": a.get("exercicio_id"),
                    "carga": a.get("carga"),
                    "series": a.get("series"),
                    "repeticoes": a.get("repeticoes"),
                    "comentario": a.get("comentario"),
                    "ordem": a.get("ordem"),
                })
            try:
                supabase.table("treinos_exercicios").insert(rows).execute()
            except Exception:
                # se falhar copiar exercícios, remove o treino recém criado para evitar lixo
                try:
                    supabase.table("treinos").delete().eq("id", novo_treino_id).execute()
                except Exception:
                    pass
                continue

        sucesso.append(target_student_id)

    if not sucesso:
        flash("Não foi possível copiar o treino agora.", "danger")
        return redirect(url_for("coach_ver_treino", student_id=student_id, treino_id=treino_id))

    if len(sucesso) == 1:
        flash("Treino copiado para o aluno selecionado.", "success")
    else:
        flash(f"Treino copiado para {len(sucesso)} alunos.", "success")

    return redirect(url_for("coach_ver_treino", student_id=student_id, treino_id=treino_id))
@app.route("/coach/treino/<treino_id>/notas", methods=["POST"])
@coach_mode_required
def coach_adicionar_nota_treino(treino_id):
    """Adiciona uma nota do Personal para um treino."""
    student_id = request.form.get("student_id")
    if not student_id:
        abort(400)
    if not _coach_has_permission(student_id, "manage_workouts"):
        abort(403)

    note = (request.form.get("note") or "").strip()
    if not note:
        flash("Escreva uma nota antes de salvar.", "warning")
        return redirect(url_for("coach_ver_treino", student_id=student_id, treino_id=treino_id))

    coach_id = session.get("usuario_id")

    try:
        supabase.table("personal_notes").insert({
            "personal_id": coach_id,
            "student_id": student_id,
            "treino_id": treino_id,
            "note": note,
        }).execute()
        flash("Nota salva.", "success")
    except Exception:
        flash("Não foi possível salvar a nota.", "danger")

    return redirect(url_for("coach_ver_treino", student_id=student_id, treino_id=treino_id))


@app.route("/coach/nota/<note_id>/remover", methods=["POST"])
@coach_mode_required
def coach_remover_nota(note_id):
    """Remove uma nota do Personal (treino ou sessão)."""
    redirect_url = request.form.get("redirect_url") or url_for("coach_dashboard")
    try:
        supabase.table("personal_notes").delete().eq("id", note_id).execute()
        flash("Nota removida.", "success")
    except Exception:
        flash("Não foi possível remover a nota.", "danger")
    return redirect(redirect_url)


@app.route("/coach/aluno/<student_id>/sessao/<sessao_id>", methods=["GET"])
@coach_mode_required
def coach_ver_sessao(student_id, sessao_id):
    """Visualiza sessão do aluno (resumo) e permite adicionar notas."""
    if not _coach_has_permission(student_id, "coach_notes"):
        abort(403)

    sessao = (
        supabase.table("treino_sessoes")
        .select("id,treino_id,iniciado_em,finalizado_em,observacao, treinos(nome)")
        .eq("id", sessao_id)
        .eq("usuario_id", student_id)
        .single()
        .execute()
        .data
    )
    if not sessao:
        abort(404)

    # normaliza join treinos(nome)
    tr = sessao.get("treinos")
    if isinstance(tr, list):
        sessao["treinos"] = tr[0] if tr else {}
    elif tr is None:
        sessao["treinos"] = {}

    itens = (
        supabase.table("treino_sessao_exercicios")
        .select("id, exercicio_id, carga, repeticoes, comentario, ordem, concluido, exercicios(nome,grupo)")
        .eq("sessao_id", sessao_id)
        .order("ordem")
        .execute()
        .data
        or []
    )
    for it in itens:
        ex = it.get("exercicios")
        if isinstance(ex, list):
            it["exercicios"] = ex[0] if ex else {}
        elif ex is None:
            it["exercicios"] = {}

    notas = (
        supabase.table("personal_notes")
        .select("id,note,created_at,student_read_at")
        .eq("sessao_id", sessao_id)
        .order("created_at", desc=True)
        .execute()
        .data
        or []
    )

    aluno = (
        supabase.table("perfis")
        .select("id,nome")
        .eq("id", student_id)
        .single()
        .execute()
        .data
    ) or {"id": student_id, "nome": "Aluno"}

    return render_template(
        "coach_ver_sessao.html",
        aluno=aluno,
        sessao=sessao,
        itens=itens,
        notas=notas,
    )


@app.route("/coach/sessao/<sessao_id>/notas", methods=["POST"])
@coach_mode_required
def coach_adicionar_nota_sessao(sessao_id):
    """Adiciona uma nota do Personal para uma sessão."""
    student_id = request.form.get("student_id")
    if not student_id:
        abort(400)
    if not _coach_has_permission(student_id, "coach_notes"):
        abort(403)

    note = (request.form.get("note") or "").strip()
    if not note:
        flash("Escreva uma nota antes de salvar.", "warning")
        return redirect(url_for("coach_ver_sessao", student_id=student_id, sessao_id=sessao_id))

    coach_id = session.get("usuario_id")
    try:
        supabase.table("personal_notes").insert({
            "personal_id": coach_id,
            "student_id": student_id,
            "sessao_id": sessao_id,
            "note": note,
        }).execute()
        flash("Nota salva.", "success")
    except Exception:
        flash("Não foi possível salvar a nota.", "danger")

    return redirect(url_for("coach_ver_sessao", student_id=student_id, sessao_id=sessao_id))


@app.route("/coach/treino_exercicio/<te_id>/atualizar", methods=["POST"])
@coach_mode_required
def coach_atualizar_treino_exercicio(te_id):
    """Atualiza parâmetros de um exercício dentro de um treino do aluno."""
    student_id = request.form.get("student_id")
    treino_id = request.form.get("treino_id")
    if not student_id or not treino_id:
        abort(400)

    if not _coach_has_permission(student_id, "manage_workouts"):
        abort(403)

    # Confere se o item pertence ao treino do aluno (defesa extra)
    te = (
        supabase.table("treinos_exercicios")
        .select("id,treino_id")
        .eq("id", te_id)
        .single()
        .execute()
        .data
    )
    if not te or te.get("treino_id") != treino_id:
        abort(404)

    # treino precisa ser do aluno
    t = (
        supabase.table("treinos")
        .select("id,usuario_id")
        .eq("id", treino_id)
        .single()
        .execute()
        .data
    )
    if not t or t.get("usuario_id") != student_id:
        abort(403)

    ok, carga, series, repeticoes, msg = _validate_exec_fields(
        request.form.get("carga"), request.form.get("series"), request.form.get("repeticoes"))
    if not ok:
        flash(msg, "warning")
        return redirect(url_for("coach_ver_treino", student_id=student_id, treino_id=treino_id))
    update = {
        "carga": carga,
        "repeticoes": repeticoes,
        "series": series,
        "comentario": _texto(request.form.get("comentario"), 500) or None,
    }

    try:
        supabase.table("treinos_exercicios").update(update).eq("id", te_id).execute()
        flash("Exercício atualizado!", "success")
    except Exception:
        app.logger.exception("coach: atualizar")
        flash("Não consegui atualizar agora. Tente de novo.", "danger")

    return redirect(url_for("coach_ver_treino", student_id=student_id, treino_id=treino_id))


@app.route("/coach/treino_exercicio/<te_id>/remover", methods=["POST"])
@coach_mode_required
def coach_remover_treino_exercicio(te_id):
    """Remove um exercício do treino do aluno."""
    student_id = request.form.get("student_id")
    treino_id = request.form.get("treino_id")
    if not student_id or not treino_id:
        abort(400)

    if not _coach_has_permission(student_id, "manage_workouts"):
        abort(403)

    # Confere se é mesmo do treino
    te = (
        supabase.table("treinos_exercicios")
        .select("id,treino_id")
        .eq("id", te_id)
        .single()
        .execute()
        .data
    )
    if not te or te.get("treino_id") != treino_id:
        abort(404)

    # Confere dono do treino
    t = (
        supabase.table("treinos")
        .select("id,usuario_id")
        .eq("id", treino_id)
        .single()
        .execute()
        .data
    )
    if not t or t.get("usuario_id") != student_id:
        abort(403)

    try:
        # service_role: a regra do banco só deixa o aluno apagar (dizia "removido" sem remover).
        # O vínculo, o treino e o aluno já foram conferidos acima.
        get_supabase_client(use_service_role=True).table("treinos_exercicios").delete() \
            .eq("id", te_id).eq("treino_id", treino_id).execute()
        flash("Exercício removido.", "success")
    except Exception:
        app.logger.exception("coach: remover exercicio")
        flash("Não consegui remover agora. Tente de novo.", "danger")

    return redirect(url_for("coach_ver_treino", student_id=student_id, treino_id=treino_id))


@app.route("/coach/treino/<treino_id>/mover", methods=["POST"])
@coach_mode_required
def coach_mover_exercicio_treino(treino_id):
    """Move um exercício para cima/baixo dentro do treino do aluno (swap de ordem)."""
    student_id = request.form.get("student_id")
    te_id = request.form.get("te_id")
    direction = (request.form.get("direction") or "").lower()
    if not student_id or not te_id or direction not in ("up", "down"):
        abort(400)

    if not _coach_has_permission(student_id, "manage_workouts"):
        abort(403)

    # Confere dono do treino
    t = (
        supabase.table("treinos")
        .select("id,usuario_id")
        .eq("id", treino_id)
        .single()
        .execute()
        .data
    )
    if not t or t.get("usuario_id") != student_id:
        abort(403)

    itens = (
        supabase.table("treinos_exercicios")
        .select("id,ordem")
        .eq("treino_id", treino_id)
        .order("ordem")
        .execute()
        .data
        or []
    )
    # encontra índice
    idx = next((i for i,x in enumerate(itens) if x.get("id")==te_id), None)
    if idx is None:
        abort(404)

    swap_idx = idx - 1 if direction=="up" else idx + 1
    if swap_idx < 0 or swap_idx >= len(itens):
        return redirect(url_for("coach_ver_treino", student_id=student_id, treino_id=treino_id))

    a = itens[idx]
    b = itens[swap_idx]
    ordem_a = a.get("ordem")
    ordem_b = b.get("ordem")
    if ordem_a is None or ordem_b is None:
        # fallback: reordena por index se ordem estiver nula
        for i,x in enumerate(itens, start=1):
            supabase.table("treinos_exercicios").update({"ordem": i}).eq("id", x["id"]).execute()
        return redirect(url_for("coach_ver_treino", student_id=student_id, treino_id=treino_id))

    # swap
    try:
        supabase.table("treinos_exercicios").update({"ordem": ordem_b}).eq("id", a["id"]).execute()
        supabase.table("treinos_exercicios").update({"ordem": ordem_a}).eq("id", b["id"]).execute()
    except Exception:
        app.logger.exception("coach: reordenar")
        flash("Não consegui mudar a ordem agora. Tente de novo.", "danger")

    return redirect(url_for("coach_ver_treino", student_id=student_id, treino_id=treino_id))




@app.route("/perfil/invites/<invite_id>/accept", methods=["POST"])
@login_required
@student_mode_required
def accept_invite(invite_id):
    """Aluno aceita um convite de personal."""
    student_id = session.get("usuario_id")

    # busca o convite (RLS: student_id=auth.uid)
    inv = (
        supabase.table("personal_invites")
        .select("id,personal_id,student_id,status")
        .eq("id", invite_id)
        .single()
        .execute()
        .data
        or {}
    )
    if not inv or inv.get("student_id") != student_id:
        abort(404)

    if inv.get("status") != "pending":
        flash("Esse convite já foi respondido.", "info")
        return redirect(url_for("perfil"))

    personal_id = inv.get("personal_id")

    # cria vínculo (permissions padrão)
    default_perms = {"manage_workouts": True, "view_history": False, "coach_notes": True}
    try:
        # upsert: quem já foi aluno e saiu tem um vínculo antigo, que volta a valer.
        # service_role: o aluno não pode mexer em vínculo existente; aqui o convite dele já foi conferido.
        get_supabase_client(use_service_role=True).table("personal_student_links").upsert({
            "personal_id": personal_id,
            "student_id": student_id,
            "permissions": default_perms,
            "revoked_at": None,
        }, on_conflict="personal_id,student_id").execute()
        supabase.table("personal_invites").update({
            "status": "accepted",
            "responded_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat()
        }).eq("id", invite_id).execute()
    except Exception:
        flash("Não foi possível aceitar o convite agora.", "danger")
        return redirect(url_for("perfil"))

    flash("Convite aceito! Seu personal já pode criar treinos para você.", "success")
    return redirect(url_for("perfil"))


@app.route("/perfil/invites/<invite_id>/reject", methods=["POST"])
@login_required
@student_mode_required
def reject_invite(invite_id):
    """Aluno recusa um convite de personal."""
    student_id = session.get("usuario_id")

    inv = (
        supabase.table("personal_invites")
        .select("id,student_id,status")
        .eq("id", invite_id)
        .single()
        .execute()
        .data
        or {}
    )
    if not inv or inv.get("student_id") != student_id:
        abort(404)

    if inv.get("status") != "pending":
        flash("Esse convite já foi respondido.", "info")
        return redirect(url_for("perfil"))

    try:
        supabase.table("personal_invites").update({
            "status": "rejected",
            "responded_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat()
        }).eq("id", invite_id).execute()
    except Exception:
        flash("Não foi possível recusar o convite agora.", "danger")
        return redirect(url_for("perfil"))

    flash("Convite recusado.", "success")
    return redirect(url_for("perfil"))
