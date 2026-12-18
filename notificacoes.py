"""Notificações do sino (painel lateral): o que aparece, "visto", dispensar e as ações.

Saiu do app.py para ficar mais fácil de achar e mexer. O app.py liga este módulo com
`notificacoes.instalar(app, ...)`, passando as peças que ele usa (banco, login, cache).
Os endereços e os nomes das rotas são os mesmos de antes.
"""
from __future__ import annotations

import time as _time
from datetime import datetime, timedelta, timezone

from flask import g, jsonify, render_template, request, session

# Preenchidos por instalar() (vêm do app.py)
supabase = None
login_required = None
_em_paralelo = None
_cache_fresh = None
_skip_user_context = None
_NOTIF_CACHE: dict = {}

def _safe_table_exists(table_name: str) -> bool:
    """Verifica se uma tabela existe (tentativa leve)."""
    try:
        supabase.table(table_name).select("id").limit(1).execute()
        return True
    except Exception:
        return False


def _get_notification_state(uid: str) -> dict:
    """Estado do usuário: last_seen_at e afins.
    Usa uma tabela leve 'notification_state'. Se não existir, retorna defaults.
    """
    if not uid:
        return {"last_seen_at": None}

    try:
        row = (
            supabase.table("notification_state")
            .select("usuario_id,last_seen_at")
            .eq("usuario_id", uid)
            .single()
            .execute()
        ).data
        if row:
            return row
    except Exception:
        pass
    return {"last_seen_at": None}


def _set_last_seen(uid: str):
    if not uid:
        return
    _NOTIF_CACHE.pop(uid, None)  # badge precisa refletir "visto" na hora
    try:
        supabase.table("notification_state").upsert(
            {"usuario_id": uid, "last_seen_at": datetime.utcnow().isoformat()},
            on_conflict="usuario_id",
        ).execute()
    except Exception:
        # tabela pode não existir — ignora
        return


def _dismissed_set(uid: str) -> set:
    """Todas as notificações dispensadas do usuário, numa consulta só por request
    (antes era 1 consulta por notificação)."""
    cached = getattr(g, "_tt_dismissed", None)
    if cached is not None and cached[0] == uid:
        return cached[1]
    try:
        rows = (
            supabase.table("notification_dismissals")
            .select("notif_id")
            .eq("usuario_id", uid)
            .execute()
        ).data or []
        s = {r.get("notif_id") for r in rows if r.get("notif_id")}
    except Exception:
        s = set()
    g._tt_dismissed = (uid, s)
    return s


def _is_dismissed(uid: str, notif_id: str) -> bool:
    if not uid or not notif_id:
        return False
    return notif_id in _dismissed_set(uid)


def _dismiss(uid: str, notif_id: str):
    if not uid or not notif_id:
        return
    _NOTIF_CACHE.pop(uid, None)
    try:
        supabase.table("notification_dismissals").upsert(
            {"usuario_id": uid, "notif_id": notif_id, "dismissed_at": datetime.utcnow().isoformat()},
            on_conflict="usuario_id,notif_id",
        ).execute()
    except Exception:
        return
    # mantém o conjunto do request atual coerente
    cached = getattr(g, "_tt_dismissed", None)
    if cached is not None and cached[0] == uid:
        cached[1].add(notif_id)


def _notif_prefetch(uid: str) -> dict:
    """Todas as leituras do sininho em paralelo. Falha em uma = lista vazia (como antes)."""
    def q_dismissed():
        rows = (supabase.table("notification_dismissals").select("notif_id")
                .eq("usuario_id", uid).execute()).data or []
        return {r.get("notif_id") for r in rows if r.get("notif_id")}

    def q_abertas():
        return (supabase.table("treino_sessoes").select("id,treino_id,iniciado_em,finalizado_em")
                .eq("usuario_id", uid).is_("finalizado_em", "null")
                .order("iniciado_em", desc=True).limit(10).execute()).data or []

    def q_convites():
        return (supabase.table("personal_invites").select("id,personal_id,student_id,status,created_at")
                .eq("student_id", uid).eq("status", "pending")
                .order("created_at", desc=True).limit(10).execute()).data or []

    def q_checkin():
        return (supabase.table("checkins").select("data").eq("usuario_id", uid)
                .order("data", desc=True).limit(1).execute()).data or []

    def q_finalizadas():
        return (supabase.table("treino_sessoes").select("id,treino_id,finalizado_em")
                .eq("usuario_id", uid).not_.is_("finalizado_em", "null")
                .order("finalizado_em", desc=True).limit(12).execute()).data or []

    def q_estado():
        return _get_notification_state(uid)

    r = _em_paralelo(dismissed=q_dismissed, abertas=q_abertas, convites=q_convites,
                     checkin=q_checkin, finalizadas=q_finalizadas, estado=q_estado)
    return {
        "dismissed": r["dismissed"] or set(),
        "abertas": r["abertas"] or [],
        "convites": r["convites"] or [],
        "checkin": r["checkin"] or [],
        "finalizadas": r["finalizadas"] or [],
        "estado": r["estado"] or {"last_seen_at": None},
    }


def _kg(v):
    return f"{v:g}".replace(".", ",")


def _build_notifications(uid: str, _prefetch_out: dict | None = None) -> list[dict]:
    """Monta notificações dinâmicas.
    Retorna lista de dicts: {id, title, body, created_at, actions[]}
    """
    notifs: list[dict] = []
    if not uid:
        return notifs

    now = datetime.utcnow()

    # As consultas abaixo não dependem uma da outra: rodam juntas (antes eram 6 em fila,
    # ~1,5 s a cada vez que o cache do servidor esvaziava — no Render grátis, toda hora).
    pre = _notif_prefetch(uid)
    if _prefetch_out is not None:
        _prefetch_out.update(pre)
    g._tt_dismissed = (uid, pre["dismissed"])

    # A) Treino esquecido (>= 2h)
    sessoes = pre["abertas"]

    for s in sessoes:
        iniciado = s.get("iniciado_em")
        if not iniciado:
            continue
        try:
            dt = datetime.fromisoformat(iniciado.replace("Z","+00:00")).replace(tzinfo=None)
        except Exception:
            continue
        if (now - dt) >= timedelta(hours=2):
            nid = f"unfinished:{s.get('id')}"
            if _is_dismissed(uid, nid):
                continue
            notifs.append({
                "id": nid,
                "created_at": (dt + timedelta(hours=2)).isoformat(),
                "title": "Treino não finalizado",
                "body": "Você iniciou um treino e não finalizou. Quer retomar ou finalizar?",
                "actions": [
                    {"label": "Retomar", "action": f"/sessao/{s.get('id')}", "type": "link"},
                    {"label": "Finalizar agora", "action": "/notificacoes/finalizar_sessao", "type": "post", "payload": {"sessao_id": s.get("id")}},
                    {"label": "Descartar", "action": "/notificacoes/descartar_sessao", "type": "post", "payload": {"sessao_id": s.get("id")}},
                ]
            })

    # D) Convites pendentes (aluno)
    convites = pre["convites"]

    for c in convites:
        nid = f"invite:{c.get('id')}"
        if _is_dismissed(uid, nid):
            continue
        notifs.append({
            "id": nid,
            "created_at": (c.get("created_at") or now.isoformat()),
            "title": "Convite de personal",
            "body": "Você recebeu um convite de acompanhamento.",
            "actions": [
                {"label": "Aceitar", "action": f"/perfil/invites/{c.get('id')}/accept", "type": "post", "payload": {}, "primary": True},
                {"label": "Recusar", "action": f"/perfil/invites/{c.get('id')}/reject", "type": "post", "payload": {}},
            ]
        })

    # E) Check-in atrasado (7 dias)
    last = pre["checkin"]
    if last:
        try:
            last_dt = datetime.fromisoformat(str(last[0].get("data")))
            if (now.date() - last_dt.date()).days >= 7:
                nid = "checkin:late"
                if not _is_dismissed(uid, nid):
                    notifs.append({
                        "id": nid,
                        "created_at": now.isoformat(),
                        "title": "Check-in atrasado",
                        "body": "Registre seu peso e veja o que mudou no desenho do seu corpo.",
                        "actions": [{"label": "Fazer check-in", "action": "/checkins", "type": "link", "primary": True}],
                    })
        except Exception:
            pass
    else:
        # sem nenhum check-in ainda
        nid = "checkin:first"
        if not _is_dismissed(uid, nid):
            notifs.append({
                "id": nid,
                "created_at": now.isoformat(),
                "title": "Primeiro check-in",
                "body": "Responda 5 perguntas e veja um desenho do seu corpo mudar com o treino.",
                "actions": [{"label": "Registrar", "action": "/checkins", "type": "link", "primary": True}],
            })

    # B) Progressão travada (mesma carga por 3 sessões) -> sobe um degrau de peso
    # Heurística simples: usa treino_sessao_series.
    ult_sessoes = pre["finalizadas"]

    sessao_ids = [x.get("id") for x in ult_sessoes if x.get("id")]
    if sessao_ids:
        try:
            # pega exercícios e suas séries das últimas sessões
            ex_rows = (
                supabase.table("treino_sessao_exercicios")
                .select("id,sessao_id,exercicio_id,ordem")
                .in_("sessao_id", sessao_ids)
                .execute()
            ).data or []
            ex_by_sess = {}
            for r in ex_rows:
                ex_by_sess.setdefault(r.get("sessao_id"), []).append(r)

            # séries
            tse_ids = [r.get("id") for r in ex_rows if r.get("id")]
            series_rows = []
            if tse_ids:
                series_rows = (
                    supabase.table("treino_sessao_series")
                    .select("treino_sessao_exercicio_id,carga,repeticoes,concluida")
                    .in_("treino_sessao_exercicio_id", tse_ids)
                    .execute()
                ).data or []
        except Exception:
            ex_rows = []
            series_rows = []

        series_by_tse={}
        for s in series_rows:
            series_by_tse.setdefault(s.get("treino_sessao_exercicio_id"), []).append(s)

        # agrupa por exercicio_id nas últimas sessões
        history={}
        for sess in ult_sessoes:
            sid=sess.get("id")
            for ex in ex_by_sess.get(sid, []):
                eid=ex.get("exercicio_id")
                if not eid: 
                    continue
                sets=series_by_tse.get(ex.get("id"), [])
                if not sets:
                    continue
                # max carga concluída
                cargas=[float(x.get("carga") or 0) for x in sets if x.get("concluida") is True]
                reps=[int(x.get("repeticoes") or 0) for x in sets if x.get("concluida") is True]
                if not cargas:
                    continue
                history.setdefault(eid, []).append({
                    "sessao_id": sid,
                    "treino_id": sess.get("treino_id"),
                    "max_carga": max(cargas),
                    "avg_reps": (sum(reps)/len(reps)) if reps else 0
                })

        nomes = {}
        repetidos = [e for e, h in history.items() if len(h) >= 3]
        if repetidos:
            try:
                nomes = {r["id"]: r.get("nome") for r in (supabase.table("exercicios").select("id,nome")
                                                         .in_("id", repetidos).execute()).data or []}
            except Exception:
                pass

        for eid, h in history.items():
            if len(h) < 3:
                continue
            last3=h[:3]
            c0=last3[0]["max_carga"]; c1=last3[1]["max_carga"]; c2=last3[2]["max_carga"]
            if c0>0 and c0==c1==c2:
                # reps não caíram (heurística)
                if last3[0]["avg_reps"] >= last3[1]["avg_reps"] - 0.5:
                    # mesmo passo da sugestão que aparece dentro do treino (+10% dava 110 kg para quem usa 100)
                    sug=c0 + (1 if c0 < 10 else 2 if c0 < 20 else 2.5)
                    treino_id=last3[0].get("treino_id")
                    nid=f"prog:{eid}:{treino_id}:{c0}"
                    if _is_dismissed(uid, nid):
                        continue
                    notifs.append({
                        "id": nid,
                        "created_at": now.isoformat(),
                        "title": "Hora de aumentar a carga",
                        "body": f"{nomes.get(eid) or 'Exercício'}: 3 treinos seguidos com {_kg(c0)} kg. Que tal {_kg(sug)} kg no próximo?",
                        "actions": [
                            {"label": "Aplicar sugestão", "action": "/notificacoes/aplicar_progressao", "type": "post", "payload": {"treino_id": treino_id, "exercicio_id": eid, "nova_carga": sug}, "primary": True}
                        ]
                    })

    # Ordena: mais recente primeiro
    def _sort_key(n):
        try:
            return n.get("created_at") or ""
        except Exception:
            return ""
    notifs.sort(key=_sort_key, reverse=True)
    return notifs


def _inject_notification_badge():
    uid = session.get("usuario_id")
    if not uid or _skip_user_context():
        return {"has_new_notifications": False, "notifications_count": 0}

    cached = _NOTIF_CACHE.get(uid)
    if _cache_fresh(cached):
        return dict(cached[1])

    result = _compute_notification_badge(uid)
    _NOTIF_CACHE[uid] = (_time.time(), dict(result))
    return result


def _compute_notification_badge(uid: str) -> dict:
    pre: dict = {}
    notifs = _build_notifications(uid, pre)
    count = len(notifs)

    # tem "novas" se count > 0 e last_seen_at é anterior a alguma created_at
    st = pre.get("estado") or {"last_seen_at": None}
    last_seen = st.get("last_seen_at")
    has_new = False
    if count > 0:
        if not last_seen:
            has_new = True
        else:
            try:
                last_dt = datetime.fromisoformat(str(last_seen).replace("Z","+00:00")).replace(tzinfo=None)
                # se qualquer notif for posterior ao last_seen
                for n in notifs:
                    try:
                        ndt = datetime.fromisoformat(str(n.get("created_at")).replace("Z","+00:00")).replace(tzinfo=None)
                        if ndt > last_dt:
                            has_new = True
                            break
                    except Exception:
                        continue
            except Exception:
                has_new = True

    return {"has_new_notifications": has_new, "notifications_count": count}


def notificacoes_painel():
    uid = session.get("usuario_id")
    # ao abrir, marca como visto
    _set_last_seen(uid)
    notifs = _build_notifications(uid)
    return render_template("_notificacoes_panel.html", notifs=notifs)


def notificacoes_dismiss():
    uid = session.get("usuario_id")
    data = request.get_json(silent=True) or {}
    nid = str(data.get("id") or "").strip()[:200]
    if nid:
        _dismiss(uid, nid)
    return jsonify({"ok": True})


def notificacoes_clear_all():
    uid = session.get("usuario_id")
    _set_last_seen(uid)
    # Não precisamos gravar todos como "dismiss" — last_seen resolve a bolinha.
    return jsonify({"ok": True})


def notificacoes_finalizar_sessao():
    uid = session.get("usuario_id")
    data = request.get_json(silent=True) or {}
    sid = data.get("sessao_id")
    if sid:
        supabase.table("treino_sessoes").update(
            {"finalizado_em": datetime.now(timezone.utc).isoformat()}
        ).eq("id", sid).eq("usuario_id", uid).is_("finalizado_em", "null").execute()
    return jsonify({"ok": True})


def notificacoes_descartar_sessao():
    uid = session.get("usuario_id")
    data = request.get_json(silent=True) or {}
    sid = data.get("sessao_id")
    if sid:
        # só treino ainda aberto; o banco apaga junto os exercícios e as séries dele
        supabase.table("treino_sessoes").delete().eq("id", sid).eq("usuario_id", uid) \
            .is_("finalizado_em", "null").execute()
    return jsonify({"ok": True})


def notificacoes_aplicar_progressao():
    data = request.get_json(silent=True) or {}
    treino_id = data.get("treino_id")
    exercicio_id = data.get("exercicio_id")
    try:
        nova_carga = float(data.get("nova_carga"))
    except (TypeError, ValueError):
        nova_carga = -1

    if treino_id and exercicio_id and 0 <= nova_carga <= 2000:
        # aplica no treino da lista (a regra do banco só deixa mexer nos próprios)
        supabase.table("treinos_exercicios").update(
            {"carga": nova_carga}
        ).eq("treino_id", treino_id).eq("exercicio_id", exercicio_id).execute()

    return jsonify({"ok": True})


_ROTAS = [
    ("/notificacoes/painel", "notificacoes_painel", ["GET"]),
    ("/notificacoes/dismiss", "notificacoes_dismiss", ["POST"]),
    ("/notificacoes/clear_all", "notificacoes_clear_all", ["POST"]),
    ("/notificacoes/finalizar_sessao", "notificacoes_finalizar_sessao", ["POST"]),
    ("/notificacoes/descartar_sessao", "notificacoes_descartar_sessao", ["POST"]),
    ("/notificacoes/aplicar_progressao", "notificacoes_aplicar_progressao", ["POST"]),
]


def instalar(app, *, supabase_proxy, login_required_dec, em_paralelo, cache_fresh, skip_user_context, notif_cache):
    """Liga as notificações no app: guarda as dependências e registra rotas e o selo do sino."""
    global supabase, login_required, _em_paralelo, _cache_fresh, _skip_user_context, _NOTIF_CACHE
    supabase = supabase_proxy
    login_required = login_required_dec
    _em_paralelo = em_paralelo
    _cache_fresh = cache_fresh
    _skip_user_context = skip_user_context
    _NOTIF_CACHE = notif_cache  # o mesmo dicionário do app.py (ele limpa o cache ao mudar dados)
    for url, nome, metodos in _ROTAS:
        app.add_url_rule(url, nome, login_required(globals()[nome]), methods=metodos)
    app.context_processor(_inject_notification_badge)
