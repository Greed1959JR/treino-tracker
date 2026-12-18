"""Fotos de progresso (privadas).

- Arquivos no Supabase Storage, bucket PRIVADO "progresso", pasta = id do usuário.
- A foto é recomprimida aqui (JPEG, máx. 1280 px) e perde os metadados EXIF (inclusive GPS).
- Para mostrar, geramos links temporários (1 hora). Ninguém acessa sem login.
"""
import io
import uuid
from datetime import date, datetime
from zoneinfo import ZoneInfo

from flask import Blueprint, flash, jsonify, redirect, request, session, url_for

bp = Blueprint("fotos_progresso", __name__)
BUCKET = "progresso"
POSES = {"frente": "Frente", "lado": "Lado", "costas": "Costas"}
_service = None


def init(app, get_service_client):
    global _service
    _service = get_service_client
    app.register_blueprint(bp)


def _limpar_imagem(raw: bytes) -> bytes:
    from PIL import Image, ImageOps
    img = Image.open(io.BytesIO(raw))
    img = ImageOps.exif_transpose(img)          # respeita a rotação do celular
    img = img.convert("RGB")                     # descarta transparência / perfis estranhos
    img.thumbnail((1280, 1280))
    out = io.BytesIO()
    img.save(out, "JPEG", quality=82, optimize=True, progressive=True)  # sem exif => sem GPS
    return out.getvalue()


def listar(usuario_id, limite=30):
    """Fotos do usuário (mais recentes primeiro) com link temporário."""
    try:
        sb = _service()
        rows = (sb.table("fotos_progresso").select("id,data,pose,caminho")
                .eq("usuario_id", usuario_id).order("data", desc=True).order("criado_em", desc=True)
                .limit(limite).execute().data) or []
    except Exception:
        return []
    if not rows:
        return []
    try:
        links = sb.storage.from_(BUCKET).create_signed_urls([r["caminho"] for r in rows], 3600)
        por_caminho = {}
        for l in links or []:
            u = l.get("signedURL") or l.get("signedUrl") or ""
            if u and u.startswith("/"):
                u = sb.supabase_url.rstrip("/") + "/storage/v1" + u
            por_caminho[l.get("path")] = u
        for r in rows:
            r["url"] = por_caminho.get(r["caminho"], "")
            r["pose_txt"] = POSES.get(r.get("pose") or "", "")
            try:
                r["data_txt"] = date.fromisoformat(str(r["data"])[:10]).strftime("%d/%m/%y")
            except Exception:
                r["data_txt"] = str(r.get("data") or "")
    except Exception:
        for r in rows:
            r["url"] = ""
    return [r for r in rows if r.get("url")]


@bp.post("/fotos")
def enviar():
    uid = session.get("usuario_id")
    if not uid:
        return redirect(url_for("login"))
    f = request.files.get("foto")
    if not f:
        flash("Escolha uma foto.", "warning")
        return redirect(url_for("checkins") + "#fotos")
    raw = f.read(15 * 1024 * 1024 + 1)
    if len(raw) > 15 * 1024 * 1024:
        flash("Foto muito grande (máx. 15 MB).", "warning")
        return redirect(url_for("checkins") + "#fotos")
    try:
        jpg = _limpar_imagem(raw)
    except Exception:
        flash("Não consegui ler essa imagem. Tente uma foto JPG ou PNG.", "warning")
        return redirect(url_for("checkins") + "#fotos")

    pose = (request.form.get("pose") or "frente").strip()
    if pose not in POSES:
        pose = "frente"
    try:
        dia = date.fromisoformat((request.form.get("data") or "").strip()).isoformat()
    except Exception:
        dia = datetime.now(ZoneInfo("America/Sao_Paulo")).date().isoformat()

    caminho = f"{uid}/{dia}_{pose}_{uuid.uuid4().hex[:10]}.jpg"
    try:
        sb = _service()
        sb.storage.from_(BUCKET).upload(caminho, jpg, {"content-type": "image/jpeg", "x-upsert": "false"})
        sb.table("fotos_progresso").insert({"usuario_id": uid, "data": dia, "pose": pose, "caminho": caminho}).execute()
        flash("Foto salva! Só você consegue ver.", "success")
    except Exception:
        flash("Não foi possível salvar a foto agora (rode o SQL de fotos no Supabase).", "danger")
    return redirect(url_for("checkins") + "#fotos")


@bp.post("/fotos/<int:foto_id>/remover")
def remover(foto_id):
    uid = session.get("usuario_id")
    if not uid:
        return jsonify({"ok": False}), 401
    if foto_id > 2**62:
        return jsonify({"ok": False}), 404
    sb = _service()
    rows = (sb.table("fotos_progresso").select("id,caminho").eq("id", foto_id).eq("usuario_id", uid)
            .limit(1).execute().data) or []
    if not rows:
        return jsonify({"ok": False}), 404
    try:
        sb.storage.from_(BUCKET).remove([rows[0]["caminho"]])
    except Exception:
        pass
    sb.table("fotos_progresso").delete().eq("id", foto_id).eq("usuario_id", uid).execute()
    return jsonify({"ok": True})
