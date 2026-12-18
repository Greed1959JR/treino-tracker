"""Notificação push do fim do descanso.

Como funciona:
1. O celular pede permissão e manda para cá a "inscrição" (endpoint + chaves). Guardamos em push_subscriptions.
2. Ao iniciar o descanso, a página chama /push/descanso com os segundos.
3. Agendamos um threading.Timer; quando vence, enviamos o push para as inscrições do usuário.
   (Se o descanso for pausado/zerado, a página chama /push/descanso/cancelar.)

Chaves VAPID vêm do ambiente: VAPID_PUBLIC_KEY, VAPID_PRIVATE_KEY, VAPID_SUBJECT.
Sem elas, tudo aqui fica desligado e o timer funciona normalmente (só sem push).
"""
import json
import os
import threading
import time

from flask import Blueprint, jsonify, request, session

bp = Blueprint("push_descanso", __name__)

_timers = {}          # usuario_id -> threading.Timer
_lock = threading.Lock()
_service_client = None  # definido em init()


def _pub():
    return (os.getenv("VAPID_PUBLIC_KEY") or "").strip()


def ativo():
    return bool(_pub() and (os.getenv("VAPID_PRIVATE_KEY") or "").strip())


def init(app, get_service_client):
    """Registra as rotas. get_service_client: função que devolve o cliente Supabase service-role."""
    global _service_client
    _service_client = get_service_client
    app.register_blueprint(bp)


def _uid():
    return session.get("usuario_id")


def _inscricoes(usuario_id):
    try:
        return (_service_client().table("push_subscriptions")
                .select("endpoint,p256dh,auth").eq("usuario_id", usuario_id)
                .execute().data) or []
    except Exception:
        return []


def _remover(endpoint):
    try:
        _service_client().table("push_subscriptions").delete().eq("endpoint", endpoint).execute()
    except Exception:
        pass


def enviar(usuario_id, titulo, corpo, url="/", tag="tt", ttl=120):
    """Envia push para todos os aparelhos do usuário. Retorna quantos receberam."""
    if not ativo():
        return 0
    from pywebpush import webpush, WebPushException  # import tardio: só carrega se usar

    dados = json.dumps({"title": titulo, "body": corpo, "url": url, "tag": tag})
    ok = 0
    for s in _inscricoes(usuario_id):
        try:
            webpush(
                subscription_info={"endpoint": s["endpoint"], "keys": {"p256dh": s["p256dh"], "auth": s["auth"]}},
                data=dados,
                vapid_private_key=os.getenv("VAPID_PRIVATE_KEY").strip(),
                vapid_claims={"sub": (os.getenv("VAPID_SUBJECT") or "https://treino-tracker.onrender.com").strip()},
                ttl=ttl,
                headers={"Urgency": "high"},
                timeout=10,
            )
            ok += 1
        except WebPushException as e:
            code = getattr(getattr(e, "response", None), "status_code", None)
            if code in (404, 410):  # inscrição expirou / app desinstalado
                _remover(s["endpoint"])
        except Exception:
            pass
    return ok


def _cancelar(usuario_id):
    with _lock:
        t = _timers.pop(usuario_id, None)
    if t:
        t.cancel()


# ---------------- rotas ----------------
@bp.get("/push/chave")
def chave():
    return jsonify({"ativo": ativo(), "chave": _pub()})


@bp.post("/push/inscrever")
def inscrever():
    uid = _uid()
    if not uid:
        return jsonify({"ok": False}), 401
    if not ativo():
        return jsonify({"ok": False, "error": "Push não configurado no servidor."}), 400
    d = request.get_json(silent=True) or {}
    endpoint = (d.get("endpoint") or "").strip()
    keys = d.get("keys") or {}
    if not endpoint.startswith("https://") or not keys.get("p256dh") or not keys.get("auth"):
        return jsonify({"ok": False, "error": "Inscrição inválida."}), 400
    try:
        _service_client().table("push_subscriptions").upsert({
            "usuario_id": uid, "endpoint": endpoint[:1000],
            "p256dh": str(keys["p256dh"])[:200], "auth": str(keys["auth"])[:100],
            "user_agent": (request.headers.get("User-Agent") or "")[:200],
        }, on_conflict="endpoint").execute()
    except Exception:
        return jsonify({"ok": False, "error": "Rode o SQL de push no Supabase."}), 500
    return jsonify({"ok": True})


@bp.post("/push/descanso")
def agendar_descanso():
    uid = _uid()
    if not uid:
        return jsonify({"ok": False}), 401
    if not ativo():
        return jsonify({"ok": False, "ativo": False})
    try:
        seg = float((request.get_json(silent=True) or {}).get("segundos"))
    except Exception:
        return jsonify({"ok": False}), 400
    if not (3 <= seg <= 1800):
        return jsonify({"ok": False}), 400
    _cancelar(uid)
    t = threading.Timer(seg, enviar, args=(uid, "Descanso acabou", "Bora para a próxima série!"),
                        kwargs={"tag": "tt-descanso"})
    t.daemon = True
    with _lock:
        _timers[uid] = t
    t.start()
    return jsonify({"ok": True, "termina_em": time.time() + seg})


@bp.post("/push/descanso/cancelar")
def cancelar_descanso():
    uid = _uid()
    if uid:
        _cancelar(uid)
    return jsonify({"ok": True})


@bp.post("/push/teste")
def teste():
    uid = _uid()
    if not uid:
        return jsonify({"ok": False}), 401
    n = enviar(uid, "Notificações ligadas", "Você vai ser avisado quando o descanso acabar.", tag="tt-teste")
    return jsonify({"ok": n > 0, "enviados": n})
