from flask import Flask, render_template, request, redirect, session, url_for, abort, flash, jsonify, send_file, g
from datetime import datetime, timezone, date, timedelta
from zoneinfo import ZoneInfo

# Desenvolvimento local: carrega as variáveis do arquivo .env (se existir).
# Precisa vir ANTES de importar supabase_client, que lê as chaves na importação.
# No Render o .env não existe e as variáveis vêm do painel — nada muda lá.
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

from supabase_client import get_supabase_client
from variacoes import agrupar as agrupar_variacoes, familia_de as familia_variacao
import estatisticas
import conteudo_treino
import os
import secrets
import re
from functools import wraps
from flask_compress import Compress
from collections import defaultdict, deque

# =========================
# Rate limiting (simples, em memória)
# - Protege endpoints sensíveis (login/reset) contra brute force/abuso
# - Em produção com múltiplas instâncias, ideal usar Redis (ex: Upstash)
# =========================
_RATE_BUCKETS = defaultdict(deque)


def _client_ip() -> str:
    xff = request.headers.get('X-Forwarded-For', '')
    if xff:
        return xff.split(',')[0].strip()
    return request.remote_addr or 'unknown'


def _rate_limit(bucket: str, limit: int, window_seconds: int):
    """Retorna (allowed: bool, retry_after: int)."""
    now = datetime.now(timezone.utc).timestamp()
    q = _RATE_BUCKETS[bucket]
    # drop old
    cutoff = now - window_seconds
    while q and q[0] < cutoff:
        q.popleft()
    if len(q) >= limit:
        retry_after = int(q[0] + window_seconds - now)
        return False, max(1, retry_after)
    q.append(now)
    return True, 0

import unicodedata
from werkzeug.local import LocalProxy

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from reportlab.lib.units import cm
from reportlab.lib.utils import ImageReader
from io import BytesIO
from PIL import Image
import requests
import bcrypt
import hashlib
import base64
import json as _json

from ai_coach import ai_generate_workouts, ai_extract_count_from_text


# =========================
# Supabase (com RLS)
# - Todas as queries devem rodar com o JWT do usuário para que auth.uid() funcione.
# - Abaixo usamos um LocalProxy para manter o resto do código quase igual.
# =========================
supabase = LocalProxy(lambda: g.sb)


def _slugify_username(value: str) -> str:
    """Gera um identificador seguro (ASCII) para usar como email interno.

    - Remove acentos
    - Mantém apenas [a-z0-9._-]
    - Remove espaços
    """
    v = (value or '').strip().lower()
    v = unicodedata.normalize('NFKD', v)
    v = ''.join(ch for ch in v if not unicodedata.combining(ch))
    v = v.replace(' ', '')
    v = re.sub(r'[^a-z0-9._-]', '', v)
    return v or 'user'


def _username_to_internal_email(nome: str) -> str:
    """Converte 'nome' em um email interno válido.

    Isso permite UX de login por 'nome' sem exigir email real.
    Ex.: 'Amarildo' -> 'amarildo@treino.local'
    """
    base = _slugify_username(nome)
    return f"{base}@treino.local"


# =========================
# Supabase Auth via REST (evita dependência de nomes de métodos no supabase-py)
# =========================
_SUPABASE_URL = (os.getenv("SUPABASE_URL") or "").strip().rstrip("/")
_SUPABASE_ANON_KEY = (os.getenv("SUPABASE_ANON_KEY") or os.getenv("SUPABASE_KEY") or "").strip()
_SUPABASE_SERVICE_ROLE_KEY = (os.getenv("SUPABASE_SERVICE_ROLE_KEY") or "").strip()
RESEND_API_KEY = (os.getenv("RESEND_API_KEY") or "").strip()


def _auth_headers():
    if not _SUPABASE_URL:
        raise RuntimeError("SUPABASE_URL não configurada.")
    if not _SUPABASE_ANON_KEY:
        raise RuntimeError("SUPABASE_ANON_KEY (ou SUPABASE_KEY) não configurada.")
    return {
        "apikey": _SUPABASE_ANON_KEY,
        "Authorization": f"Bearer {_SUPABASE_ANON_KEY}",
        "Content-Type": "application/json",
    }

def _auth_admin_headers():
    if not _SUPABASE_URL:
        raise RuntimeError("SUPABASE_URL não configurada.")
    if not _SUPABASE_SERVICE_ROLE_KEY:
        raise RuntimeError("SUPABASE_SERVICE_ROLE_KEY não configurada.")
    return {
        "apikey": _SUPABASE_SERVICE_ROLE_KEY,
        "Authorization": f"Bearer {_SUPABASE_SERVICE_ROLE_KEY}",
        "Content-Type": "application/json",
    }


def _resend_send_email(to_email: str, subject: str, html: str):
    """Envia email via Resend HTTP API.

    Requer RESEND_API_KEY no ambiente (pode ser a mesma key usada no SMTP).
    """
    if not RESEND_API_KEY:
        raise RuntimeError("RESEND_API_KEY não configurada no ambiente.")

    r = requests.post(
        "https://api.resend.com/emails",
        headers={"Authorization": f"Bearer {RESEND_API_KEY}", "Content-Type": "application/json"},
        json={
            "from": os.getenv("RESEND_FROM", "no-reply@resend.dev"),
            "to": [to_email],
            "subject": subject,
            "html": html,
        },
        timeout=30,
    )
    return r





def _auth_signup(email: str, password: str, *, nome: str):
    url = f"{_SUPABASE_URL}/auth/v1/signup"
    r = requests.post(url, headers=_auth_headers(), json={
        "email": email,
        "password": password,
        "data": {"nome": nome},
    }, timeout=30)
    return r


def _auth_signin(email: str, password: str):
    url = f"{_SUPABASE_URL}/auth/v1/token?grant_type=password"
    r = requests.post(url, headers=_auth_headers(), json={
        "email": email,
        "password": password,
    }, timeout=30)
    return r

# =========================
# Refresh de sessão (evita cair quando o JWT expira)
# =========================

def _jwt_get_exp(access_token: str) -> int | None:
    """Extrai o campo 'exp' (epoch seconds) de um JWT sem validar assinatura.

    Usado apenas para saber se precisamos renovar o token.
    """
    try:
        parts = (access_token or '').split('.')
        if len(parts) < 2:
            return None
        payload_b64 = parts[1]
        # base64 urlsafe sem padding
        padding = '=' * (-len(payload_b64) % 4)
        payload = base64.urlsafe_b64decode(payload_b64 + padding)
        data = _json.loads(payload.decode('utf-8'))
        exp = data.get('exp')
        return int(exp) if exp is not None else None
    except Exception:
        return None


def _auth_refresh(refresh_token: str):
    """Renova o access_token usando refresh_token (Supabase Auth REST).

    POST /auth/v1/token?grant_type=refresh_token
    """
    url = f"{_SUPABASE_URL}/auth/v1/token?grant_type=refresh_token"
    r = requests.post(url, headers=_auth_headers(), json={
        'refresh_token': refresh_token,
    }, timeout=30)
    return r


def _ensure_fresh_session_tokens():
    """Renova tokens se estiverem perto de expirar.

    - Se faltar <= 2 minutos para expirar, tenta refresh.
    - Se falhar, limpa a sessão (força login).
    """
    access_token = session.get('access_token')
    refresh_token = session.get('refresh_token')
    if not access_token or not refresh_token:
        return

    exp = _jwt_get_exp(access_token)
    if not exp:
        return

    now = int(datetime.now(timezone.utc).timestamp())
    # renova se estiver para expirar nos próximos 120s
    if exp - now > 120:
        return

    r = _auth_refresh(refresh_token)
    if r.status_code >= 400:
        # sessão inválida/expirada -> força login
        session.clear()
        return

    payload = r.json() or {}
    new_access = payload.get('access_token')
    new_refresh = payload.get('refresh_token') or refresh_token
    if new_access:
        session['access_token'] = new_access
        session['refresh_token'] = new_refresh




def _auth_recover(email: str):
    url = f"{_SUPABASE_URL}/auth/v1/recover"
    r = requests.post(url, headers=_auth_headers(), json={"email": email}, timeout=30)
    return r

def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'usuario_id' not in session:
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated_function





# =========================
# Admin (acesso exclusivo)
# =========================

def _is_admin() -> bool:
    """Define quem é admin usando somente ADMIN_USER_ID."""
    admin_user_id = (os.getenv("ADMIN_USER_ID") or "").strip()
    uid = session.get("usuario_id")
    return bool(admin_user_id and uid and uid == admin_user_id)


def admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'usuario_id' not in session:
            return redirect(url_for('login'))
        if not _is_admin():
            abort(403)
        return f(*args, **kwargs)
    return decorated_function


# =========================
# Perfis / Papéis (Aluno x Coach)
# =========================

def _current_user_id() -> str | None:
    return session.get("usuario_id")

def _current_profile() -> dict:
    """Perfil carregado no request (ver _load_current_profile)."""
    return getattr(g, "profile", None) or {}

def _is_personal() -> bool:
    return bool(_current_profile().get("is_personal"))

def _active_role() -> str:
    return (_current_profile().get("active_role") or "student").strip().lower()

def _is_coach_mode() -> bool:
    return _is_personal() and _active_role() == "coach"

def _ensure_role_allowed():
    """Normaliza o papel ativo em memória (evita estado inválido)."""
    p = _current_profile()
    if not p:
        return
    role = (p.get("active_role") or "student").strip().lower()
    if role == "coach" and not p.get("is_personal"):
        p["active_role"] = "student"
    elif role not in ("student", "coach"):
        p["active_role"] = "student"

def coach_mode_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not _current_user_id():
            return redirect(url_for("login"))
        if not _is_coach_mode():
            abort(403)
        return f(*args, **kwargs)
    return decorated

def student_mode_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not _current_user_id():
            return redirect(url_for("login"))
        if _active_role() != "student":
            abort(403)
        return f(*args, **kwargs)
    return decorated

def _coach_has_permission(student_id: str, perm_key: str = "manage_workouts") -> bool:
    """Verifica vínculo ativo e permissão do coach sobre um aluno.

    Requer RLS na tabela personal_student_links:
    - coach consegue ler linhas onde personal_id = auth.uid()
    """
    coach_id = _current_user_id()
    if not coach_id or not student_id:
        return False
    try:
        row = (supabase.table("personal_student_links")
            .select("permissions,revoked_at")
            .eq("personal_id", coach_id)
            .eq("student_id", student_id)
            .is_("revoked_at", "null")
            .single()
            .execute()
        ).data or {}
        perms = row.get("permissions") or {}
        return bool(perms.get(perm_key))
    except Exception:
        return False
def assert_treino_owner(treino_id: str):
    """Garante acesso ao treino.

    - Dono do treino (treinos.usuario_id == auth.uid()) sempre tem acesso.
    - Em modo Coach, permite acesso se existir vínculo ativo com permissão
      'manage_workouts' entre coach e o aluno dono do treino.
    """
    usuario_id = session.get("usuario_id")
    if not usuario_id:
        return redirect(url_for("login"))

    try:
        row = (
            supabase.table("treinos")
            .select("id,usuario_id")
            .eq("id", treino_id)
            .single()
            .execute()
        ).data
    except Exception:
        row = None

    if not row:
        abort(404)

    owner_id = row.get("usuario_id")
    if owner_id == usuario_id:
        return

    # Coach pode editar treino do aluno se autorizado
    if _is_coach_mode() and _coach_has_permission(owner_id, "manage_workouts"):
        return

    abort(403)


def assert_te_owner(te_id: str):
    """Garante acesso a um item de treinos_exercicios.

    Regras iguais ao assert_treino_owner, derivando o treino_id do item.
    """
    usuario_id = session.get("usuario_id")
    if not usuario_id:
        return redirect(url_for("login"))

    try:
        te = (
            supabase.table("treinos_exercicios")
            .select("treino_id")
            .eq("id", te_id)
            .single()
            .execute()
        ).data
    except Exception:
        te = None

    if not te:
        abort(404)

    treino_id = te.get("treino_id")
    if not treino_id:
        abort(404)

    # Reaproveita a regra de acesso do treino
    assert_treino_owner(treino_id)


def assert_sessao_owner(sessao_id: str):
    """
    Garante que a sessão pertence ao usuário logado.
    """
    usuario_id = session.get("usuario_id")
    if not usuario_id:
        return redirect(url_for("login"))

    s = supabase.table("treino_sessoes") \
        .select("id") \
        .eq("id", sessao_id) \
        .eq("usuario_id", usuario_id) \
        .single() \
        .execute()

    if not s or not s.data:
        abort(403)


def assert_sessao_exercicio_owner(sxe_id: str):
    """
    Garante que um item de treino_sessao_exercicios pertence a uma sessão do usuário.
    """
    usuario_id = session.get("usuario_id")
    if not usuario_id:
        return redirect(url_for("login"))

    sxe = supabase.table("treino_sessao_exercicios") \
        .select("sessao_id") \
        .eq("id", sxe_id) \
        .single() \
        .execute()

    if not sxe or not sxe.data:
        abort(404)

    sessao_id = sxe.data["sessao_id"]

    s = supabase.table("treino_sessoes") \
        .select("id") \
        .eq("id", sessao_id) \
        .eq("usuario_id", usuario_id) \
        .single() \
        .execute()

    if not s or not s.data:
        abort(403)



app = Flask(__name__)

# =========================
# Configuracao de sessao/seguranca
# =========================
# NUNCA deixe secret_key hardcoded em producao.
# Configure FLASK_SECRET_KEY no Render/GitHub secrets.
app.secret_key = os.getenv("FLASK_SECRET_KEY")
if (os.getenv("FLASK_ENV") == "production" or os.getenv("RENDER") == "true") and not app.secret_key:
    raise RuntimeError("FLASK_SECRET_KEY nao configurada em producao")
if not app.secret_key:
    app.secret_key = os.urandom(32)
app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(days=int(os.getenv("SESSION_LIFETIME_DAYS","14")))

# Sessao server-side (evita estourar cookie e reduz risco de vazamento de tokens)
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE=os.getenv("SESSION_COOKIE_SAMESITE", "Lax"),
)
# Se estiver em producao, force Secure (HTTPS)
if os.getenv("FLASK_ENV") == "production" or os.getenv("RENDER") == "true":
    app.config["SESSION_COOKIE_SECURE"] = True


# Habilita compressão gzip/br (reduz tempo de transferência do HTML)

# =========================
# Security headers (produção)
# =========================
@app.after_request
def _set_security_headers(resp):
    # Evita MIME sniffing
    resp.headers.setdefault('X-Content-Type-Options', 'nosniff')
    # Clickjacking
    resp.headers.setdefault('X-Frame-Options', 'DENY')
    # Referrer
    resp.headers.setdefault('Referrer-Policy', 'strict-origin-when-cross-origin')
    # Permissões
    resp.headers.setdefault('Permissions-Policy', 'geolocation=(), microphone=(), camera=()')

    # CSP (mantém compatibilidade com inline scripts/Bootstrap)
    csp = [
        "default-src 'self'",
        "img-src 'self' data: blob: https:",
        "font-src 'self' https://fonts.gstatic.com data:",
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com https://cdn.jsdelivr.net",
        "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net",
        "connect-src 'self' https://*.supabase.co https://cdn.jsdelivr.net",
        "frame-ancestors 'none'",
        "base-uri 'self'",
    ]
    resp.headers.setdefault('Content-Security-Policy', '; '.join(csp))

    # HSTS apenas em HTTPS
    if request.is_secure or (os.getenv('FLASK_ENV') == 'production' or os.getenv('RENDER') == 'true'):
        resp.headers.setdefault('Strict-Transport-Security', 'max-age=31536000; includeSubDomains; preload')

    return resp

Compress(app)


# =========================
# Sessao server-side + CSRF
# - Evita gravar tokens (JWT/refresh) no cookie do browser
# - Adiciona protecao CSRF em todos os POST/PUT/PATCH/DELETE
# =========================

def _get_csrf_token() -> str:
    token = session.get('csrf_token')
    if not token:
        token = secrets.token_urlsafe(32)
        session['csrf_token'] = token
    return token

@app.context_processor
def _inject_csrf():
    return {'csrf_token': _get_csrf_token}

def _csrf_validate_or_400():
    expected = session.get('csrf_token')
    if not expected:
        # Gera um token para a sessao; evita falso-positivo em primeiro request
        expected = _get_csrf_token()
    provided = request.headers.get('X-CSRF-Token') or request.form.get('csrf_token')
    if not provided or not secrets.compare_digest(str(provided), str(expected)):
        abort(400)

@app.before_request
def _csrf_protect():
    # Protege qualquer request que muda estado
    if request.method in ('POST', 'PUT', 'PATCH', 'DELETE'):
        _csrf_validate_or_400()


# =========================
# Medição de desempenho (opcional): TT_PERF_LOG=1 no .env
# Loga, por página: tempo total e quantas chamadas HTTP foram feitas ao Supabase.
# =========================
if os.getenv("TT_PERF_LOG") == "1":
    import time as _perf_time
    import httpx as _perf_httpx

    _orig_httpx_send = _perf_httpx.Client.send

    def _counting_send(self, request_, *a, **kw):
        t0 = _perf_time.perf_counter()
        try:
            return _orig_httpx_send(self, request_, *a, **kw)
        finally:
            try:
                g._perf_calls = getattr(g, "_perf_calls", 0) + 1
                g._perf_http_ms = getattr(g, "_perf_http_ms", 0.0) + (_perf_time.perf_counter() - t0) * 1000
            except RuntimeError:
                pass  # fora de um request

    _perf_httpx.Client.send = _counting_send

    @app.before_request
    def _perf_start():
        g._perf_t0 = _perf_time.perf_counter()

    @app.after_request
    def _perf_end(resp):
        if not request.path.startswith("/static") and hasattr(g, "_perf_t0"):
            total = (_perf_time.perf_counter() - g._perf_t0) * 1000
            app.logger.warning("[perf] %s %s -> %d | %.0f ms | supabase: %d chamadas, %.0f ms%s",
                               request.method, request.path, resp.status_code, total,
                               getattr(g, "_perf_calls", 0), getattr(g, "_perf_http_ms", 0.0),
                               " (prefetch)" if request.headers.get("X-Prefetch") else "")
        return resp



@app.before_request
def _attach_supabase_client_to_request():
    """Cria um client do Supabase por request.

    - Se o usuário estiver logado, usa o access_token (JWT) e o RLS passa a valer.
    - Se não estiver logado, usa ANON (bom para login/cadastro/reset).
    """
    # renova access_token se estiver perto de expirar
    _ensure_fresh_session_tokens()

    access_token = session.get("access_token")
    g.sb = get_supabase_client(access_token)


# =========================
# Cache curto por usuário (perfil + notificações)
# - Antes: TODA página fazia ~8-10 consultas ao Supabase só para perfil e
#   notificações (~2 s por página). Agora isso fica em memória por até 60 s.
# - Qualquer ação que altera dados (POST/PUT/PATCH/DELETE) do usuário apaga o
#   cache dele na hora, então nada fica desatualizado depois de uma ação.
# - Em gunicorn com vários workers, cada worker tem seu cache (ok: TTL curto).
# =========================
import time as _time
_USER_CACHE_TTL = int(os.getenv("USER_CACHE_TTL", "60"))
_PROFILE_CACHE: dict = {}   # uid -> (ts, row)
_NOTIF_CACHE: dict = {}     # uid -> (ts, {"has_new_notifications":..., "notifications_count":...})


def _invalidate_user_cache(uid):
    if uid:
        _PROFILE_CACHE.pop(uid, None)
        _NOTIF_CACHE.pop(uid, None)


def _cache_fresh(entry):
    return entry is not None and (_time.time() - entry[0]) <= _USER_CACHE_TTL


@app.after_request
def _cache_static_versionado(resp):
    # style.css?v=... nunca muda com o mesmo endereço: o celular pode guardar por 1 ano
    # (não precisa nem perguntar ao servidor, o que acelera muito no Render grátis).
    if request.path.startswith("/static/") and request.args.get("v") and resp.status_code == 200:
        resp.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    return resp


@app.after_request
def _invalidate_user_cache_on_write(resp):
    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        _invalidate_user_cache(session.get("usuario_id"))
    return resp


def _skip_user_context() -> bool:
    """Requests que não renderizam páginas não precisam de perfil/notificações."""
    p = request.path or ""
    return p.startswith("/static/") or p in ("/sw.js", "/favicon.ico", "/manifest.webmanifest")


@app.before_request
def _load_current_profile():
    """Carrega o perfil do usuário logado (public.perfis) para o request.

    Mantemos isso em g.profile para:
    - controlar menu (Aluno x Coach)
    - controlar permissões do Coach
    """
    g.profile = None
    uid = session.get("usuario_id")
    if not uid or _skip_user_context():
        return

    cached = _PROFILE_CACHE.get(uid)
    if _cache_fresh(cached):
        g.profile = dict(cached[1])
        if g.profile.get("nome"):
            session["nome"] = g.profile["nome"]
        return

    try:
        row = (
            supabase.table("perfis")
            .select(
                "id,nome,email_recuperacao,is_personal,active_role,"
                "personal_display_name,personal_bio,personal_contact"
            )
            .eq("id", uid)
            .single()
            .execute()
        ).data or {}
    except Exception:
        row = {}

    if not row:
        row = {"id": uid, "nome": session.get("nome") or ""}

    # Normaliza campos
    row["is_personal"] = bool(row.get("is_personal"))
    role = (row.get("active_role") or "student").strip().lower()
    if role not in ("student", "coach"):
        role = "student"
    if role == "coach" and not row["is_personal"]:
        role = "student"
    row["active_role"] = role

    # Sincroniza nome em sessão (usado em várias telas)
    if row.get("nome"):
        session["nome"] = row["nome"]

    _PROFILE_CACHE[uid] = (_time.time(), dict(row))
    g.profile = row



@app.context_processor
def _inject_current_profile():
    return {
        "current_profile": getattr(g, "profile", None),
        "unread_notes_count": getattr(g, "unread_notes_count", 0),
        "coach_unread_total": getattr(g, "coach_unread_total", 0),
        "is_admin_user": _is_admin(),
    }

# =========================
# Filtros/Jinja: datas no padrão BR (DD/MM/AAAA HH:MM) e fuso de São Paulo
# =========================
_SP_TZ = ZoneInfo("America/Sao_Paulo")

def _dt_br(value) -> str:
    """Converte string ISO (Supabase) / datetime para 'DD/MM/AAAA HH:MM' em America/Sao_Paulo."""
    if not value:
        return "-"

    dt = None
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, str):
        v = value.strip()
        # Supabase às vezes vem com 'Z'
        if v.endswith("Z"):
            v = v[:-1] + "+00:00"
        try:
            dt = datetime.fromisoformat(v)
        except ValueError:
            return value  # fallback: mostra como veio
    else:
        return str(value)

    # Se vier sem tz, assume UTC
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)

    dt_sp = dt.astimezone(_SP_TZ)
    return dt_sp.strftime("%d/%m/%Y %H:%M")

@app.template_filter("dt_br")
def jinja_dt_br(value):
    return _dt_br(value)


# =========================
# Mídia de exercício (GIF) leve para celulares com pouca RAM
# - normaliza o caminho do GIF (nome solto, "static/gifs/...", "gifs/...", URL)
# - devolve um "poster" estático (static/gifs/thumbs/<nome>.jpg) quando existir
#   O GIF animado só é carregado pelo JS (static/js/media_lite.js) quando o card
#   está visível, e é descarregado quando sai da tela.
# =========================
# Versão nos endereços de CSS/JS (?v=...): quando o arquivo muda, o endereço muda,
# e o celular baixa o novo na hora (o service worker usa cache "stale-while-revalidate",
# que sem isso mostraria a versão antiga na primeira abertura depois de publicar).
_STATIC_VER: dict = {}


@app.url_defaults
def _static_cache_bust(endpoint, values):
    if endpoint != "static" or "v" in values:
        return
    fn = values.get("filename") or ""
    if not fn.endswith((".css", ".js", ".svg")):
        return
    if fn not in _STATIC_VER:
        try:
            _STATIC_VER[fn] = format(int(os.path.getmtime(os.path.join(app.static_folder, fn))), "x")
        except OSError:
            _STATIC_VER[fn] = ""
    if _STATIC_VER[fn]:
        values["v"] = _STATIC_VER[fn]


@app.context_processor
def _inject_icon():
    """icon('home') em qualquer template → <svg> do sprite static/img/icons.svg."""
    from markupsafe import Markup, escape

    def icon(name, cls=""):
        href = url_for("static", filename="img/icons.svg") + "#i-" + str(escape(name))
        return Markup(f'<svg class="tt-ic {escape(cls)}" aria-hidden="true" focusable="false">'
                      f'<use href="{href}"></use></svg>')
    return {"icon": icon}


# Notificação push do fim do descanso (rotas /push/...)
import push_descanso
push_descanso.init(app, lambda: get_supabase_client(use_service_role=True))

# Fotos de progresso (privadas, no Supabase Storage)
import fotos_progresso
fotos_progresso.init(app, lambda: get_supabase_client(use_service_role=True))


_GIF_THUMBS_DIR = os.path.join(app.static_folder or "static", "gifs", "thumbs")
_GIF_LEVE_DIR = os.path.join(app.static_folder or "static", "gifs", "leve")
_GIF_THUMB_EXISTS: dict = {}


def _gif_static_path(g: str):
    """Retorna o caminho relativo a /static para GIFs locais, ou None se for URL externa."""
    g = (g or "").strip()
    if not g or g.startswith(("http://", "https://", "//", "data:")):
        return None
    if g.startswith("/") and not g.startswith("/static/"):
        return None
    p = g.split("?", 1)[0].lstrip("/")
    if p.startswith("static/"):
        p = p[len("static/"):]
    if "/" not in p:
        p = "gifs/" + p
    return p


@app.template_global("ex_media")
def ex_media(g):
    """{'anim': url do GIF animado, 'poster': url do JPG estático ou ''}."""
    g = (g or "").strip()
    if not g:
        return {"anim": "", "poster": ""}
    rel = _gif_static_path(g)
    if rel is None:
        # GIF hospedado no Supabase Storage (.../storage/v1/object/public/<bucket>/<nome>.gif):
        # se existir a cópia leve local com o mesmo nome, usa ela (+ poster).
        base = g.split("?", 1)[0]
        if "/storage/v1/object/public/" in base and base.lower().endswith(".gif"):
            rel = "gifs/" + base.rsplit("/", 1)[-1]
            leve = ex_media(rel)
            if leve["anim"].endswith(".webp"):
                return leve
        return {"anim": g, "poster": ""}
    anim = url_for("static", filename=rel)
    full = anim  # original (maior): usado só na tela cheia
    poster = ""
    if rel.startswith("gifs/") and rel.count("/") == 1:
        stem = os.path.splitext(rel[len("gifs/"):])[0]
        if stem not in _GIF_THUMB_EXISTS:
            _GIF_THUMB_EXISTS[stem] = (
                os.path.isfile(os.path.join(_GIF_THUMBS_DIR, stem + ".jpg")),
                os.path.isfile(os.path.join(_GIF_LEVE_DIR, stem + ".webp")),
            )
        tem_poster, tem_leve = _GIF_THUMB_EXISTS[stem]
        if tem_poster:
            poster = url_for("static", filename=f"gifs/thumbs/{stem}.jpg")
        if tem_leve:
            # mesma animação, 320 px e WebP: ~5x menor e bem menos RAM (tools/otimizar_gifs.py)
            anim = url_for("static", filename=f"gifs/leve/{stem}.webp")
    return {"anim": anim, "poster": poster, "full": full if full != anim else ""}


@app.template_filter("mask_email")
def jinja_mask_email(value: str):
    """Mascara email para exibição (ex: jo***@gmail.com)."""
    if not value or "@" not in value:
        return value or ""
    user, domain = value.split("@", 1)
    if len(user) <= 2:
        masked_user = user[0] + "*"
    else:
        masked_user = user[:2] + "*" * max(1, len(user) - 2)
    return masked_user + "@" + domain


# =========================
# Cache simples em memória (por processo)
# - Ajuda a reduzir latência de rede para dados quase estáticos (catálogo de exercícios).
# =========================
_EX_CACHE = {"by_id": {}, "ts": 0.0}
EXERCICIO_CACHE_TTL = int(os.getenv("EXERCICIO_CACHE_TTL", "600"))  # 10 min

# Cache leve por usuário (listas que mudam pouco, mas são lidas o tempo todo)
# - Ajuda principalmente em navegação SSR (troca de páginas)
_TREINOS_CACHE: dict[str, dict] = {"by_user": {}, "ts": {}}
TREINOS_CACHE_TTL = int(os.getenv("TREINOS_CACHE_TTL", "20"))  # segundos

# Cache global de grupos musculares (derivado do catálogo de exercícios)
_GRUPOS_CACHE = {"data": None, "ts": 0.0}
GRUPOS_CACHE_TTL = int(os.getenv("GRUPOS_CACHE_TTL", "3600"))  # 1h

def _get_grupos_cached():
    now = datetime.now(timezone.utc).timestamp()
    if _GRUPOS_CACHE["data"] is not None and (now - _GRUPOS_CACHE.get("ts", 0.0)) <= GRUPOS_CACHE_TTL:
        return _GRUPOS_CACHE["data"]

    rows = supabase.table("exercicios").select("grupo").execute().data or []

    mapa = {}  # key: casefold -> valor bonito
    for r in rows:
        g = (r.get("grupo") or "").strip()
        if not g:
            continue
        key = g.casefold()
        if key not in mapa:
            mapa[key] = g

    grupos_unicos = sorted(mapa.values(), key=lambda x: x.casefold())
    _GRUPOS_CACHE["data"] = grupos_unicos
    _GRUPOS_CACHE["ts"] = now
    return grupos_unicos

def _invalidate_treinos_cache(usuario_id: str | None = None) -> None:
    """Invalida cache de treinos (por usuário)."""
    try:
        if usuario_id:
            _TREINOS_CACHE["by_user"].pop(usuario_id, None)
            _TREINOS_CACHE["ts"].pop(usuario_id, None)
        else:
            _TREINOS_CACHE["by_user"].clear()
            _TREINOS_CACHE["ts"].clear()
    except Exception:
        pass

def _get_treinos_usuario_cached(usuario_id: str):
    """Lista de treinos do usuário com TTL em memória."""
    now = datetime.now(timezone.utc).timestamp()
    ts = (_TREINOS_CACHE.get("ts") or {}).get(usuario_id, 0.0)
    if (now - ts) <= TREINOS_CACHE_TTL:
        cached = (_TREINOS_CACHE.get("by_user") or {}).get(usuario_id)
        if cached is not None:
            return cached

    rows = (
        supabase.table("treinos")
        .select("*")
        .eq("usuario_id", usuario_id)
        .execute()
        .data
    ) or []

    # Ordena pelo campo ordem (None vai pro final)
    rows.sort(key=lambda t: (t.get("ordem") is None, t.get("ordem") if t.get("ordem") is not None else 10**9))

    _TREINOS_CACHE["by_user"][usuario_id] = rows
    _TREINOS_CACHE["ts"][usuario_id] = now
    return rows

def _get_exercicios_by_ids_cached(ids: list[str], cols: str = "id, nome, gif, grupo"):
    """Busca exercícios por IDs com cache em memória (TTL)."""
    now = datetime.now(timezone.utc).timestamp()
    # invalida TTL
    if now - _EX_CACHE.get("ts", 0.0) > EXERCICIO_CACHE_TTL:
        _EX_CACHE["by_id"] = {}
        _EX_CACHE["ts"] = now

    ids = [i for i in (ids or []) if i]
    if not ids:
        return {}

    missing = [i for i in ids if i not in _EX_CACHE["by_id"]]
    if missing:
        rows = (supabase.table("exercicios").select(cols).in_("id", missing).execute().data) or []
        for r in rows:
            _EX_CACHE["by_id"][r["id"]] = r

    return {i: _EX_CACHE["by_id"].get(i) for i in ids}



# =========================
# Senhas: suporte a hash bcrypt (recomendado) e migracao automatica
# =========================
_BCRYPT_PREFIXES = ("$2a$", "$2b$", "$2y$")

def _is_bcrypt_hash(value: str) -> bool:
    return isinstance(value, str) and value.startswith(_BCRYPT_PREFIXES)

def _hash_password(plain: str) -> str:
    return bcrypt.hashpw(plain.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")

def _verify_password_and_maybe_upgrade(user_id: str, plain: str, stored: str) -> bool:
    """
    - Se stored ja for bcrypt: valida.
    - Se stored for senha antiga em texto: valida e faz upgrade para bcrypt (uma vez).
    """
    if stored is None:
        return False
    if _is_bcrypt_hash(stored):
        try:
            return bcrypt.checkpw(plain.encode("utf-8"), stored.encode("utf-8"))
        except Exception:
            return False

    # legado: texto puro
    ok = plain == stored
    if ok:
        # upgrade silencioso
        try:
            supabase.table("usuarios").update({"senha": _hash_password(plain)}).eq("id", user_id).execute()
        except Exception:
            # se falhar upgrade, ainda assim permite login
            pass
    return ok

def _get_last_carga_for_exercicio(usuario_id: str, exercicio_id: str):
    """Busca a ultima carga registrada pelo usuario para um exercicio (apenas sessoes FINALIZADAS)."""
    last = _get_last_exec_for_exercicio(usuario_id, exercicio_id)
    if last and last.get("carga") is not None and str(last.get("carga")).strip() != "":
        return last.get("carga")
    return None


def _get_last_exec_for_exercicio(usuario_id: str, exercicio_id: str):
    """    Busca o ultimo registro (carga/series/repeticoes/comentario) do usuario para um exercicio,
    considerando apenas sessoes FINALIZADAS.

    Otimizacao: faz join com treino_sessoes em UMA query (evita N+1).
    """
    # IMPORTANTE:
    # Filtrar por colunas de tabela relacionada (join) pode falhar dependendo
    # da forma como o supabase-py traduz filtros/joins.
    # Para ser robusto, buscamos um pequeno "buffer" de execucoes recentes e
    # filtramos no Python pelo usuario + finalizado_em.
    try:
        resp = (
            supabase.table("treino_sessao_exercicios")
            .select("carga, series, repeticoes, comentario, criado_em, treino_sessoes(usuario_id, finalizado_em)")
            .eq("exercicio_id", exercicio_id)
            .order("criado_em", desc=True)
            .limit(50)
            .execute()
        )
        rows = (resp.data or []) if resp else []

        # Caminho 1 (preferido): relacionamento veio embutido
        for row in rows:
            ts = row.get("treino_sessoes") or {}
            if ts.get("usuario_id") != usuario_id:
                continue
            if ts.get("finalizado_em") in (None, ""):
                continue
            return {
                "carga": row.get("carga"),
                "series": row.get("series"),
                "repeticoes": row.get("repeticoes"),
                "comentario": row.get("comentario"),
            }

        # Caminho 2 (fallback super robusto): se o embed do relacionamento não vier,
        # buscamos as últimas sessões finalizadas do usuário e pegamos a última execução.
        any_missing_rel = any((r.get("treino_sessoes") is None) for r in rows)
        if any_missing_rel:
            sess_ids = (
                supabase.table("treino_sessoes")
                .select("id")
                .eq("usuario_id", usuario_id)
                .not_.is_("finalizado_em", "null")
                .order("finalizado_em", desc=True)
                .limit(200)
                .execute()
                .data
                or []
            )
            ids = [s["id"] for s in sess_ids]
            if ids:
                r2 = (
                    supabase.table("treino_sessao_exercicios")
                    .select("carga, series, repeticoes, comentario, criado_em")
                    .eq("exercicio_id", exercicio_id)
                    .in_("sessao_id", ids)
                    .order("criado_em", desc=True)
                    .limit(1)
                    .execute()
                )
                rows2 = (r2.data or []) if r2 else []
                if rows2:
                    row = rows2[0]
                    return {
                        "carga": row.get("carga"),
                        "series": row.get("series"),
                        "repeticoes": row.get("repeticoes"),
                        "comentario": row.get("comentario"),
                    }

        return None
    except Exception:
        return None


# =========================
# Validação simples (para evitar 500 quando você ativar CHECK constraints no banco)
# =========================
def _parse_float_or_none(v: str):
    v = (v or "").strip().replace(",", ".")
    if v == "":
        return None
    try:
        return float(v)
    except ValueError:
        return None


def _get_last_execs_for_exercicios(usuario_id: str, exercicio_ids: list[str], *, per_ex_buffer: int = 25) -> dict:
    """Retorna um dict {exercicio_id: {carga, series, repeticoes, comentario}} com o último registro por exercício.

    Motivação: evitar N+1 em iniciar_treino (um request por exercício).
    Estratégia:
      - busca execuções recentes para todos os exercicios (buffer)
      - filtra no Python garantindo: usuário = usuario_id e sessão finalizada
      - pega o primeiro (mais recente) por exercício

    Observação:
      - O embed treino_sessoes(usuario_id, finalizado_em) costuma funcionar bem.
      - Se o embed não vier (caso raro), fazemos fallback via lista de sessões finalizadas.
    """
    ids = [x for x in (exercicio_ids or []) if x]
    if not ids:
        return {}

    # Limite total razoável: buffer por exercício, com teto
    limit_total = min(max(len(ids) * per_ex_buffer, 50), 2000)

    try:
        resp = (
            supabase.table("treino_sessao_exercicios")
            .select("exercicio_id, carga, series, repeticoes, comentario, criado_em, treino_sessoes(usuario_id, finalizado_em)")
            .in_("exercicio_id", ids)
            .order("criado_em", desc=True)
            .limit(limit_total)
            .execute()
        )
        rows = (resp.data or []) if resp else []
    except Exception:
        rows = []

    out = {}
    missing_rel = False

    for row in rows:
        ex_id = row.get("exercicio_id")
        if not ex_id or ex_id in out:
            continue
        ts = row.get("treino_sessoes")
        if ts is None:
            missing_rel = True
            continue
        # ts pode vir dict ou list dependendo do supabase-py
        if isinstance(ts, list):
            ts = ts[0] if ts else {}
        if (ts or {}).get("usuario_id") != usuario_id:
            continue
        if (ts or {}).get("finalizado_em") in (None, ""):
            continue
        out[ex_id] = {
            "carga": row.get("carga"),
            "series": row.get("series"),
            "repeticoes": row.get("repeticoes"),
            "comentario": row.get("comentario"),
        }

    if out or not missing_rel:
        return out

    # Fallback: pega ids de sessões finalizadas do usuário e filtra por IN(sessao_id)
    try:
        sess_ids = (
            supabase.table("treino_sessoes")
            .select("id")
            .eq("usuario_id", usuario_id)
            .not_.is_("finalizado_em", "null")
            .order("finalizado_em", desc=True)
            .limit(300)
            .execute()
            .data
            or []
        )
        ids_s = [s["id"] for s in sess_ids if s.get("id")]
        if not ids_s:
            return {}
        resp2 = (
            supabase.table("treino_sessao_exercicios")
            .select("exercicio_id, carga, series, repeticoes, comentario, criado_em")
            .in_("exercicio_id", ids)
            .in_("sessao_id", ids_s)
            .order("criado_em", desc=True)
            .limit(limit_total)
            .execute()
        )
        rows2 = (resp2.data or []) if resp2 else []
        for row in rows2:
            ex_id = row.get("exercicio_id")
            if not ex_id or ex_id in out:
                continue
            out[ex_id] = {
                "carga": row.get("carga"),
                "series": row.get("series"),
                "repeticoes": row.get("repeticoes"),
                "comentario": row.get("comentario"),
            }
    except Exception:
        pass

    return out



def _parse_int_or_none(v: str):
    v = (v or "").strip()
    if v == "":
        return None
    try:
        return int(v)
    except ValueError:
        return None


def _validate_exec_fields(carga_raw: str | None, series_raw: str | None, repeticoes_raw: str | None):
    """Retorna (ok, carga, series, repeticoes, mensagem)."""
    carga = _parse_float_or_none(carga_raw)
    series = _parse_int_or_none(series_raw)
    reps = _parse_int_or_none(repeticoes_raw)

    if carga is not None and carga < 0:
        return False, None, None, None, "A carga não pode ser negativa."
    if series is not None and series <= 0:
        return False, None, None, None, "Séries precisa ser maior que 0."
    if reps is not None and reps <= 0:
        return False, None, None, None, "Repetições precisa ser maior que 0."

    return True, carga, series, reps, ""


def _get_exercise_history_rows(usuario_id: str, exercicio_ids, *, before_iso: str | None = None, limit: int = 2000):
    """Busca historico (finalizado) do usuario para uma lista de exercicios.

    Observacao importante:
    - Filtros em colunas de tabela relacionada (join) podem falhar dependendo
      da forma que o PostgREST resolve a relacao. Para evitar retorno vazio
      silencioso, fazemos em 2 etapas:
        1) pega IDs das sessoes finalizadas do usuario
        2) busca os exercicios executados nessas sessoes

    Retorna linhas com:
      - exercicio_id
      - carga, series, repeticoes
      - treino_sessoes: {iniciado_em, finalizado_em}
    """
    exercicio_ids = [e for e in (exercicio_ids or []) if e]
    if not exercicio_ids:
        return []

    try:
        # 1) sessoes finalizadas do usuario
        q_s = (
            supabase.table('treino_sessoes')
            .select('id,iniciado_em,finalizado_em')
            .eq('usuario_id', usuario_id)
            .not_.is_('finalizado_em', 'null')
            .order('iniciado_em', desc=True)
        )
        if before_iso:
            q_s = q_s.lt('iniciado_em', before_iso)

        sessoes = (q_s.limit(min(max(limit, 1), 5000)).execute().data) or []
        sessao_map = {s['id']: s for s in sessoes if s.get('id')}
        sessao_ids = list(sessao_map.keys())
        if not sessao_ids:
            return []

        # 2) exercicios executados nessas sessoes
        rows = (
            supabase.table('treino_sessao_exercicios')
            .select('sessao_id,exercicio_id,carga,series,repeticoes')
            .in_('sessao_id', sessao_ids)
            .in_('exercicio_id', exercicio_ids)
            .order('criado_em', desc=True)
            .limit(limit)
            .execute().data
        ) or []

        # injeta dados da sessao no mesmo formato esperado pelo resto do codigo
        for r in rows:
            sid = r.get('sessao_id')
            s = sessao_map.get(sid) or {}
            r['treino_sessoes'] = {
                'iniciado_em': s.get('iniciado_em'),
                'finalizado_em': s.get('finalizado_em')
            }
        return rows
    except Exception:
        return []


def _num(v):
    try:
        if v is None or v == "":
            return None
        return float(str(v).replace(",", "."))  # aceita "37,5"
    except Exception:
        return None

@app.route("/")
def home():
    if "usuario_id" in session:
        if _is_admin():
            return redirect(url_for("perfil"))
        return redirect(url_for("menu"))
    return redirect(url_for("login"))


@app.route("/health")
def health():
    """Health check para o UptimeRobot.

    Faz uma leitura minima no Supabase: assim o ping tambem conta como atividade
    no banco e evita que o projeto free seja pausado por inatividade.
    Se o banco falhar, responde 503 (o UptimeRobot avisa).
    """
    try:
        # Com a service_role (se configurada) a checagem nao depende das permissoes/RLS
        # da tabela para o usuario anonimo. E so leitura de 1 linha.
        client = get_supabase_client(use_service_role=True) if _SUPABASE_SERVICE_ROLE_KEY else supabase
        client.table("exercicios").select("id").limit(1).execute()
    except Exception as e:
        # O erro completo vai para o log do Render (procure por "health:").
        app.logger.warning("health: falha ao consultar Supabase: %s: %s", type(e).__name__, str(e)[:300])
        return "db error", 503
    return "ok", 200


@app.route("/sw.js")
def service_worker_root():
    """Serve o Service Worker na raiz para permitir scope '/'."""
    # O arquivo fonte fica em static/js/sw.js
    path = os.path.join(app.root_path, 'static', 'js', 'sw.js')
    # Cache-Control: sempre revalidar (SW muda pouco, mas precisa atualizar bem)
    resp = send_file(path, mimetype='application/javascript')
    resp.headers['Cache-Control'] = 'no-cache'
    return resp


def _nome_tem_conta(nome: str) -> bool:
    """True se já existe conta cujo nome vira o mesmo e-mail interno (ex.: 'João' = 'joao')."""
    alvo = _slugify_username(nome)
    try:
        admin_sb = get_supabase_client(use_service_role=True)
        rows = admin_sb.table("perfis").select("nome").execute().data or []
        return any(_slugify_username(p.get("nome") or "") == alvo for p in rows)
    except Exception:
        return True  # na dúvida, sugere conferir a senha


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        allowed, retry = _rate_limit(f"login:{_client_ip()}", limit=12, window_seconds=300)
        if not allowed:
            flash(f"Muitas tentativas. Tente novamente em {retry}s.", "warning")
            return render_template("login.html"), 429
        nome = (request.form.get("nome") or "").strip()
        senha = (request.form.get("senha") or "").strip()

        # Login via Supabase Auth (email interno)
        internal_email = _username_to_internal_email(nome)
        r = _auth_signin(internal_email, senha)

        if r.status_code >= 400:
            if r.status_code == 429:
                flash("Muitas tentativas seguidas. Espere um minuto e tente de novo.", "warning")
                return render_template("login.html", nome=nome), 429
            # Diz se o problema é a senha ou o nome (o cadastro já revela se o nome existe,
            # então isso não expõe nada novo — e evita o "cadastro diz que existe, login diz que não").
            if _nome_tem_conta(nome):
                flash("Senha incorreta para esse nome. Se esqueceu, use \"Esqueci minha senha\".", "danger")
            else:
                flash("Não existe conta com esse nome. Confira como digitou ou crie uma conta.", "danger")
            return render_template("login.html", nome=nome), 401

        payload = r.json() or {}
        access_token = payload.get("access_token")
        refresh_token = payload.get("refresh_token")
        user = payload.get("user") or {}
        user_id = user.get("id")

        if not access_token or not user_id:
            flash("Não foi possível autenticar. Verifique a configuração do Supabase Auth.", "danger")
            return render_template("login.html"), 401

        session.clear()
        session["access_token"] = access_token
        session["refresh_token"] = refresh_token
        session["usuario_id"] = user_id
        session.permanent = True

        # busca o nome no perfil (RLS permite apenas o próprio)
        try:
            sb = get_supabase_client(access_token)
            p = sb.table("perfis").select("nome").eq("id", user_id).single().execute()
            session["nome"] = (p.data or {}).get("nome") or nome
        except Exception:
            session["nome"] = nome

        return redirect(url_for("perfil")) if _is_admin() else redirect("/menu")

    return render_template("login.html")




def _hash_reset_token(token: str) -> str:
    """Gera hash SHA-256 (hex) do token de reset.

    Guardamos somente o hash no banco para reduzir impacto caso a tabela vaze.
    """
    return hashlib.sha256((token or '').encode('utf-8')).hexdigest()


@app.route("/esqueci-senha", methods=["GET", "POST"])
def esqueci_senha():
    """Solicita redefinição de senha.

    Como o login é por 'nome', aqui o usuário informa o nome e nós usamos o
    email de recuperação salvo em public.perfis.email_recuperacao.
    """
    if request.method == "POST":
        allowed, retry = _rate_limit(f"reset_req:{_client_ip()}", limit=6, window_seconds=600)
        if not allowed:
            flash(f"Muitas tentativas. Tente novamente em {retry}s.", "warning")
            return render_template("esqueci_senha.html"), 429
        nome = (request.form.get("nome") or "").strip()
        email_informado = (request.form.get("email_recuperacao") or "").strip()
        if not nome:
            flash("Informe seu nome de usuário.", "warning")
            return render_template("esqueci_senha.html"), 400

        if not email_informado:
            flash("Informe também o email de recuperação.", "warning")
            return render_template("esqueci_senha.html"), 400

        # Importante com RLS:
        # Aqui NÃO podemos consultar perfis por nome usando ANON (RLS bloquearia).
        # Então validamos via service_role no backend, sem retornar dados sensíveis.
        try:
            admin_sb = get_supabase_client(use_service_role=True)
            p = (
                admin_sb.table("perfis")
                .select("id")
                .eq("nome", nome)
                .eq("email_recuperacao", email_informado)
                .limit(1)
                .execute()
            )
            ok = bool((p.data or []))
        except Exception:
            ok = False

        if not ok:
            # resposta genérica para evitar enumeração
            flash("Se os dados estiverem corretos, enviaremos um email de recuperação.", "info")
            return redirect(url_for("login"))

        # Gera um token de reset próprio (server-side) e envia por email para o email_recuperacao.
        try:
            admin_sb = get_supabase_client(use_service_role=True)
            perfil_row = (
                admin_sb.table("perfis")
                .select("id")
                .eq("nome", nome)
                .eq("email_recuperacao", email_informado)
                .single()
                .execute()
            )
            user_id = (perfil_row.data or {}).get("id")
        except Exception:
            user_id = None

        if not user_id:
            flash("Se os dados estiverem corretos, enviaremos um email de recuperação.", "info")
            return redirect(url_for("login"))

        token = secrets.token_urlsafe(32)

        # expira em 30 minutos
        expires_dt = datetime.now(timezone.utc).replace(microsecond=0) + timedelta(minutes=30)

        try:
            admin_sb.table("password_resets").insert({
                "token": _hash_reset_token(token),
                "user_id": user_id,
                "expires_at": expires_dt.isoformat(),
            }).execute()
        except Exception:
            flash("Não foi possível iniciar a recuperação agora. Tente novamente.", "danger")
            return render_template("esqueci_senha.html"), 400

        reset_link = request.url_root.rstrip("/") + url_for("resetar_senha") + f"?token={token}"

        html = f"""
        <h2>Redefinição de senha</h2>
        <p>Recebemos uma solicitação para redefinir a senha do seu usuário <b>{nome}</b>.</p>
        <p>Clique no link abaixo para criar uma nova senha (válido por 30 minutos):</p>
        <p><a href=\"{reset_link}\">Redefinir senha</a></p>
        <p>Se você não solicitou, ignore este email.</p>
        """

        try:
            rr = _resend_send_email(email_informado, "Redefinir senha - Treino Tracker", html)
        except Exception:
            rr = None

        if rr is None or rr.status_code >= 400:
            flash("Não foi possível enviar o email de recuperação. Verifique o RESEND_API_KEY/RESEND_FROM e tente novamente.", "danger")
            return render_template("esqueci_senha.html"), 400
        flash("Pronto! Se esse email estiver correto, você receberá um link para redefinir sua senha.", "success")
        return redirect(url_for("login"))

    return render_template("esqueci_senha.html")


@app.route("/resetar-senha", methods=["GET", "POST"])
def resetar_senha():
    token = (request.args.get("token") or "").strip()
    if not token:
        flash("Link inválido ou ausente.", "danger")
        return redirect(url_for("login"))

    if request.method == "POST":
        senha = (request.form.get("senha") or "").strip()
        confirmar = (request.form.get("confirmar_senha") or "").strip()

        if not senha or len(senha) < 6:
            flash("A senha deve ter pelo menos 6 caracteres.", "warning")
            return render_template("resetar_senha.html"), 400

        if senha != confirmar:
            flash("As senhas não conferem.", "warning")
            return render_template("resetar_senha.html"), 400

        admin_sb = get_supabase_client(use_service_role=True)

        # 1) valida token e expiração
        row = (
            admin_sb.table("password_resets")
            .select("user_id, expires_at")
            .eq("token", _hash_reset_token(token))
            .single()
            .execute()
        ).data

        if not row:
            flash("Token inválido ou já utilizado.", "danger")
            return redirect(url_for("login"))

        # expiração
        try:
            expires_at = datetime.fromisoformat(row["expires_at"].replace("Z", "+00:00"))
        except Exception:
            expires_at = None

        if not expires_at or datetime.now(timezone.utc) > expires_at:
            # apaga token expirado
            admin_sb.table("password_resets").delete().eq("token", _hash_reset_token(token)).execute()
            flash("Token expirado. Solicite a recuperação novamente.", "danger")
            return redirect(url_for("esqueci_senha"))

        user_id = row["user_id"]

        # 2) atualiza a senha NO SUPABASE AUTH (auth.users)
        try:
            # supabase-py v2: admin API
            admin_sb.auth.admin.update_user_by_id(user_id, {"password": senha})
        except Exception:
            flash("Não foi possível redefinir sua senha agora. Tente novamente.", "danger")
            return render_template("resetar_senha.html"), 400

        # 3) invalida token após sucesso
        admin_sb.table("password_resets").delete().eq("token", _hash_reset_token(token)).execute()

        flash("Senha atualizada com sucesso! Faça login novamente.", "success")
        return redirect(url_for("login"))

    return render_template("resetar_senha.html")


@app.route("/perfil", methods=["GET", "POST"])
@login_required
def perfil():
    """Perfil do usuário.

    - Email de recuperação
    - Ativar modo Personal (coach)
    - Trocar modo ativo (Aluno x Coach)
    - Convites recebidos (aluno)
    """
    user_id = session.get("usuario_id")

    # Atualiza email de recuperação (form antigo)
    if request.method == "POST" and request.form.get("form_name") == "recovery_email":
        email = (request.form.get("email_recuperacao") or "").strip()
        supabase.table("perfis").upsert({
            "id": user_id,
            "nome": session.get("nome") or "",
            "email_recuperacao": email or None,
        }).execute()
        flash("Email de recuperação atualizado!", "success")
        return redirect(url_for("perfil"))

    # GET (ou POST de outros forms que vão para rotas específicas)
    p = supabase.table("perfis").select(
        "id,nome,email_recuperacao,is_personal,active_role,"
        "personal_display_name,personal_bio,personal_contact"
    ).eq("id", user_id).single().execute()
    perfil_row = p.data or {}

    admin_stats = None
    admin_alerts = []
    if _is_admin():
        try:
            admin_sb = get_supabase_client(use_service_role=True)
            ex_rows = (
                admin_sb.table("exercicios")
                .select("id,nome,gif,grupo,instrucoes,is_global,criado_em")
                .order("criado_em", desc=True)
                .limit(3000)
                .execute()
                .data
                or []
            )

            def _missing_text(value):
                return not (value or "").strip()

            total = len(ex_rows)
            pendentes = sum(1 for r in ex_rows if r.get("is_global") is not True)
            sem_gif = sum(1 for r in ex_rows if _missing_text(r.get("gif")))
            sem_instrucao = sum(1 for r in ex_rows if _missing_text(r.get("instrucoes")))
            sem_grupo = sum(1 for r in ex_rows if _missing_text(r.get("grupo")))
            recentes = sum(1 for r in ex_rows[:50] if r.get("is_global") is not True)

            admin_stats = {
                "total": total,
                "pendentes": pendentes,
                "sem_gif": sem_gif,
                "sem_instrucao": sem_instrucao,
                "sem_grupo": sem_grupo,
                "recentes": recentes,
            }

            if pendentes:
                admin_alerts.append({
                    "tone": "warning",
                    "title": f"{pendentes} exercício(s) aguardando revisão",
                    "text": "Vale limpar essa fila primeiro para os alunos verem só o que já está aprovado.",
                })
            if sem_gif:
                admin_alerts.append({
                    "tone": "info",
                    "title": f"{sem_gif} exercício(s) sem GIF",
                    "text": "Completar os GIFs melhora muito a experiência na execução do treino.",
                })
            if sem_instrucao or sem_grupo:
                admin_alerts.append({
                    "tone": "danger",
                    "title": "Existem exercícios com cadastro incompleto",
                    "text": f"Sem grupo: {sem_grupo} · Sem instrução: {sem_instrucao}.",
                })
        except Exception:
            admin_stats = {
                "total": 0,
                "pendentes": 0,
                "sem_gif": 0,
                "sem_instrucao": 0,
                "sem_grupo": 0,
                "recentes": 0,
            }
            admin_alerts = [{
                "tone": "danger",
                "title": "Não foi possível carregar os indicadores do admin",
                "text": "A conta continua funcionando, mas os cards de gestão ficaram indisponíveis nesta carga.",
            }]

    # Convites pendentes (aluno)
    invites = []
    personal_by_id = {}
    try:
        invites = (
            supabase.table("personal_invites")
            .select("id,personal_id,status,created_at")
            .eq("student_id", user_id)
            .eq("status", "pending")
            .order("created_at", desc=True)
            .execute()
            .data
            or []
        )
        personal_ids = [i.get("personal_id") for i in invites if i.get("personal_id")]
        if personal_ids:
            rows = (
                supabase.table("perfis")
                .select("id,nome,personal_display_name,personal_contact")
                .in_("id", personal_ids)
                .execute()
                .data
                or []
            )
            personal_by_id = {r["id"]: r for r in rows if r.get("id")}
    except Exception:
        invites = []
        personal_by_id = {}

    # Personals vinculados (para o aluno ver e revogar no futuro — por enquanto só exibe)
    links_as_student = []
    try:
        links_as_student = (
            supabase.table("personal_student_links")
            .select("id,personal_id,permissions,created_at")
            .eq("student_id", user_id)
            .is_("revoked_at", "null")
            .order("created_at", desc=True)
            .execute()
            .data
            or []
        )
    except Exception:
        links_as_student = []

    return render_template(
        "perfil.html",
        perfil=perfil_row,
        invites=invites,
        personal_by_id=personal_by_id,
        links_as_student=links_as_student,
        current_profile=getattr(g, "profile", None),
        admin_stats=admin_stats,
        admin_alerts=admin_alerts,
    )

@app.route('/treino_exercicio/<te_id>/atualizar', methods=['POST'])
@login_required
def atualizar_treino_exercicio(te_id):
    # Segurança: garante que esse te_id pertence ao usuário logado
    assert_te_owner(te_id)

    # Aceita JSON ou FormData
    if request.is_json:
        data = request.get_json(silent=True) or {}
        carga_raw = str(data.get("carga") or "").strip()
        series_raw = str(data.get("series") or "").strip()
        reps_raw = str(data.get("repeticoes") or "").strip()
        comentario_raw = str(data.get("comentario") or "").strip()
    else:
        carga_raw = (request.form.get("carga") or "").strip()
        series_raw = (request.form.get("series") or "").strip()
        reps_raw = (request.form.get("repeticoes") or "").strip()
        comentario_raw = (request.form.get("comentario") or "").strip()

    ok, carga, series, repeticoes, msg = _validate_exec_fields(carga_raw, series_raw, reps_raw)
    if not ok:
        return jsonify({"ok": False, "error": msg}), 400

    comentario = comentario_raw if comentario_raw != "" else None

    # Update (AGORA com series)
    try:
        resp = supabase.table("treinos_exercicios").update({
            "carga": carga,
            "series": series,
            "repeticoes": repeticoes,
            "comentario": comentario
        }).eq("id", te_id).execute()
    except Exception as e:
        return jsonify({"ok": False, "error": f"Erro ao salvar: {e}"}), 400

    if hasattr(resp, "error") and resp.error:
        return jsonify({"ok": False, "error": str(resp.error)}), 400

    return jsonify({"ok": True})

@app.post("/sessao_serie/<serie_id>/concluir")
def concluir_sessao_serie(serie_id):
    """Marca/desmarca uma série como concluída.
    Espera JSON: {"concluida": true/false} (se não vier, faz toggle).
    Retorna JSON: {ok:true, concluida:true/false}
    """
    try:
        # Segurança: confere se essa série pertence ao usuário logado
        usuario_id = session["usuario_id"]

        serie_row = (
            supabase.table("treino_sessao_series")
            .select("treino_sessao_exercicio_id")
            .eq("id", serie_id)
            .single()
            .execute()
            .data
        )
        if not serie_row or not serie_row.get("treino_sessao_exercicio_id"):
            return jsonify({"ok": False, "error": "Série não encontrada."}), 404

        sxe_id = serie_row["treino_sessao_exercicio_id"]

        sxe_row = (
            supabase.table("treino_sessao_exercicios")
            .select("sessao_id")
            .eq("id", sxe_id)
            .single()
            .execute()
            .data
        )
        if not sxe_row or not sxe_row.get("sessao_id"):
            return jsonify({"ok": False, "error": "Exercício da sessão não encontrado."}), 404

        sessao_id = sxe_row["sessao_id"]

        sessao_row = (
            supabase.table("treino_sessoes")
            .select("usuario_id")
            .eq("id", sessao_id)
            .single()
            .execute()
            .data
        )
        if not sessao_row or sessao_row.get("usuario_id") != usuario_id:
            return jsonify({"ok": False, "error": "Acesso negado."}), 403

        payload = request.get_json(silent=True) or {}
        desejado = payload.get("concluida", None)

        cur = supabase.table("treino_sessao_series")             .select("concluida")             .eq("id", serie_id)             .limit(1)             .execute()

        atual = False
        if getattr(cur, "data", None) and len(cur.data) > 0:
            atual = bool(cur.data[0].get("concluida", False))

        novo = (not atual) if desejado is None else bool(desejado)

        supabase.table("treino_sessao_series")             .update({"concluida": novo})             .eq("id", serie_id)             .execute()

        return jsonify({"ok": True, "concluida": novo}), 200

    except Exception as e:
        return jsonify({"ok": False, "error": "Falha ao concluir série"}), 500



@app.route("/treino_exercicio/<id>/remover", methods=["POST"])
@login_required
def remover_exercicio(id):
    # garante que esse treinos_exercicios pertence a um treino do usuario
    assert_te_owner(id)

    te = supabase.table("treinos_exercicios") \
        .select("treino_id") \
        .eq("id", id) \
        .single() \
        .execute().data

    if not te:
        abort(404)

    treino_id = te["treino_id"]

    supabase.table("treinos_exercicios") \
        .delete() \
        .eq("id", id) \
        .execute()

    return redirect(url_for("editar_treino", id=treino_id))

@app.route("/treino/<treino_id>/exportar_pdf")
@login_required
def exportar_treino_pdf(treino_id):
    assert_treino_owner(treino_id)
    treino = (
        supabase
        .table("treinos")
        .select("*")
        .eq("id", treino_id)
        .single()
        .execute()
        .data
    )

    itens = (
        supabase
        .table("treinos_exercicios")
        .select("carga,repeticoes,comentario, exercicios!fk_exercicio(nome,grupo,gif)")
        .eq("treino_id", treino_id)
        .execute()
        .data
    )

    # normaliza o join
    for item in itens:
        ex = item.get("exercicios")

        if isinstance(ex, list):
            item["exercicios"] = ex[0] if ex else {}

        elif ex is None:
            item["exercicios"] = {}

    buffer = BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4)

    width, height = A4
    y = height - 40

    pdf.setFont("Helvetica-Bold", 16)
    pdf.drawString(40, y, treino["nome"])
    y -= 30

    pdf.setFont("Helvetica", 11)

    for item in itens:
        ex = item["exercicios"]

        nome = ex.get("nome", "Exercício")
        grupo = ex.get("grupo", "")
        carga = item.get("carga") or "-"
        reps = item.get("repeticoes") or "-"
        comentario = item.get("comentario") or ""

        pdf.drawString(40, y, f"{nome} ({grupo})")
        y -= 14
        pdf.drawString(60, y, f"Carga: {carga} | Reps: {reps} | {comentario}")
        y -= 22

        if y < 60:
            pdf.showPage()
            pdf.setFont("Helvetica", 11)
            y = height - 40

    pdf.save()
    buffer.seek(0)

    return send_file(
        buffer,
        as_attachment=True,
        download_name=f"{treino['nome']}.pdf",
        mimetype="application/pdf"
    )

@app.route("/treino/<treino_id>/reordenar_exercicios", methods=["POST"])
@login_required
def reordenar_exercicios_treino(treino_id):
    assert_treino_owner(treino_id)

    data = request.get_json(silent=True) or {}
    ids = data.get("ids", [])

    if not isinstance(ids, list) or len(ids) == 0:
        return jsonify({"ok": False, "error": "Lista de ids inválida"}), 400

    # Atualiza ordem 1..N
    for i, te_id in enumerate(ids, start=1):
        supabase.table("treinos_exercicios") \
            .update({"ordem": i}) \
            .eq("id", te_id) \
            .eq("treino_id", treino_id) \
            .execute()

    return jsonify({"ok": True})



def _sync_sessao_exercicios_ordem(sessao_id: str, treino_id: str):
    """Sincroniza a ordem dos exercícios da sessão ativa com a ordem atual do treino.

    Resolve o caso em que o usuário reordena no 'editar treino' enquanto há uma sessão
    em aberto, e ao retomar a sessão a ordem fica antiga.

    Estratégia:
    - lê treinos_exercicios ordenado por 'ordem'
    - atualiza treino_sessao_exercicios (da sessão) com a mesma 'ordem'
    """
    try:
        base = (
            supabase.table("treinos_exercicios")
            .select("exercicio_id,ordem")
            .eq("treino_id", treino_id)
            .order("ordem", desc=False)
            .execute()
            .data
        ) or []
        if not base:
            return

        ordem_map = {row.get("exercicio_id"): row.get("ordem") for row in base if row.get("exercicio_id")}

        itens = (
            supabase.table("treino_sessao_exercicios")
            .select("id,exercicio_id")
            .eq("sessao_id", sessao_id)
            .execute()
            .data
        ) or []

        for it in itens:
            ex_id = it.get("exercicio_id")
            if ex_id in ordem_map:
                supabase.table("treino_sessao_exercicios") \
                    .update({"ordem": ordem_map[ex_id]}) \
                    .eq("id", it["id"]) \
                    .execute()
    except Exception:
        return

def _ensure_sessao_series(sessao_id: str):
    """Garante que existam linhas em treino_sessao_series para cada exercício da sessão.
    Idempotente se existir UNIQUE(treino_sessao_exercicio_id, numero_serie) e usarmos UPSERT.
    """
    itens = (
        supabase.table("treino_sessao_exercicios")
        .select("id, series, carga, repeticoes")
        .eq("sessao_id", sessao_id)
        .execute()
        .data
    ) or []

    inserts = []
    for it in itens:
        sxe_id = it.get("id")
        if not sxe_id:
            continue

        try:
            total = int(it.get("series") or 0)
        except Exception:
            total = 0

        if total <= 0:
            total = 1

        for n in range(1, total + 1):
            inserts.append({
                "treino_sessao_exercicio_id": sxe_id,
                "numero_serie": n,
                "carga": it.get("carga"),
                "repeticoes": it.get("repeticoes"),
                "concluida": False,
            })

    if inserts:
        # UPSERT: depende de UNIQUE(treino_sessao_exercicio_id, numero_serie)
        supabase.table("treino_sessao_series").upsert(
            inserts,
            on_conflict="treino_sessao_exercicio_id,numero_serie",
        ).execute()
@app.route("/treino/<treino_id>/iniciar", methods=["POST"])
@login_required
def iniciar_treino(treino_id):
    usuario_id = session["usuario_id"]
    assert_treino_owner(treino_id)

    # 1) Se já existe sessão em aberto desse treino, continua
    aberta = supabase.table("treino_sessoes") \
        .select("id") \
        .eq("usuario_id", usuario_id) \
        .eq("treino_id", treino_id) \
        .is_("finalizado_em", "null") \
        .order("iniciado_em", desc=True) \
        .limit(1) \
        .execute().data or []

    if aberta:
        sessao_id = aberta[0]["id"]
        _sync_sessao_exercicios_ordem(sessao_id, treino_id)
        # Gera (ou garante) as séries por exercício na sessão (idempotente)
        _ensure_sessao_series(sessao_id)
        return redirect(url_for("treino_em_andamento", sessao_id=sessao_id))

    # 2) Cria nova sessão
    iniciado_em = datetime.now(timezone.utc).isoformat()

    sessao = supabase.table("treino_sessoes").insert({
        "usuario_id": usuario_id,
        "treino_id": treino_id,
        "iniciado_em": iniciado_em
    }).execute().data[0]

    sessao_id = sessao["id"]

    # 3) Busca exercícios do treino (ordenado!)
    associados = (
        supabase.table("treinos_exercicios")
        .select("id, exercicio_id, series, repeticoes, comentario, ordem")
        .eq("treino_id", treino_id)
        .order("ordem")
        .execute()
        .data
        or []
    )

    # 4) Cria itens da sessão com a última carga (idempotente via UPSERT)
    #    - se o usuário clicar 2x em "Iniciar" ou ocorrer retry de rede, não duplica
    inserts = []

    # Otimização: busca o "último registro" de todos os exercícios em UMA query (evita N+1).
    ex_ids = [a.get("exercicio_id") for a in associados if a.get("exercicio_id")]
    last_map = _get_last_execs_for_exercicios(usuario_id, ex_ids)

    for idx, a in enumerate(associados, start=1):
        ex_id = a["exercicio_id"]
        ultimo = last_map.get(ex_id)

        # última carga do histórico (apenas finalizadas)
        ultima_carga = (ultimo.get("carga") if ultimo else None)

        # prefere series/reps do último registro; senão usa o treino base
        series_pref = (ultimo.get("series") if (ultimo and ultimo.get("series") is not None) else a.get("series"))
        reps_pref = (ultimo.get("repeticoes") if (ultimo and ultimo.get("repeticoes") is not None) else a.get("repeticoes"))

        # preserva ordem do treino (fallback para idx)
        ordem_pref = a.get("ordem") if a.get("ordem") is not None else idx

        # comentário: prefere o do treino base
        comentario_pref = a.get("comentario")

        inserts.append({
            "sessao_id": sessao_id,
            "exercicio_id": ex_id,
            "ordem": ordem_pref,
            "carga": ultima_carga,
            "series": series_pref,
            "repeticoes": reps_pref,
            "comentario": comentario_pref,
        })

    if inserts:
        # UPSERT: depende do UNIQUE(sessao_id, exercicio_id)
        supabase.table("treino_sessao_exercicios").upsert(
            inserts,
            on_conflict="sessao_id,exercicio_id",
        ).execute()

    # Gera (ou garante) as séries por exercício na sessão (idempotente)
    _ensure_sessao_series(sessao_id)


    return redirect(url_for("treino_em_andamento", sessao_id=sessao_id))


def _resumo_sessao(usuario_id, sessao, itens_sessao, nomes_por_id):
    """Resumo do treino finalizado: duração, volume, séries feitas e recordes batidos."""
    tz_br = ZoneInfo("America/Sao_Paulo")
    ini, minutos = None, None
    try:
        ini = datetime.fromisoformat(str(sessao.get("iniciado_em")).replace("Z", "+00:00")).astimezone(tz_br)
        fim_iso = sessao.get("finalizado_em") or datetime.now(timezone.utc).isoformat()
        fim = datetime.fromisoformat(str(fim_iso).replace("Z", "+00:00")).astimezone(tz_br)
        minutos = max(1, int((fim - ini).total_seconds() // 60))
        if minutos > 600:
            minutos = None  # treino esquecido aberto: não mostra duração absurda
    except Exception:
        pass
    series = _series_da_sessao([i["id"] for i in itens_sessao if i.get("id")])
    hist = _historico_para_sessao(usuario_id, list({i.get("exercicio_id") for i in itens_sessao}), sessao["id"])
    volume, feitas, recordes, exercicios = 0.0, 0, [], []
    for it in itens_sessao:
        lst = [s for s in (series.get(it.get("id")) or []) if s.get("concluida")]
        if lst:
            trab = [s for s in lst if (s.get("tipo") or "N") != "A"]
            feitas += len(lst)
            volume += sum((_num(s.get("carga")) or 0) * (s.get("repeticoes") or 0) for s in trab)
            top = max([_num(s.get("carga")) or 0 for s in trab] or [0])
        else:
            try:
                n, r, c = int(it.get("series") or 0), int(it.get("repeticoes") or 0), _num(it.get("carga")) or 0
            except Exception:
                n, r, c = 0, 0, 0
            feitas += n
            volume += n * r * c
            top = c
        nome = nomes_por_id.get(it.get("exercicio_id")) or "Exercício"
        exercicios.append(nome)
        antes = (hist.get(it.get("exercicio_id")) or {}).get("pr_carga")
        if top and antes and top > antes:
            recordes.append({"nome": nome, "carga": _fmt_kg(top), "antes": _fmt_kg(antes)})
    treino = ""
    try:
        r = (supabase.table("treinos").select("nome").eq("id", sessao.get("treino_id")).limit(1).execute().data) or []
        treino = (r[0].get("nome") or "") if r else ""
    except Exception:
        pass
    vol = int(round(volume))
    return {"minutos": minutos, "volume": vol, "volume_txt": f"{vol:,}".replace(",", "."), "series": feitas,
            "n_exercicios": len(itens_sessao), "exercicios": exercicios[:8], "recordes": recordes,
            "data_txt": ini.strftime("%d/%m/%Y") if ini else "", "treino": treino}


@app.route("/sessao/<sessao_id>/finalizado_v2", methods=["GET"], endpoint="sessao_finalizada_v2")
@login_required
def sessao_finalizada_v2(sessao_id):
    usuario_id = session["usuario_id"]

    sessao = (
        supabase
        .table("treino_sessoes")
        .select("id, usuario_id, treino_id, iniciado_em, finalizado_em")
        .eq("id", sessao_id)
        .single()
        .execute()
        .data
    )

    if not sessao or sessao.get("usuario_id") != usuario_id:
        abort(403)

    treino_id = sessao["treino_id"]

    # 1) Sessão (SEM embed)
    itens_sessao = (
        supabase
        .table("treino_sessao_exercicios")
        .select("id, exercicio_id, carga, series, repeticoes")
        .eq("sessao_id", sessao_id)
        .execute()
        .data or []
    )

    # 2) Treino base (SEM embed, por segurança)
    itens_treino = (
        supabase
        .table("treinos_exercicios")
        .select("exercicio_id, carga, series, repeticoes")
        .eq("treino_id", treino_id)
        .execute()
        .data or []
    )

    base = {i["exercicio_id"]: i for i in itens_treino}

    # 3) Puxar nomes dos exercícios em uma query separada
    exercicio_ids = sorted({x["exercicio_id"] for x in itens_sessao if x.get("exercicio_id")})
    nomes_por_id = {}
    if exercicio_ids:
        exs = (
            supabase
            .table("exercicios")
            .select("id, nome")
            .in_("id", exercicio_ids)
            .execute()
            .data or []
        )
        nomes_por_id = {e["id"]: e.get("nome") for e in exs}

    def fmt(v):
        return "-" if v is None or v == "" else str(v)

    def fmt_line(carga, series, reps):
        s = fmt(series)
        r = fmt(reps)
        c = fmt(carga)
        return f"{s}x{r} · {c}kg" if c != "-" else f"{s}x{r}"

    mudancas = []
    for s in itens_sessao:
        ex_id = s.get("exercicio_id")
        b = base.get(ex_id)
        if not b:
            continue

        if (
            s.get("carga") != b.get("carga")
            or s.get("series") != b.get("series")
            or s.get("repeticoes") != b.get("repeticoes")
        ):
            nome = nomes_por_id.get(ex_id) or "Exercício"

            mudancas.append({
                "nome": nome,
                "antes": fmt_line(b.get("carga"), b.get("series"), b.get("repeticoes")),
                "depois": fmt_line(s.get("carga"), s.get("series"), s.get("repeticoes")),
            })

    resumo = _resumo_sessao(usuario_id, sessao, itens_sessao, nomes_por_id)

    return render_template(
        "sessao_finalizada.html",
        sessao_id=sessao_id,
        resumo=resumo,
        total_mudancas=len(mudancas),
        mudancas=mudancas
    )

@app.route("/sessao_exercicio/<sxe_id>/concluir", methods=["POST"])
@login_required
def concluir_sessao_exercicio(sxe_id):
    assert_sessao_exercicio_owner(sxe_id)

    data = request.get_json(silent=True) or {}
    concluido = data.get("concluido")

    # se não vier true/false, alterna
    if concluido is None:
        atual = supabase.table("treino_sessao_exercicios") \
            .select("concluido") \
            .eq("id", sxe_id) \
            .single() \
            .execute().data
        concluido = not bool((atual or {}).get("concluido"))
    else:
        concluido = bool(concluido)

    supabase.table("treino_sessao_exercicios").update({
        "concluido": concluido,
        "concluido_em": datetime.now(timezone.utc).isoformat() if concluido else None
    }).eq("id", sxe_id).execute()

    return jsonify({"ok": True, "concluido": concluido})


@app.route("/sessao/<sessao_id>/aplicar_ao_treino_v2", methods=["POST"], endpoint="aplicar_sessao_ao_treino_v2")
@login_required
def aplicar_sessao_ao_treino_v2(sessao_id):
    usuario_id = session["usuario_id"]

    sessao = (
        supabase
        .table("treino_sessoes")
        .select("id, usuario_id, treino_id")
        .eq("id", sessao_id)
        .single()
        .execute()
        .data
    )

    if not sessao or sessao.get("usuario_id") != usuario_id:
        abort(403)

    treino_id = sessao["treino_id"]

    itens_sessao = (
        supabase
        .table("treino_sessao_exercicios")
        .select("exercicio_id, carga, series, repeticoes")
        .eq("sessao_id", sessao_id)
        .execute()
        .data or []
    )

    for item in itens_sessao:
        supabase.table("treinos_exercicios").update({
            "carga": item.get("carga"),
            "series": item.get("series"),
            "repeticoes": item.get("repeticoes"),
        }).eq("treino_id", treino_id).eq("exercicio_id", item["exercicio_id"]).execute()

    return redirect("/menu")


@app.route("/cadastro", methods=["GET", "POST"])
def cadastro():
    if request.method == "POST":
        nome = (request.form.get("nome") or "").strip()
        senha = (request.form.get("senha") or "").strip()
        email_recuperacao = (request.form.get("email_recuperacao") or "").strip()

        if not nome or not senha:
            flash("Preencha nome e senha.", "warning")
            return render_template("cadastro.html"), 400

        if len(senha) < 6:
            flash("A senha precisa ter pelo menos 6 caracteres.", "warning")
            return render_template("cadastro.html"), 400

        # 1) cria usuário no Supabase Auth (email interno)
        internal_email = _username_to_internal_email(nome)
        r = _auth_signup(internal_email, senha, nome=nome)
        if r.status_code >= 400:
            # Mostra o motivo real (antes qualquer erro virava "nome já em uso")
            try:
                err = r.json() or {}
            except Exception:
                err = {}
            code = str(err.get("error_code") or err.get("code") or "").lower()
            msg = str(err.get("msg") or err.get("message") or err.get("error_description") or "").lower()
            app.logger.warning("Cadastro falhou (%s): %s %s", r.status_code, code, msg)

            if "already" in msg or "exists" in code or "already" in code:
                flash("Esse nome já tem conta (maiúsculas, acentos e espaços não contam: "
                      "\"João Silva\" é o mesmo que \"joaosilva\"). Escolha outro nome "
                      "ou, se a conta é sua, faça login.", "danger")
            elif "password" in msg or "password" in code:
                flash("Senha fraca: use pelo menos 6 caracteres.", "danger")
            elif r.status_code == 429 or "rate" in msg:
                flash("Muitas tentativas seguidas. Espere um minuto e tente de novo.", "danger")
            else:
                flash("Não foi possível cadastrar agora. Tente novamente.", "danger")
            return render_template("cadastro.html"), 400

        payload = r.json() or {}
        # Quando confirmação de email está OFF, normalmente já retorna tokens
        access_token = payload.get("access_token") or (payload.get("session") or {}).get("access_token")
        refresh_token = payload.get("refresh_token") or (payload.get("session") or {}).get("refresh_token")
        user = payload.get("user") or (payload.get("session") or {}).get("user") or {}
        user_id = user.get("id")

        if not access_token or not user_id:
            flash("Usuário criado, mas falta sessão. Desligue a confirmação de email no Supabase ou faça login.", "warning")
            return redirect("/login")

        # 2) cria/atualiza perfil (dados extras)
        try:
            sb = get_supabase_client(access_token)
            sb.table("perfis").upsert({
                "id": user_id,
                "nome": nome,
                "email_recuperacao": email_recuperacao or None,
            }).execute()
        except Exception:
            # se falhar, ainda permite login
            pass

        # 3) cria sessão no Flask
        session.clear()
        session["access_token"] = access_token
        session["refresh_token"] = refresh_token
        session["usuario_id"] = user_id
        session.permanent = True
        session["nome"] = nome

        flash("Conta criada com sucesso!", "success")
        return redirect(url_for("perfil")) if _is_admin() else redirect("/menu")

    return render_template("cadastro.html")




@app.get("/exportar/historico.csv")
@login_required
def exportar_historico_csv():
    """Baixa todo o histórico de treinos finalizados em CSV (abre no Excel / Google Planilhas)."""
    import csv
    from io import StringIO
    uid = session["usuario_id"]
    tz_br = ZoneInfo("America/Sao_Paulo")
    sessoes = (supabase.table("treino_sessoes").select("id,treino_id,iniciado_em,finalizado_em,observacao")
               .eq("usuario_id", uid).not_.is_("finalizado_em", "null")
               .order("iniciado_em").limit(5000).execute().data) or []
    t_ids = list({s["treino_id"] for s in sessoes if s.get("treino_id")})
    nomes_treino = {}
    for i in range(0, len(t_ids), 150):
        for r in (supabase.table("treinos").select("id,nome").in_("id", t_ids[i:i + 150]).execute().data) or []:
            nomes_treino[r["id"]] = r.get("nome") or ""
    execs = []
    ids = [s["id"] for s in sessoes]
    for i in range(0, len(ids), 150):
        execs += (supabase.table("treino_sessao_exercicios")
                  .select("id,sessao_id,exercicio_id,carga,series,repeticoes,comentario,ordem")
                  .in_("sessao_id", ids[i:i + 150]).limit(10000).execute().data) or []
    series = _series_da_sessao([e["id"] for e in execs]) if execs else {}
    ex_map = _get_exercicios_by_ids_cached(list({e["exercicio_id"] for e in execs if e.get("exercicio_id")}),
                                           cols="id, nome, grupo") if execs else {}
    por_sessao = defaultdict(list)
    for e in execs:
        por_sessao[e["sessao_id"]].append(e)

    def br(iso):
        try:
            return datetime.fromisoformat(str(iso).replace("Z", "+00:00")).astimezone(tz_br)
        except Exception:
            return None

    def num_br(v):
        v = _num(v)
        return "" if v is None else _fmt_kg(v)

    buf = StringIO()
    w = csv.writer(buf, delimiter=";")   # ";" = Excel em português abre certinho
    w.writerow(["Data", "Hora", "Duração (min)", "Treino", "Exercício", "Grupo", "Série", "Tipo",
                "Carga (kg)", "Repetições", "Feita", "Comentário", "Observação do treino"])
    tipos = {"N": "Normal", "A": "Aquecimento", "D": "Drop-set"}
    for s in sessoes:
        ini, fim = br(s.get("iniciado_em")), br(s.get("finalizado_em"))
        dur = int((fim - ini).total_seconds() // 60) if ini and fim else ""
        base = [ini.strftime("%d/%m/%Y") if ini else "", ini.strftime("%H:%M") if ini else "", dur,
                nomes_treino.get(s.get("treino_id"), "")]
        for e in sorted(por_sessao.get(s["id"], []), key=lambda x: x.get("ordem") or 0):
            ex = ex_map.get(e.get("exercicio_id")) or {}
            meio = [ex.get("nome", ""), ex.get("grupo", "")]
            lst = series.get(e["id"]) or []
            if lst:
                for k in lst:
                    w.writerow(base + meio + [k.get("numero_serie"), tipos.get(k.get("tipo") or "N", ""),
                                              num_br(k.get("carga")), k.get("repeticoes") or "",
                                              "sim" if k.get("concluida") else "não", e.get("comentario") or "",
                                              s.get("observacao") or ""])
            else:
                w.writerow(base + meio + [f"{e.get('series') or ''} séries", "Normal", num_br(e.get("carga")),
                                          e.get("repeticoes") or "", "", e.get("comentario") or "", s.get("observacao") or ""])
    nome = f"treino-tracker-historico-{date.today().isoformat()}.csv"
    resp = app.response_class("\ufeff" + buf.getvalue(), mimetype="text/csv; charset=utf-8")  # BOM: acentos no Excel
    resp.headers["Content-Disposition"] = f'attachment; filename="{nome}"'
    resp.headers["Cache-Control"] = "no-store"
    return resp


@app.get("/programas")
@login_required
def programas():
    return render_template("programas.html", programas=conteudo_treino.PROGRAMAS)


@app.post("/programas/<slug>/usar")
@login_required
def usar_programa(slug):
    """Cria os treinos do programa na conta do usuário (com séries e reps sugeridas)."""
    prog = conteudo_treino.programa(slug)
    if not prog:
        abort(404)
    uid = session["usuario_id"]
    nomes = {e[0] for t_ in prog["treinos"] for e in t_["exercicios"]}
    try:
        rows = (get_supabase_client(use_service_role=True).table("exercicios").select("id,nome")
                .in_("nome", list(nomes)).execute().data) or []
    except Exception:
        rows = []
    por_nome = {}
    for r in rows:
        por_nome.setdefault(r["nome"], r["id"])  # se houver repetido, fica o primeiro
    try:
        ult = (supabase.table("treinos").select("ordem").eq("usuario_id", uid)
               .order("ordem", desc=True).limit(1).execute().data) or []
        ordem = int(ult[0].get("ordem") or 0) if ult else 0
    except Exception:
        ordem = 0
    criados = 0
    for tr in prog["treinos"]:
        ordem += 1
        novo = supabase.table("treinos").insert({"nome": tr["nome"], "usuario_id": uid, "ordem": ordem}).execute().data
        if not novo:
            continue
        tid = novo[0]["id"]
        linhas = []
        for k, (nome, series, reps) in enumerate(tr["exercicios"], start=1):
            if por_nome.get(nome):
                linhas.append({"treino_id": tid, "exercicio_id": por_nome[nome], "series": series,
                               "repeticoes": reps, "ordem": k})
        if linhas:
            supabase.table("treinos_exercicios").insert(linhas).execute()
        criados += 1
    _invalidate_treinos_cache(uid)
    flash(f"Programa \"{prog['nome']}\" adicionado: {criados} treino(s) em Meus treinos. Ajuste as cargas no 1º treino.", "success")
    return redirect(url_for("ver_treinos"))


def _meta_semanal(usuario_id):
    """Meta de treinos por semana (1-7). Guardada em perfis.meta_semanal; cache na sessão."""
    m = session.get("meta_semanal")
    if m:
        return int(m)
    m = 3
    try:
        r = (get_supabase_client(use_service_role=True).table("perfis").select("meta_semanal")
             .eq("id", usuario_id).limit(1).execute().data) or []
        if r and r[0].get("meta_semanal"):
            m = int(r[0]["meta_semanal"])
    except Exception:
        pass  # coluna ainda não criada: usa 3
    session["meta_semanal"] = m
    return m


@app.post("/meta_semanal")
@login_required
def salvar_meta_semanal():
    try:
        meta = int((request.get_json(silent=True) or request.form).get("meta"))
        if not 1 <= meta <= 7:
            raise ValueError
    except Exception:
        return jsonify({"ok": False, "error": "Escolha de 1 a 7 treinos por semana."}), 400
    uid = session["usuario_id"]
    try:
        get_supabase_client(use_service_role=True).table("perfis").update({"meta_semanal": meta}).eq("id", uid).execute()
        salvo = True
    except Exception:
        salvo = False  # sem a coluna no banco: vale só nesta sessão
    session["meta_semanal"] = meta
    return jsonify({"ok": True, "salvo": salvo})


@app.route('/menu')
@login_required
def menu():
    if _is_admin():
        return redirect(url_for("perfil"))
    if _is_coach_mode():
        return redirect(url_for("coach_dashboard"))

    usuario_id = session.get("usuario_id")

    featured_treino_name = "Meus treinos"
    total_treinos = 0
    last7_sessions = 0
    last7_flags = [False] * 7
    last_workout_name = ""
    last_workout_sub = "Abra seu histórico"
    checkin_weight_text = "Sem registro"
    checkin_sub = "Faça seu 1º check-in"

    def _parse_iso_dt(value):
        if not value:
            return None
        try:
            return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except Exception:
            return None

    def _fmt_br_date(value):
        dt = _parse_iso_dt(value)
        if dt:
            return dt.strftime("%d/%m")
        try:
            return datetime.strptime(str(value), "%Y-%m-%d").strftime("%d/%m")
        except Exception:
            return ""

    # As 3 consultas principais rodam ao mesmo tempo (antes eram uma depois da outra)
    def _q_treinos():
        # (antes ordenava por "created_at", coluna que não existe: a consulta falhava e o início mostrava 0 treinos)
        return (supabase.table("treinos").select("id,nome").eq("usuario_id", usuario_id)
                .order("ordem").execute()).data or []

    def _q_sessoes():
        return (supabase.table("treino_sessoes").select("id,treino_id,iniciado_em,finalizado_em")
                .eq("usuario_id", usuario_id).order("iniciado_em", desc=True).execute()).data or []

    def _q_checkin():
        return (supabase.table("checkins").select("data,peso").eq("usuario_id", usuario_id)
                .order("data", desc=True).limit(1).execute()).data or []

    def _q_notif():
        # já deixa o sininho pronto enquanto o resto carrega (senão ele consulta depois, em fila)
        if not _cache_fresh(_NOTIF_CACHE.get(usuario_id)):
            _NOTIF_CACHE[usuario_id] = (_time.time(), dict(_compute_notification_badge(usuario_id)))

    _r = _em_paralelo(treinos=_q_treinos, sessoes=_q_sessoes, checkin=_q_checkin,
                      meta=lambda: _meta_semanal(usuario_id), notif=_q_notif)
    treinos = _r["treinos"] or []

    total_treinos = len(treinos)
    if treinos:
        featured_treino_name = (treinos[0].get("nome") or "Meu treino").strip() or "Meu treino"

    sessoes = _r["sessoes"] or []

    treinos_map = {t.get("id"): (t.get("nome") or "Treino") for t in treinos if t.get("id")}
    treino_ids = [s.get("treino_id") for s in sessoes if s.get("treino_id") and s.get("treino_id") not in treinos_map]
    if treino_ids:
        try:
            extra_treinos = supabase.table("treinos").select("id,nome").in_("id", treino_ids).execute().data or []
            for t in extra_treinos:
                if t.get("id"):
                    treinos_map[t["id"]] = t.get("nome") or "Treino"
        except Exception:
            pass

    today = date.today()
    recent_days = [today - timedelta(days=i) for i in range(6, -1, -1)]
    active_days = set()
    for s in sessoes:
        raw_dt = s.get("finalizado_em") or s.get("iniciado_em")
        dt = _parse_iso_dt(raw_dt)
        if dt:
            active_days.add(dt.date())

    weekday_labels = ["SEG", "TER", "QUA", "QUI", "SEX", "SÁB", "DOM"]
    last7_days = []
    for d in recent_days:
        last7_days.append({
            "label": weekday_labels[d.weekday()],
            "day": d.strftime("%d"),
            "active": d in active_days,
            "today": d == today,
        })

    last7_flags = [item["active"] for item in last7_days]
    last7_sessions = sum(last7_flags)

    if sessoes:
        last_session = sessoes[0]
        last_workout_name = treinos_map.get(last_session.get("treino_id"), "Ver histórico")
        raw_last = last_session.get("finalizado_em") or last_session.get("iniciado_em")
        dt_last = _parse_iso_dt(raw_last)
        if dt_last:
            diff = (today - dt_last.date()).days
            if diff <= 0:
                last_workout_sub = "Treinado hoje"
            elif diff == 1:
                last_workout_sub = "Treinado ontem"
            else:
                last_workout_sub = f"Treinado em {_fmt_br_date(raw_last)}"

    # Sessao em andamento (iniciada e nao finalizada): o card "Historico" vira "Continuar treino".
    # Mesma regra do botao "Iniciar": sessao aberta = finalizado_em vazio.
    resume_session_id = None
    resume_name = ""
    resume_sub = ""
    aberta = next((s for s in sessoes if not s.get("finalizado_em")), None)
    if aberta and aberta.get("id"):
        resume_session_id = aberta["id"]
        resume_name = treinos_map.get(aberta.get("treino_id"), "Treino")
        resume_sub = "Toque para continuar"
        dt_ini = _parse_iso_dt(aberta.get("iniciado_em"))
        if dt_ini:
            try:
                tz_br = ZoneInfo("America/Sao_Paulo")
                dt_br = (dt_ini if dt_ini.tzinfo else dt_ini.replace(tzinfo=timezone.utc)).astimezone(tz_br)
                dias = (datetime.now(tz_br).date() - dt_br.date()).days
                if dias <= 0:
                    resume_sub = f"Iniciado hoje às {dt_br.strftime('%H:%M')}"
                elif dias == 1:
                    resume_sub = "Iniciado ontem"
                else:
                    resume_sub = f"Iniciado em {dt_br.strftime('%d/%m')}"
            except Exception:
                pass

    latest_checkin = _r["checkin"] or []

    if latest_checkin:
        ck = latest_checkin[0]
        peso = ck.get("peso")
        if peso is not None and str(peso).strip() != "":
            try:
                checkin_weight_text = f"{float(peso):.1f} kg".replace('.', ',')
            except Exception:
                checkin_weight_text = f"{peso} kg"
            checkin_sub = f"Último em {_fmt_br_date(ck.get('data')) or 'data recente'}"
        else:
            checkin_weight_text = "Sem peso"
            checkin_sub = f"Último em {_fmt_br_date(ck.get('data')) or 'data recente'}"

    # Meta semanal e sequência (usa as sessões já carregadas: nenhuma consulta extra)
    _tz_br = ZoneInfo("America/Sao_Paulo")
    _datas_fin = [estatisticas.data_local(s.get("finalizado_em"), _tz_br) for s in sessoes if s.get("finalizado_em")]
    semana = estatisticas.semanas(_datas_fin, _r["meta"] or _meta_semanal(usuario_id), datetime.now(_tz_br).date())

    return render_template(
        "menu.html",
        semana=semana,
        featured_treino_name=featured_treino_name,
        total_treinos=total_treinos,
        last7_sessions=last7_sessions,
        last7_flags=last7_flags,
        last7_days=last7_days,
        last_workout_name=last_workout_name,
        last_workout_sub=last_workout_sub,
        resume_session_id=resume_session_id,
        resume_name=resume_name,
        resume_sub=resume_sub,
        checkin_weight_text=checkin_weight_text,
        checkin_sub=checkin_sub,
    )


@app.get('/exercicios')
@login_required
def exercicios_alias():
    # Algumas versões antigas/prefetch chamam /exercicios. Mantemos um alias para evitar 404.
    return redirect(url_for('menu'))


@app.route("/prs")
@login_required
def prs():
    """Recordes pessoais por exercício + sequência semanal + conquistas."""
    uid = session["usuario_id"]
    tz_br = ZoneInfo("America/Sao_Paulo")
    try:
        sessoes = (supabase.table("treino_sessoes").select("id,finalizado_em")
                   .eq("usuario_id", uid).not_.is_("finalizado_em", "null")
                   .order("finalizado_em", desc=True).limit(1000).execute().data) or []
    except Exception:
        sessoes = []
    sessao_data = {s["id"]: estatisticas.data_local(s.get("finalizado_em"), tz_br) for s in sessoes}
    ids = list(sessao_data)

    execs = []
    for i in range(0, len(ids), 150):
        try:
            execs += (supabase.table("treino_sessao_exercicios")
                      .select("id,sessao_id,exercicio_id,carga,series,repeticoes")
                      .in_("sessao_id", ids[i:i + 150]).limit(5000).execute().data) or []
        except Exception:
            app.logger.exception("prs: execucoes")
    # séries detalhadas (quando existem) para recordes mais precisos
    por_sxe = _series_da_sessao([e["id"] for e in execs][:3000]) if execs else {}
    for e in execs:
        e["series_lista"] = por_sxe.get(e["id"]) or []

    ex_ids = list({e["exercicio_id"] for e in execs if e.get("exercicio_id")})
    ex_map = _get_exercicios_by_ids_cached(ex_ids, cols="id, nome, grupo") if ex_ids else {}
    lista = estatisticas.recordes(execs, sessao_data, ex_map)
    for r in lista:
        r["data_txt"] = r["data_carga"].strftime("%d/%m/%y") if r.get("data_carga") else ""

    semana = estatisticas.semanas(list(sessao_data.values()), _meta_semanal(uid), datetime.now(tz_br).date())

    vol_treino = defaultdict(float)
    for e in execs:
        rs = [s for s in e["series_lista"] if s.get("concluida") and (s.get("tipo") or "N") != "A"]
        if rs:
            vol_treino[e["sessao_id"]] += sum((_num(s.get("carga")) or 0) * (s.get("repeticoes") or 0) for s in rs)
        else:
            try:
                vol_treino[e["sessao_id"]] += (_num(e.get("carga")) or 0) * int(e.get("series") or 0) * int(e.get("repeticoes") or 0)
            except Exception:
                pass
    try:
        n_check = len((supabase.table("checkins").select("id").eq("usuario_id", uid).limit(50).execute().data) or [])
    except Exception:
        n_check = 0
    medalhas = estatisticas.conquistas({
        "total": semana["total"], "melhor_sequencia": semana["melhor_sequencia"], "exercicios": len(lista),
        "maior_volume_treino": max(vol_treino.values()) if vol_treino else 0, "checkins": n_check,
    })
    return render_template("prs.html", prs=lista, semana=semana, conquistas=medalhas,
                           n_conquistas=sum(1 for m in medalhas if m["ok"]))



# =========================
# Modo Personal (Personal)
# =========================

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
            .eq("nome", student_name)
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
        nome = (request.form.get("nome") or "").strip()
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
        except Exception as e:
            flash(f"Erro ao criar treino: {e}", "danger")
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
    exercicios = _get_exercicios_cached()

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
    exercicios_ids = [e for e in exercicios_ids if (e or "").strip()]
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
    except Exception as e:
        flash(f"Erro ao adicionar exercícios: {e}", "danger")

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
        .select("id, exercicio_id, carga, repeticoes, comentario, ordem, concluido, exercicios!fk_exercicio(nome,grupo)")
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

    def _to_int(v):
        try:
            return int(v)
        except Exception:
            return None

    carga = (request.form.get("carga") or "").strip()
    repeticoes = _to_int((request.form.get("repeticoes") or "").strip())
    series = _to_int((request.form.get("series") or "").strip())
    comentario = (request.form.get("comentario") or "").strip()

    # normaliza carga: se vazio, salva null
    carga_val = None
    if carga != "":
        # mantém string (pode ser "40" ou "40kg" dependendo de como você usa)
        carga_val = carga

    update = {
        "carga": carga_val,
        "repeticoes": repeticoes,
        "series": series,
        "comentario": comentario if comentario != "" else None,
    }

    try:
        supabase.table("treinos_exercicios").update(update).eq("id", te_id).execute()
        flash("Exercício atualizado!", "success")
    except Exception as e:
        flash(f"Erro ao atualizar: {e}", "danger")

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
        supabase.table("treinos_exercicios").delete().eq("id", te_id).execute()
        flash("Exercício removido.", "success")
    except Exception as e:
        flash(f"Erro ao remover: {e}", "danger")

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
    except Exception as e:
        flash(f"Erro ao reordenar: {e}", "danger")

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
        supabase.table("personal_student_links").insert({
            "personal_id": personal_id,
            "student_id": student_id,
            "permissions": default_perms,
        }).execute()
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

@app.route('/analytics')
@login_required
def analytics():
    """Dashboard simples de graficos por exercicio."""
    usuario_id = session['usuario_id']

    # pega as sessoes finalizadas do usuario
    sessoes = (supabase.table('treino_sessoes')
        .select('id')
        .eq('usuario_id', usuario_id)
        .not_.is_('finalizado_em', 'null')
        .order('finalizado_em', desc=True)
        .limit(500)
        .execute().data) or []

    sessao_ids = [s['id'] for s in sessoes if s.get('id')]
    if not sessao_ids:
        return render_template('analytics.html', exercicios=[])

    # pega exercicios usados nessas sessoes
    sxes = (supabase.table('treino_sessao_exercicios')
        .select('exercicio_id')
        .in_('sessao_id', sessao_ids)
        .execute().data) or []

    ex_ids = sorted({r.get('exercicio_id') for r in sxes if r.get('exercicio_id')})
    if not ex_ids:
        return render_template('analytics.html', exercicios=[])

    exs = (supabase.table('exercicios')
        .select('id,nome,grupo')
        .in_('id', ex_ids)
        .order('grupo')
        .execute().data) or []

    # ordena por grupo/nome
    exs.sort(key=lambda e: ((e.get('grupo') or ''), (e.get('nome') or '')))
    return render_template('analytics.html', exercicios=exs)


@app.route("/analytics/exercicio/<exercicio_id>")
@login_required
def analytics_exercicio(exercicio_id):
    usuario_id = session.get("usuario_id")
    if not usuario_id:
        return redirect(url_for("login"))

    ex_res = supabase.table("exercicios").select("id,nome,grupo,gif").eq("id", exercicio_id).limit(1).execute()
    if not ex_res.data:
        abort(404)
    exercicio = ex_res.data[0]

    tz_br = ZoneInfo("America/Sao_Paulo")
    sessoes = (supabase.table("treino_sessoes").select("id, finalizado_em")
               .eq("usuario_id", usuario_id).not_.is_("finalizado_em", "null")
               .order("finalizado_em", desc=True).limit(300).execute().data) or []
    sessao_dt = {s["id"]: s.get("finalizado_em") for s in sessoes}

    rows = []
    if sessao_dt:
        rows = (supabase.table("treino_sessao_exercicios")
                .select("id, sessao_id, carga, series, repeticoes")
                .eq("exercicio_id", exercicio_id).in_("sessao_id", list(sessao_dt))
                .limit(2000).execute().data) or []
    por_sxe = _series_da_sessao([r["id"] for r in rows]) if rows else {}

    # um ponto por treino: carga máxima, melhor 1RM estimado e volume total (sem aquecimento)
    pontos = []
    for r in rows:
        feitas = [s for s in (por_sxe.get(r["id"]) or []) if s.get("concluida") and (s.get("tipo") or "N") != "A"]
        if feitas:
            pares = [(_num(s.get("carga")), s.get("repeticoes")) for s in feitas]
        else:
            try:
                n = int(r.get("series") or 0) or 1
            except Exception:
                n = 1
            pares = [(_num(r.get("carga")), r.get("repeticoes"))] * n
        cargas = [c for c, _ in pares if c is not None]
        if not cargas:
            continue
        est = [e for e in (estatisticas.e1rm(c, p) for c, p in pares) if e]
        vol = sum((c or 0) * (int(p) if p else 0) for c, p in pares)
        iso = sessao_dt.get(r["sessao_id"])
        try:
            dt = datetime.fromisoformat(str(iso).replace("Z", "+00:00")).astimezone(tz_br)
        except Exception:
            continue
        pontos.append({"t": dt.isoformat(), "d": dt.strftime("%d/%m"), "carga": max(cargas),
                       "e1rm": max(est) if est else None, "volume": round(vol, 1)})
    pontos.sort(key=lambda x: x["t"])

    resumo = None
    if pontos:
        ult, pri = pontos[-1], pontos[0]
        resumo = {
            "max_carga": max(p["carga"] for p in pontos),
            "max_e1rm": max((p["e1rm"] or 0) for p in pontos) or None,
            "ultima": ult["carga"], "vezes": len(pontos),
            "evolucao": round(ult["carga"] - pri["carga"], 1) if len(pontos) > 1 else None,
        }
    return render_template("analytics_exercicio.html", exercicio=exercicio, pontos=pontos, resumo=resumo,
                           instrucao=conteudo_treino.instrucao_para(exercicio.get("nome")))


@app.route("/checkins", methods=["GET", "POST"])
@login_required
def checkins():
    """Check-in de peso e medidas."""
    usuario_id = session.get("usuario_id")
    if not usuario_id:
        return redirect(url_for("login"))

    if request.method == "POST":
        data_str = (request.form.get("data") or "").strip()
        if not data_str:
            data_str = date.today().isoformat()

        payload = {
            "usuario_id": usuario_id,
            "data": data_str,
            "peso": _num(request.form.get("peso")),
            "cintura": _num(request.form.get("cintura")),
            "peito": _num(request.form.get("peito")),
            "braco": _num(request.form.get("braco")),
            "quadril": _num(request.form.get("quadril")),
        }

        # evita gravar linha totalmente vazia (só data)
        if all(payload.get(k) is None for k in ["peso", "cintura", "peito", "braco", "quadril"]):
            flash("Preencha pelo menos um campo (peso ou medida).", "warning")
            return redirect(url_for("checkins"))

        try:
            # upsert por (usuario_id,data) (requer UNIQUE no banco)
            supabase.table("checkins").upsert(payload, on_conflict="usuario_id,data").execute()
            flash("Check-in salvo!", "success")
        except Exception:
            flash("Não foi possível salvar o check-in agora.", "danger")

        return redirect(url_for("checkins"))

    # GET: lista + dados para gráfico
    rows = (
        supabase.table("checkins")
        .select("id,data,peso,cintura,peito,braco,quadril")
        .eq("usuario_id", usuario_id)
        .order("data", desc=True)
        .limit(365)
        .execute()
        .data
        or []
    )

    # para tabela (mais recente primeiro)
    checkins_desc = rows

    # para gráfico (mais antigo -> mais novo)
    checkins_asc = list(reversed(rows))

    def _fmt_date_label(d):
        if not d:
            return ""
        try:
            dt = datetime.fromisoformat(str(d))
            return dt.strftime("%d/%m")
        except Exception:
            s = str(d)
            if len(s) >= 10 and s[4] == "-":
                # YYYY-MM-DD
                return f"{s[8:10]}/{s[5:7]}"
            return s

    labels = [_fmt_date_label(r.get("data")) for r in checkins_asc]
    peso = [_num(r.get("peso")) for r in checkins_asc]
    cintura = [_num(r.get("cintura")) for r in checkins_asc]
    peito = [_num(r.get("peito")) for r in checkins_asc]
    braco = [_num(r.get("braco")) for r in checkins_asc]
    quadril = [_num(r.get("quadril")) for r in checkins_asc]

    # tendência simples (último vs anterior)
    delta_peso = None
    if len(checkins_desc) >= 2:
        a = _num(checkins_desc[0].get("peso"))
        b = _num(checkins_desc[1].get("peso"))
        if a is not None and b is not None:
            delta_peso = a - b

    pontos = [{"d": _fmt_date_label(r.get("data")), "peso": _num(r.get("peso")), "cintura": _num(r.get("cintura")),
               "peito": _num(r.get("peito")), "braco": _num(r.get("braco")), "quadril": _num(r.get("quadril"))}
              for r in checkins_asc]
    for c in checkins_desc:
        c["data_txt"] = _fmt_date_label(c.get("data"))
    fotos = fotos_progresso.listar(usuario_id)

    return render_template(
        "checkins.html",
        pontos=pontos,
        fotos=fotos,
        hoje=date.today().isoformat(),
        checkins=checkins_desc,
        labels=labels,
        peso=peso,
        cintura=cintura,
        peito=peito,
        braco=braco,
        quadril=quadril,
        delta_peso=delta_peso,
    )

@app.route('/grupos', methods=['GET', 'POST'])
@login_required
def grupos():
    if request.method == 'POST':
        grupos_selecionados = [g.strip() for g in request.form.getlist('grupos') if (g or "").strip()]
        if not grupos_selecionados:
            flash("Selecione pelo menos um grupo.", "warning")
            return redirect(url_for("grupos"))
        return redirect(url_for('criar_treino_grupos', grupos=",".join(grupos_selecionados)))

    try:
        grupos_unicos = _get_grupos_cached()
    except Exception as e:
        flash(f"Erro ao carregar grupos: {e}", "danger")
        grupos_unicos = []

    return render_template('grupos.html', grupos=grupos_unicos)


@app.route('/exercicio/<id>/detalhe', methods=["GET", "POST"])
@login_required
def exercicio_detalhe(id):
    assert_te_owner(id)

    if request.method == "POST":
        # Atualiza os campos
        carga_raw = request.form.get("carga")
        comentario = request.form.get("comentario")

        ok, carga, _, _, msg = _validate_exec_fields(carga_raw, None, None)
        if not ok:
            flash(msg, "warning")
            return redirect(url_for("exercicio_detalhe", id=id))

        try:
            supabase.table("treinos_exercicios").update({
                "carga": carga,
                "comentario": (comentario or "").strip() or None,
            }).eq("id", id).execute()
        except Exception as e:
            flash(f"Erro ao salvar: {e}", "danger")
            return redirect(url_for("exercicio_detalhe", id=id))

    # Sempre recarrega os dados do exercício após POST ou GET
    ex = supabase.table("treinos_exercicios") \
        .select("*, exercicio:exercicio_id(*)") \
        .eq("id", id).execute().data[0]

    # Extrai nome e gif da relação com a tabela `exercicios`
    ex["nome"] = ex["exercicio"]["nome"]
    ex["gif"] = ex["exercicio"]["gif"]

    return render_template("exercicio_detalhe.html", ex=ex)

@app.route("/sessao_exercicio/<sxe_id>/remover", methods=["POST"])
@login_required
def remover_sessao_exercicio(sxe_id):
    usuario_id = session["usuario_id"]

    # garante que o exercicio pertence a uma sessao do usuario
    sxe = supabase.table("treino_sessao_exercicios") \
        .select("sessao_id") \
        .eq("id", sxe_id) \
        .single() \
        .execute().data

    if not sxe:
        abort(404)

    sessao = supabase.table("treino_sessoes") \
        .select("id") \
        .eq("id", sxe["sessao_id"]) \
        .eq("usuario_id", usuario_id) \
        .single() \
        .execute().data

    if not sessao:
        abort(403)

    supabase.table("treino_sessao_exercicios") \
        .delete() \
        .eq("id", sxe_id) \
        .execute()

    return jsonify({"ok": True})

@app.route("/historico/<sessao_id>/remover", methods=["POST"])
@login_required
def remover_historico(sessao_id):
    usuario_id = session["usuario_id"]

    sessao = supabase.table("treino_sessoes") \
        .select("id") \
        .eq("id", sessao_id) \
        .eq("usuario_id", usuario_id) \
        .single() \
        .execute().data

    if not sessao:
        abort(403)

    supabase.table("treino_sessoes") \
        .delete() \
        .eq("id", sessao_id) \
        .execute()

    return redirect(url_for("historico"))


    
@app.route("/treino/<treino_id>/adicionar_exercicios", methods=["GET", "POST"])
@login_required
def adicionar_exercicios_treino(treino_id):
    assert_treino_owner(treino_id)

    def _get_sessao_ativa_id(_treino_id: str, _usuario_id: str):
        """Retorna a sessão ativa (finalizado_em IS NULL) ou None."""
        try:
            s = (
                supabase
                .table("treino_sessoes")
                .select("id")
                .eq("treino_id", _treino_id)
                .eq("usuario_id", _usuario_id)
                .is_("finalizado_em", "null")
                .order("iniciado_em", desc=True)
                .limit(1)
                .execute()
                .data
            ) or []
            return s[0]["id"] if s else None
        except Exception:
            return None

    def _get_next_ordem_sessao(_sessao_id: str) -> int:
        atual = (
            supabase
            .table("treino_sessao_exercicios")
            .select("ordem")
            .eq("sessao_id", _sessao_id)
            .order("ordem", desc=True)
            .limit(1)
            .execute()
            .data
        ) or []
        return (atual[0]["ordem"] + 1) if atual and atual[0].get("ordem") is not None else 1

    if request.method == "POST":
        selecionados = request.form.getlist("exercicios")

        if selecionados:
            # Evita duplicados no treino (filtra os já vinculados)
            existentes = (
                supabase
                .table("treinos_exercicios")
                .select("exercicio_id")
                .eq("treino_id", treino_id)
                .execute()
                .data
            ) or []
            set_existentes = {e.get("exercicio_id") for e in existentes if e.get("exercicio_id")}
            novos_ids = [ex_id for ex_id in selecionados if ex_id and ex_id not in set_existentes]

            if novos_ids:
                # entra no fim do treino (antes ia sem "ordem" e podia aparecer fora do lugar)
                try:
                    ult = (supabase.table("treinos_exercicios").select("ordem").eq("treino_id", treino_id)
                           .not_.is_("ordem", "null").order("ordem", desc=True).limit(1).execute().data) or []
                    base = int(ult[0]["ordem"]) + 1 if ult else 1
                except Exception:
                    base = len(set_existentes) + 1
                inserts = [{"treino_id": treino_id, "exercicio_id": ex_id, "ordem": base + i}
                           for i, ex_id in enumerate(novos_ids)]
                supabase.table("treinos_exercicios").insert(inserts).execute()
                try:
                    _invalidate_treinos_cache(session.get("usuario_id"))
                except Exception:
                    pass

                # Se existir sessão ativa desse treino, também adiciona os exercícios nela
                sessao_id = _get_sessao_ativa_id(treino_id, session.get("usuario_id"))
                if sessao_id:
                    ordem_base = _get_next_ordem_sessao(sessao_id)
                    sessao_inserts = []
                    for idx, ex_id in enumerate(novos_ids):
                        sessao_inserts.append({
                            "sessao_id": sessao_id,
                            "exercicio_id": ex_id,
                            "ordem": ordem_base + idx,
                        })
                    # UNIQUE(sessao_id, exercicio_id) já protege duplicados na sessão
                    supabase.table("treino_sessao_exercicios").upsert(
                        sessao_inserts,
                        on_conflict="sessao_id,exercicio_id"
                    ).execute()
                flash(f"{len(novos_ids)} exercício(s) adicionado(s) ao treino.", "success")
            else:
                flash("Esses exercícios já estavam no treino.", "info")
        else:
            flash("Marque pelo menos um exercício.", "warning")
            return redirect(url_for("adicionar_exercicios_treino", treino_id=treino_id))

        return redirect(url_for("editar_treino", id=treino_id))

    grupo = (request.args.get("grupo") or "").strip()

    q = supabase.table("exercicios").select("*").order("nome")
    if grupo:
        q = q.eq("grupo", grupo)

    exercicios = _sem_mesclados(q.execute().data or [])
    grupos = supabase.table("exercicios").select("grupo").execute().data or []
    grupos = sorted(list({g["grupo"] for g in grupos if g.get("grupo")}))

    treino = supabase.table("treinos").select("*").eq("id", treino_id).single().execute().data

    return render_template(
        "adicionar_exercicios_treino.html",
        treino=treino,
        itens=agrupar_variacoes(exercicios),   # Supino → Reto, Halter, Inclinado…
        exercicios=exercicios,
        grupos=grupos,
        grupo_atual=grupo
    )


@app.route('/vincular_exercicio', methods=['POST'])
@login_required
def vincular_exercicio():
    treino_id = request.form['treino_id']
    exercicio_id = request.form['exercicio_id']

    assert_treino_owner(treino_id)

    # Evita adicionar exercício duplicado ao treino
    ja_existe = (
        supabase
        .table("treinos_exercicios")
        .select("id")
        .eq("treino_id", treino_id)
        .eq("exercicio_id", exercicio_id)
        .limit(1)
        .execute()
        .data
    ) or []
    if ja_existe:
        return redirect(url_for('editar_treino', id=treino_id))

    # pega maior ordem atual do treino
    atual = supabase.table("treinos_exercicios") \
        .select("ordem") \
        .eq("treino_id", treino_id) \
        .order("ordem", desc=True) \
        .limit(1) \
        .execute().data

    nova_ordem = (atual[0]["ordem"] + 1) if atual and atual[0].get("ordem") is not None else 1

    supabase.table("treinos_exercicios").insert({
        "treino_id": treino_id,
        "exercicio_id": exercicio_id,
        "ordem": nova_ordem
    }).execute()

    # Se existir sessão ativa, adiciona também nela (sem duplicar)
    usuario_id = session.get("usuario_id")
    sessao = (
        supabase
        .table("treino_sessoes")
        .select("id")
        .eq("treino_id", treino_id)
        .eq("usuario_id", usuario_id)
        .is_("finalizado_em", "null")
        .order("iniciado_em", desc=True)
        .limit(1)
        .execute()
        .data
    ) or []
    if sessao:
        sessao_id = sessao[0]["id"]
        atual = (
            supabase
            .table("treino_sessao_exercicios")
            .select("ordem")
            .eq("sessao_id", sessao_id)
            .order("ordem", desc=True)
            .limit(1)
            .execute()
            .data
        ) or []
        ordem_sessao = (atual[0]["ordem"] + 1) if atual and atual[0].get("ordem") is not None else 1
        supabase.table("treino_sessao_exercicios").upsert({
            "sessao_id": sessao_id,
            "exercicio_id": exercicio_id,
            "ordem": ordem_sessao,
        }, on_conflict="sessao_id,exercicio_id").execute()

    return redirect(url_for('editar_treino', id=treino_id))

@app.route('/exercicios/<grupo>')
@login_required
def exercicios_por_grupo(grupo):
    usuario_id = session.get("usuario_id")
    # Exercícios: globais + do próprio usuário (se colunas existirem). Fallback para compatibilidade.
    try:
        # supabase-py antigo pode não ter .or_(); fazemos duas consultas e unimos
        exs = []
        seen = set()

        # Globais
        r1 = (supabase.table("exercicios")
              .select("*")
              .eq("grupo", grupo)
              .eq("is_global", True)
              .execute())
        for e in (r1.data or []):
            eid = e.get("id")
            if eid is None or eid not in seen:
                exs.append(e)
                if eid is not None:
                    seen.add(eid)

        # Do usuário
        if usuario_id:
            r2 = (supabase.table("exercicios")
                  .select("*")
                  .eq("grupo", grupo)
                  .eq("owner_id", usuario_id)
                  .execute())
            for e in (r2.data or []):
                eid = e.get("id")
                if eid is None or eid not in seen:
                    exs.append(e)
                    if eid is not None:
                        seen.add(eid)
    except Exception:
        # Caso o banco ainda não tenha as colunas is_global/owner_id
        exs = (supabase.table("exercicios")
            .select("*")
            .eq("grupo", grupo)
            .execute()
            .data)

    grupos_all = (supabase.table('grupos_musculares').select('nome').order('nome').execute().data) or []
    grupos_all = [g.get('nome') for g in grupos_all if g.get('nome')]
    exs = sorted(exs or [], key=lambda e: _normalize_exercise_name(e.get("nome") or ""))
    itens = agrupar_variacoes(exs)   # famílias (Rosca → Direta, Martelo…) + avulsos
    total = sum(len(it["variacoes"]) for it in itens)
    return render_template('exercicios_grupo.html', grupo=grupo, itens=itens, total=total,
                           grupos_all=grupos_all)


@app.route('/exercicios/criar', methods=['POST'])
@login_required
def criar_exercicio_usuario():
    """Cria um exercício do próprio usuário (nome + grupo obrigatórios).
    Retorna JSON com o exercício criado para ser usado imediatamente na UI.
    (CSRF é aplicado globalmente pelo @app.before_request)
    """
    usuario_id = session.get("usuario_id")
    if not usuario_id:
        return jsonify({"ok": False, "error": "Não autenticado."}), 401

    payload = request.get_json(silent=True) or request.form or {}
    nome = (payload.get("nome") or "").strip()
    grupo = (payload.get("grupo") or "").strip()
    instrucoes = (payload.get("instrucoes") or "").strip() or None

    if not nome:
        return jsonify({"ok": False, "error": "Informe o nome do exercício."}), 400
    if not grupo:
        return jsonify({"ok": False, "error": "Selecione o grupo muscular."}), 400

    base_payload = {
        "nome": nome,
        "grupo": grupo,
        "instrucoes": instrucoes,
        "gif": None,
        "owner_id": usuario_id,
        "is_global": False,
    }
    rich_payload = dict(base_payload)
    rich_payload.update({
        "status": "pending",
        "created_by": "user",
        "nome_normalizado": _normalize_exercise_name(nome),
    })

    try:
        try:
            res = supabase.table("exercicios").insert(rich_payload).execute()
        except Exception:
            res = supabase.table("exercicios").insert(base_payload).execute()

        created = (res.data or [None])[0]
        if not created:
            return jsonify({"ok": False, "error": "Não foi possível criar o exercício."}), 500

        return jsonify({"ok": True, "exercicio": {
            "id": created.get("id"),
            "nome": created.get("nome"),
            "grupo": created.get("grupo"),
            "gif": created.get("gif"),
            "instrucoes": created.get("instrucoes")
        }})
    except Exception as e:
        return jsonify({"ok": False, "error": f"Erro ao criar exercício: {str(e)}"}), 500


@app.route('/ver_treinos')
@login_required
def ver_treinos():
    usuario_id = session["usuario_id"]
    treinos = _get_treinos_usuario_cached(usuario_id)
    return render_template('ver_treinos.html', treinos=treinos)

@app.route("/treinos/reordenar", methods=["POST"])
@login_required
def reordenar_treinos():
    usuario_id = session["usuario_id"]

    data = request.get_json(silent=True) or {}
    ordem_ids = data.get("ordem_ids") or []

    if not isinstance(ordem_ids, list) or not ordem_ids:
        return jsonify({"ok": False, "error": "Lista vazia"}), 400

    # garante que todos os treinos pertencem ao usuário
    treinos_usuario = supabase.table("treinos") \
        .select("id") \
        .eq("usuario_id", usuario_id) \
        .execute().data or []

    ids_usuario = {t["id"] for t in treinos_usuario}
    if any(tid not in ids_usuario for tid in ordem_ids):
        return jsonify({"ok": False, "error": "Treino não pertence ao usuário"}), 403

    # atualiza ordem (1..n)
    for idx, tid in enumerate(ordem_ids, start=1):
        supabase.table("treinos").update({"ordem": idx}).eq("id", tid).execute()

    # invalida cache do usuário para refletir a nova ordem imediatamente
    _invalidate_treinos_cache(usuario_id)

    return jsonify({"ok": True})



@app.route('/excluir_treino/<id>', methods=['POST'])
@login_required
def excluir_treino(id):
    assert_treino_owner(id)  # 🔒 valida dono primeiro
    usuario_id = session.get("usuario_id")
    supabase.table("treinos_exercicios").delete().eq("treino_id", id).execute()
    supabase.table("treinos").delete().eq("id", id).execute()
    _invalidate_treinos_cache(usuario_id)
    return redirect(url_for('ver_treinos'))


@app.route('/treino/<id>')
@login_required
def treino_detalhado(id):
    assert_treino_owner(id)

    treino = supabase.table("treinos").select("*").eq("id", id).single().execute().data
    if not treino:
        abort(404)

    # Otimizacao: pega os exercicios associados + dados do exercicio em UMA query (evita N+1)
    associados = (
        supabase.table("treinos_exercicios")
        .select("id, carga, series, repeticoes, comentario, ordem, exercicios!fk_exercicio(id, nome, gif, grupo)")
        .eq("treino_id", id)
        .order("ordem")
        .execute()
        .data
    ) or []

    detalhes = []
    for a in associados:
        ex = a.get("exercicios")
        # normaliza join (as vezes vem como lista)
        if isinstance(ex, list):
            ex = ex[0] if ex else {}
        if ex is None:
            ex = {}

        detalhes.append({
            "id": a.get("id"),
            "exercicio": ex,
            "carga": a.get("carga"),
            "series": a.get("series"),
            "repeticoes": a.get("repeticoes"),
            "comentario": a.get("comentario"),
        })

    return render_template("ver_treino_detalhado.html", treino=treino, detalhes=detalhes)


@app.route("/treino/<id>/editar", methods=["GET"])
@login_required
def editar_treino(id):
    usuario_id = session["usuario_id"]

    treino = supabase.table("treinos") \
        .select("*") \
        .eq("id", id) \
        .eq("usuario_id", usuario_id) \
        .single() \
        .execute().data

    if not treino:
        abort(404)

    # ✅ força o relacionamento certo (evita PGRST201)
    associados = supabase.table("treinos_exercicios") \
        .select("id, carga, series, repeticoes, comentario, ordem, exercicios!fk_exercicio(nome, gif, grupo)") \
        .eq("treino_id", id) \
        .order("ordem") \
        .execute().data or []
    
    # normaliza o join pra sempre virar dict
    for a in associados:
        ex = a.get("exercicios")
        if isinstance(ex, list):
            a["exercicios"] = ex[0] if ex else {}
        elif ex is None:
            a["exercicios"] = {}

    return render_template("editar_treino.html", treino=treino, associados=associados)


from concurrent.futures import ThreadPoolExecutor as _TPE
_POOL = _TPE(max_workers=8, thread_name_prefix="tt-sb")
# Lote paralelo aberto DE DENTRO de outro (ex.: sininho junto com o Início) usa outras vagas:
# se dividisse as mesmas, várias telas ao mesmo tempo podiam ficar esperando umas às outras.
_POOL_INTERNO = _TPE(max_workers=8, thread_name_prefix="tt-sb2")


def _rodar_seguro(nome, fn):
    try:
        return fn()
    except Exception:
        app.logger.exception("consulta falhou: %s", nome)
        return None


def _em_paralelo(**tarefas):
    """Roda várias consultas ao Supabase AO MESMO TEMPO (em vez de uma depois da outra).
    tarefas: nome=função sem argumentos. Retorna {nome: resultado}; se uma falhar, vira None.
    O cliente do usuário (g.sb) é repassado para cada thread."""
    from flask import copy_current_request_context
    sb = g.get("sb")

    def preparar(fn):
        @copy_current_request_context
        def rodar():
            if sb is not None:
                g.sb = sb
            return fn()
        return rodar

    import threading
    nome = threading.current_thread().name
    if nome.startswith("tt-sb2"):
        # já é o segundo nível: roda em sequência (não abre um terceiro)
        return {k: _rodar_seguro(k, preparar(fn)) for k, fn in tarefas.items()}
    pool = _POOL_INTERNO if nome.startswith("tt-sb") else _POOL
    futuros = {k: pool.submit(preparar(fn)) for k, fn in tarefas.items()}
    out = {}
    for k, fu in futuros.items():
        try:
            out[k] = fu.result(timeout=25)
        except Exception:
            app.logger.exception("consulta paralela falhou: %s", k)
            out[k] = None
    return out


def _fmt_kg(v):
    """35.0 -> '35' ; 37.5 -> '37,5'"""
    if v is None:
        return ""
    return (f"{v:.2f}".rstrip("0").rstrip(".")).replace(".", ",")


def _incremento(carga):
    """Quanto subir na próxima vez: halteres/máquinas leves sobem menos."""
    return 1.0 if carga < 10 else (2.0 if carga < 20 else 2.5)


def _historico_para_sessao(usuario_id, exercicio_ids, sessao_atual_id):
    """Para cada exercício: séries da última vez, recorde de carga e sugestão de progressão.

    Retorna {exercicio_id: {"anterior": [{"carga","reps","tipo"}], "pr_carga": float|None,
                            "sugestao": {"carga","reps","texto"}|None, "quando": iso}}
    """
    out = {}
    exercicio_ids = [e for e in exercicio_ids if e]
    if not exercicio_ids:
        return out
    try:
        sessoes = (supabase.table("treino_sessoes").select("id,iniciado_em")
                   .eq("usuario_id", usuario_id).not_.is_("finalizado_em", "null")
                   .neq("id", sessao_atual_id).order("iniciado_em", desc=True)
                   .limit(300).execute().data) or []
        if not sessoes:
            return out
        ordem = {s["id"]: i for i, s in enumerate(sessoes)}
        quando = {s["id"]: s.get("iniciado_em") for s in sessoes}
        rows = (supabase.table("treino_sessao_exercicios")
                .select("id,sessao_id,exercicio_id,carga,series,repeticoes")
                .in_("sessao_id", list(ordem)).in_("exercicio_id", exercicio_ids)
                .limit(3000).execute().data) or []
    except Exception:
        app.logger.exception("historico_para_sessao")
        return out

    ultimo = {}   # exercicio_id -> sxe mais recente
    for r in rows:
        ex = r.get("exercicio_id")
        if ex not in ultimo or ordem.get(r["sessao_id"], 1e9) < ordem.get(ultimo[ex]["sessao_id"], 1e9):
            ultimo[ex] = r

    # séries detalhadas: da última vez (anterior) e de todas (para o recorde)
    series_por_sxe = defaultdict(list)
    try:
        ids = [r["id"] for r in rows]
        for i in range(0, len(ids), 200):
            try:
                lote = (supabase.table("treino_sessao_series")
                        .select("treino_sessao_exercicio_id,numero_serie,carga,repeticoes,concluida,tipo")
                        .in_("treino_sessao_exercicio_id", ids[i:i + 200]).execute().data) or []
            except Exception:  # coluna "tipo" ainda não criada
                lote = (supabase.table("treino_sessao_series")
                        .select("treino_sessao_exercicio_id,numero_serie,carga,repeticoes,concluida")
                        .in_("treino_sessao_exercicio_id", ids[i:i + 200]).execute().data) or []
            for s in lote:
                series_por_sxe[s["treino_sessao_exercicio_id"]].append(s)
    except Exception:
        app.logger.exception("historico_para_sessao: series")

    def series_feitas(sxe):
        lst = sorted(series_por_sxe.get(sxe["id"], []), key=lambda s: s.get("numero_serie") or 0)
        feitas = [s for s in lst if s.get("concluida")]
        if feitas:  # dados reais (marcados com ✓)
            return [{"carga": _num(s.get("carga")), "reps": s.get("repeticoes"),
                     "tipo": (s.get("tipo") or "N")} for s in feitas]
        # treinos antigos: só existe o resumo do exercício
        n = int(sxe.get("series") or 0) or 1
        return [{"carga": _num(sxe.get("carga")), "reps": sxe.get("repeticoes"), "tipo": "N"}] * n

    pr = {}
    for r in rows:
        for s in series_feitas(r):
            c = s["carga"]
            if c is not None and s["tipo"] != "A":
                ex = r["exercicio_id"]
                pr[ex] = max(pr.get(ex, 0), c)

    for ex, r in ultimo.items():
        ant = series_feitas(r)
        normais = [s for s in ant if s["tipo"] != "A" and s["carga"] is not None]
        alvo = r.get("repeticoes")
        sug = None
        if normais:
            carga = max(s["carga"] for s in normais)
            reps_ok = alvo and all((s["reps"] or 0) >= int(alvo) for s in normais)
            if reps_ok:
                nova = carga + _incremento(carga)
                sug = {"carga": nova, "reps": alvo,
                       "texto": f"Você fez todas as reps com {_fmt_kg(carga)} kg. Tente {_fmt_kg(nova)} kg hoje."}
            elif alvo:
                sug = {"carga": carga, "reps": alvo,
                       "texto": f"Mantenha {_fmt_kg(carga)} kg e busque {alvo} reps em todas as séries."}
        out[ex] = {"anterior": ant, "pr_carga": pr.get(ex), "sugestao": sug,
                   "quando": quando.get(r["sessao_id"])}
    return out


def _series_da_sessao(sxe_ids):
    """Séries já registradas nesta sessão: {sxe_id: [linhas ordenadas]}."""
    res = defaultdict(list)
    if not sxe_ids:
        return res
    try:
        try:
            rows = (supabase.table("treino_sessao_series")
                    .select("treino_sessao_exercicio_id,numero_serie,carga,repeticoes,concluida,tipo")
                    .in_("treino_sessao_exercicio_id", sxe_ids).execute().data) or []
        except Exception:
            rows = (supabase.table("treino_sessao_series")
                    .select("treino_sessao_exercicio_id,numero_serie,carga,repeticoes,concluida")
                    .in_("treino_sessao_exercicio_id", sxe_ids).execute().data) or []
        for r in rows:
            res[r["treino_sessao_exercicio_id"]].append(r)
        for k in res:
            res[k].sort(key=lambda s: s.get("numero_serie") or 0)
    except Exception:
        app.logger.exception("series_da_sessao")
    return res


@app.post("/sessao_exercicio/<uuid:sxe_id>/serie")
@login_required
def salvar_serie_sessao(sxe_id):
    """Salva UMA série (peso/reps/feita/tipo). JSON: {numero, carga, repeticoes, concluida, tipo}.
    Também mantém o resumo do exercício (treino_sessao_exercicios) em dia."""
    sxe_id = str(sxe_id)
    assert_sessao_exercicio_owner(sxe_id)
    d = request.get_json(silent=True) or {}
    try:
        numero = int(d.get("numero"))
        if numero < 1 or numero > 30:
            raise ValueError
    except Exception:
        return jsonify({"ok": False, "error": "Número da série inválido."}), 400
    tipo = (d.get("tipo") or "N").upper()[:1]
    if tipo not in ("N", "A", "D"):
        tipo = "N"
    reps = d.get("repeticoes")
    try:
        reps = int(reps) if reps not in (None, "") else None
    except Exception:
        reps = None
    row = {"treino_sessao_exercicio_id": sxe_id, "numero_serie": numero,
           "carga": _num(d.get("carga")), "repeticoes": reps, "concluida": bool(d.get("concluida"))}
    try:
        supabase.table("treino_sessao_series").upsert(
            {**row, "tipo": tipo}, on_conflict="treino_sessao_exercicio_id,numero_serie").execute()
    except Exception:
        # banco sem a coluna "tipo" (SQL ainda não rodado): salva sem ela
        supabase.table("treino_sessao_series").upsert(
            row, on_conflict="treino_sessao_exercicio_id,numero_serie").execute()

    # resumo do exercício: nº de séries e melhor série feita (sem aquecimento)
    try:
        todas = _series_da_sessao([sxe_id]).get(sxe_id, [])
        upd = {"series": max([s.get("numero_serie") or 0 for s in todas] + [numero])}
        feitas = [s for s in todas if s.get("concluida") and (s.get("tipo") or "N") != "A"
                  and s.get("carga") is not None]
        if feitas:
            top = max(feitas, key=lambda s: (_num(s["carga"]) or 0, s.get("repeticoes") or 0))
            upd["carga"] = _num(top["carga"])
            upd["repeticoes"] = top.get("repeticoes")
        supabase.table("treino_sessao_exercicios").update(upd).eq("id", sxe_id).execute()
    except Exception:
        app.logger.exception("salvar_serie: resumo")
    return jsonify({"ok": True})


@app.post("/sessao_exercicio/<uuid:sxe_id>/serie/<int:numero>/remover")
@login_required
def remover_serie_sessao(sxe_id, numero):
    """Remove a última série do exercício (botão "−")."""
    sxe_id = str(sxe_id)
    assert_sessao_exercicio_owner(sxe_id)
    supabase.table("treino_sessao_series").delete() \
        .eq("treino_sessao_exercicio_id", sxe_id).eq("numero_serie", numero).execute()
    supabase.table("treino_sessao_exercicios").update({"series": max(1, numero - 1)}).eq("id", sxe_id).execute()
    return jsonify({"ok": True})


@app.post("/sessao_exercicio/<uuid:sxe_id>/biset")
@login_required
def biset_sessao_exercicio(sxe_id):
    """Junta (ou separa) este exercício com o próximo em bi-set. JSON: {grupo: 'A'|null}"""
    sxe_id = str(sxe_id)
    assert_sessao_exercicio_owner(sxe_id)
    g_ = ((request.get_json(silent=True) or {}).get("grupo") or None)
    if g_ is not None:
        g_ = str(g_)[:2].upper()
    try:
        supabase.table("treino_sessao_exercicios").update({"superset": g_}).eq("id", sxe_id).execute()
    except Exception:
        return jsonify({"ok": False, "error": "Rode o SQL de séries no Supabase para usar bi-set."}), 400
    return jsonify({"ok": True})


@app.route("/sessao/<sessao_id>")
@login_required
def treino_em_andamento(sessao_id):
    usuario_id = session["usuario_id"]
    _cols = "id, exercicio_id, carga, series, repeticoes, comentario, ordem, concluido, concluido_em"

    def _sessao():
        return (supabase.table("treino_sessoes").select("id, treino_id, usuario_id, iniciado_em, finalizado_em")
                .eq("id", sessao_id).single().execute().data)

    def _itens():
        try:
            return (supabase.table("treino_sessao_exercicios").select(_cols + ", superset")
                    .eq("sessao_id", sessao_id).order("ordem").execute().data) or []
        except Exception:  # coluna "superset" ainda não criada no banco
            return (supabase.table("treino_sessao_exercicios").select(_cols)
                    .eq("sessao_id", sessao_id).order("ordem").execute().data) or []

    def _grupos():
        rows = (supabase.table("grupos_musculares").select("nome").order("nome").execute().data) or []
        return [r.get("nome") for r in rows if r.get("nome")]

    # Rodada 1 (em paralelo): sessão + itens + grupos + aquece o cache de exercícios (variações)
    r1 = _em_paralelo(sessao=_sessao, itens=_itens, grupos=_grupos, todos=_todos_exercicios_cached)
    sessao = r1["sessao"]
    # (os itens só são usados depois de confirmar que a sessão é do usuário)
    if not sessao or sessao.get("usuario_id") != usuario_id:
        abort(403)
    itens = r1["itens"] or []
    grupos_all = r1["grupos"] or []

    # Rodada 2 (em paralelo): séries, histórico, detalhes dos exercícios e nome do treino
    exercicio_ids = [i["exercicio_id"] for i in itens if i.get("exercicio_id")]
    r2 = _em_paralelo(
        series=lambda: _series_da_sessao([i["id"] for i in itens if i.get("id")]),
        hist=lambda: _historico_para_sessao(usuario_id, list(set(exercicio_ids)), sessao_id),
        ex=lambda: _get_exercicios_by_ids_cached(exercicio_ids, cols="id, nome, gif, grupo") if exercicio_ids else {},
        treino=lambda: (supabase.table("treinos").select("id, nome").eq("id", sessao["treino_id"])
                        .single().execute().data),
    )
    series_map = r2["series"] or {}
    hist = r2["hist"] or {}
    ex_map = r2["ex"] or {}
    treino = r2["treino"] or {"nome": "Treino"}

    for i in itens:
        h = hist.get(i.get("exercicio_id")) or {}
        i["hist"] = h
        lst = series_map.get(i["id"]) or []
        if not lst:  # sessão antiga sem linhas por série: monta a partir do resumo
            n = int(i.get("series") or 0) or 1
            lst = [{"numero_serie": k, "carga": i.get("carga"), "repeticoes": i.get("repeticoes"),
                    "concluida": bool(i.get("concluido")), "tipo": "N"} for k in range(1, n + 1)]
        ant = h.get("anterior") or []
        for k, s in enumerate(lst):
            s["tipo"] = (s.get("tipo") or "N")
            s["carga_txt"] = _fmt_kg(_num(s.get("carga")))
            a = ant[k] if k < len(ant) else None
            s["anterior_txt"] = (f"{_fmt_kg(a['carga'])} kg × {a['reps'] or '-'}" if a and a.get("carga") is not None
                                 else (f"{a['reps']} reps" if a and a.get("reps") else "—"))
        i["series_lista"] = lst
        i["pr_txt"] = _fmt_kg(h.get("pr_carga")) if h.get("pr_carga") else ""
        i["ultima_txt"] = " · ".join(
            f"{_fmt_kg(a['carga']) if a.get('carga') is not None else '-'}×{a.get('reps') or '-'}"
            for a in ant[:5])
        i["exercicios"] = ex_map.get(i.get("exercicio_id"), {})
        i["instrucao"] = conteudo_treino.instrucao_para(i["exercicios"].get("nome"))
        # outras variações do mesmo exercício (para o botão "Trocar variação")
        i["variacoes"] = _variacoes_do_exercicio(i.get("exercicio_id"), usuario_id)

    return render_template(
        "treino_sessao.html",
        sessao=sessao,
        treino=treino,
        itens=itens,
        grupos_all=grupos_all
    )


@app.route('/sessao/<sessao_id>/criar_exercicio_e_adicionar', methods=['POST'])
@login_required
def criar_exercicio_e_adicionar(sessao_id):
    """Cria um exercício do usuário e já adiciona na sessão atual (último da lista)."""
    usuario_id = session.get('usuario_id')
    if not usuario_id:
        return jsonify({'ok': False, 'error': 'Não autenticado.'}), 401

    # Confere se a sessão é do usuário
    sessao = (
        supabase.table('treino_sessoes')
        .select('id, usuario_id, treino_id')
        .eq('id', sessao_id)
        .single()
        .execute()
        .data
    )
    if not sessao or sessao.get('usuario_id') != usuario_id:
        return jsonify({'ok': False, 'error': 'Sessão inválida.'}), 403

    payload = request.get_json(silent=True) or request.form or {}
    nome = (payload.get('nome') or '').strip()
    grupo = (payload.get('grupo') or '').strip()
    instrucoes = (payload.get('instrucoes') or '').strip() or None

    if not nome:
        return jsonify({'ok': False, 'error': 'Informe o nome do exercício.'}), 400
    if not grupo:
        return jsonify({'ok': False, 'error': 'Selecione o grupo muscular.'}), 400

    try:
        # 1) Cria exercício do usuário
        res = (supabase.table('exercicios')
               .insert({
                   'nome': nome,
                   'grupo': grupo,
                   'instrucoes': instrucoes,
                   'gif': None,
                   'owner_id': usuario_id,
                   'is_global': False
               })
               .execute())
        created = (res.data or [None])[0]
        if not created:
            return jsonify({'ok': False, 'error': 'Não foi possível criar o exercício.'}), 500

        exercicio_id = created.get('id')

        # 2) Descobre próxima ordem na sessão
        try:
            last = (supabase.table('treino_sessao_exercicios')
                    .select('ordem')
                    .eq('sessao_id', sessao_id)
                    .order('ordem', desc=True)
                    .limit(1)
                    .execute().data) or []
            last_ord = (last[0].get('ordem') if last else 0) or 0
            next_ord = int(last_ord) + 1
        except Exception:
            next_ord = 1

        # 3) Insere na sessão (valores padrão; usuário ajusta depois)
        sxe = (supabase.table('treino_sessao_exercicios')
               .insert({
                   'sessao_id': sessao_id,
                   'exercicio_id': exercicio_id,
                   'ordem': next_ord,
                   'carga': None,
                   'series': None,
                   'repeticoes': None,
                   'comentario': None,
                   'concluido': False
               })
               .execute())
        sxe_row = (sxe.data or [None])[0]

        # 4) Também adiciona ao treino (persistência para próximas sessões)
        try:
            treino_id = sessao.get("treino_id")
            if treino_id:
                last_te = (supabase.table("treinos_exercicios")
                           .select("ordem")
                           .eq("treino_id", treino_id)
                           .order("ordem", desc=True)
                           .limit(1)
                           .execute().data) or []
                last_ord_te = int((last_te[0].get("ordem") if last_te else 0) or 0)
                next_ord_te = last_ord_te + 1
                supabase.table("treinos_exercicios").insert({
                    "treino_id": treino_id,
                    "exercicio_id": exercicio_id,
                    "ordem": next_ord_te,
                }).execute()
        except Exception:
            pass

        return jsonify({
            'ok': True,
            'exercicio': {
                'id': created.get('id'),
                'nome': created.get('nome'),
                'grupo': created.get('grupo'),
                'gif': created.get('gif'),
                'instrucoes': created.get('instrucoes')
            },
            'sxe_id': (sxe_row or {}).get('id')
        })
    except Exception as e:
        return jsonify({'ok': False, 'error': f'Erro ao criar/adicionar: {str(e)}'}), 500


# =========================
# Variações (Rosca → Direta, Martelo…): ver variacoes.py
# =========================
_ALL_EX_CACHE = {"rows": None, "ts": 0.0}


def _sem_mesclados(rows):
    """Remove exercícios unificados (status='merged') das listas de escolha."""
    return [r for r in (rows or []) if (r.get("status") or "") != "merged"]


def _todos_exercicios_cached() -> list[dict]:
    """Todos os exercícios (cache em memória, mesmo TTL do cache de exercícios)."""
    now = _time.time()
    if _ALL_EX_CACHE["rows"] is not None and now - _ALL_EX_CACHE["ts"] <= EXERCICIO_CACHE_TTL:
        return _ALL_EX_CACHE["rows"]
    # Cache compartilhado entre usuários → lê com a service_role (só leitura);
    # quem pode ver o quê é filtrado em _variacoes_do_exercicio (global ou dono).
    client = get_supabase_client(use_service_role=True) if _SUPABASE_SERVICE_ROLE_KEY else supabase
    rows = client.table("exercicios").select("*").execute().data or []
    _ALL_EX_CACHE.update(rows=rows, ts=now)
    return rows


def _variacoes_do_exercicio(exercicio_id, usuario_id) -> list[dict]:
    """Variações da mesma família visíveis para o usuário (inclui o próprio). [] se não tem família."""
    if not exercicio_id:
        return []
    try:
        rows = _todos_exercicios_cached()
    except Exception:
        return []
    atual = next((r for r in rows if str(r.get("id")) == str(exercicio_id)), None)
    if not atual:
        return []
    fam = familia_variacao(atual)[0]
    if not fam:
        return []
    out = []
    for r in rows:
        if (r.get("status") or "") == "merged":
            continue
        if not (r.get("is_global") or str(r.get("owner_id") or "") == str(usuario_id)
                or str(r.get("id")) == str(exercicio_id)):
            continue
        f, rot, ordem = familia_variacao(r)
        if f == fam:
            out.append({"id": r.get("id"), "nome": r.get("nome"), "rotulo": rot, "ordem": ordem})
    out.sort(key=lambda v: (v["ordem"], v["nome"] or ""))
    return out if len(out) > 1 else []


@app.route("/sessao_exercicio/<uuid:sxe_id>/trocar", methods=["POST"])
@login_required
def trocar_variacao_sessao_exercicio(sxe_id):
    """Troca o exercício de um item da sessão por outra variação da mesma família."""
    assert_sessao_exercicio_owner(sxe_id)
    usuario_id = session.get("usuario_id")
    data = request.get_json(silent=True) or {}
    novo_id = str(data.get("exercicio_id") or "").strip()
    if not novo_id:
        return jsonify({"ok": False, "error": "Variação inválida."}), 400
    try:
        item = (supabase.table("treino_sessao_exercicios").select("id, exercicio_id")
                .eq("id", str(sxe_id)).single().execute().data) or {}
    except Exception:
        return jsonify({"ok": False, "error": "Item não encontrado."}), 404
    permitidas = {str(v["id"]) for v in _variacoes_do_exercicio(item.get("exercicio_id"), usuario_id)}
    if novo_id not in permitidas:
        return jsonify({"ok": False, "error": "Essa variação não é do mesmo exercício."}), 400
    try:
        supabase.table("treino_sessao_exercicios").update({"exercicio_id": novo_id}).eq("id", str(sxe_id)).execute()
    except Exception as e:
        app.logger.warning("trocar variação falhou: %s", e)
        return jsonify({"ok": False, "error": "Não foi possível trocar agora."}), 400
    return jsonify({"ok": True})


@app.route("/sessao_exercicio/<uuid:sxe_id>/atualizar", methods=["POST"])
@login_required
def atualizar_sessao_exercicio(sxe_id):
    assert_sessao_exercicio_owner(sxe_id)

    # Aceita JSON (fetch) ou FormData (submit normal)
    if request.is_json:
        data = request.get_json(silent=True) or {}
        carga_raw = str(data.get("carga") or "").strip()
        series_raw = str(data.get("series") or "").strip()
        reps_raw = str(data.get("repeticoes") or "").strip()
        comentario_raw = str(data.get("comentario") or "").strip()
    else:
        carga_raw = (request.form.get("carga") or "").strip()
        series_raw = (request.form.get("series") or "").strip()
        reps_raw = (request.form.get("repeticoes") or "").strip()
        comentario_raw = (request.form.get("comentario") or "").strip()

    ok, carga, series, repeticoes, msg = _validate_exec_fields(carga_raw, series_raw, reps_raw)
    if not ok:
        return jsonify({"ok": False, "error": msg}), 400

    comentario = comentario_raw if comentario_raw != "" else None

    payload = {
        "carga": carga,
        "series": series,
        "repeticoes": repeticoes,
        "comentario": comentario,
    }

    try:
        resp = (
            supabase.table("treino_sessao_exercicios")
            .update(payload)
            .eq("id", str(sxe_id))
            .execute()
        )
    except Exception as e:
        return jsonify({"ok": False, "error": f"Erro ao salvar: {e}"}), 400

    if hasattr(resp, "error") and resp.error:
        return jsonify({"ok": False, "error": str(resp.error)}), 400

    return jsonify({"ok": True})


@app.route("/sessao/<sessao_id>/finalizar", methods=["POST"])
@login_required
def finalizar_sessao(sessao_id):
    assert_sessao_owner(sessao_id)

    observacao = (request.form.get("observacao") or "").strip() or None

    supabase.table("treino_sessoes").update({
        "finalizado_em": datetime.now(timezone.utc).isoformat(),
        "observacao": observacao
    }).eq("id", sessao_id).execute()

    return redirect(f"/sessao/{sessao_id}/finalizado_v2")


@app.route("/historico")
@login_required
def historico():
    try:
        sessoes = (
            supabase.table("treino_sessoes")
            .select("*")
            .eq("usuario_id", session.get("usuario_id"))
            .order("iniciado_em", desc=True)
            .execute()
        ).data or []
    except Exception:
        sessoes = []

    # pegar nomes dos treinos (map)
    treino_ids = list({s.get("treino_id") for s in sessoes if s.get("treino_id")})
    treinos_map = {}
    if treino_ids:
        treinos = supabase.table("treinos").select("id, nome").in_("id", treino_ids).execute().data or []
        treinos_map = {t["id"]: t["nome"] for t in treinos}

    for s in sessoes:
        s["treino_nome"] = treinos_map.get(s["treino_id"], "Treino")

    return render_template("historico_lista.html", sessoes=sessoes)


@app.route("/historico/<sessao_id>")
@login_required
def historico_detalhe(sessao_id):
    usuario_id = session["usuario_id"]

    sessao = supabase.table("treino_sessoes")         .select("*")         .eq("id", sessao_id)         .eq("usuario_id", usuario_id)         .single()         .execute().data

    if not sessao:
        abort(404)

    treino = supabase.table("treinos")         .select("*")         .eq("id", sessao["treino_id"])         .single()         .execute().data

    itens = supabase.table("treino_sessao_exercicios")         .select("id, exercicio_id, carga, series, repeticoes, comentario, ordem, exercicios(nome, gif, grupo)")         .eq("sessao_id", sessao_id)         .order("ordem")         .execute().data or []

    # ✅ Normaliza "exercicios" pra sempre ser um dict
    for it in itens:
        ex = it.get("exercicios")
        if isinstance(ex, list):
            it["exercicios"] = ex[0] if ex else {}
        elif ex is None:
            it["exercicios"] = {}

    # =========================
    # Historico inteligente: delta vs ultima exec e PR
    # =========================
    ex_ids = [it.get('exercicio_id') for it in itens if it.get('exercicio_id')]
    before_iso = sessao.get('iniciado_em')

    hist_rows = _get_exercise_history_rows(usuario_id, ex_ids, before_iso=before_iso, limit=4000)

    # organiza por exercicio_id
    last_by_ex = {}
    pr_prev_by_ex = {}
    for r in hist_rows:
        ex_id = r.get('exercicio_id')
        if not ex_id:
            continue
        carga = _num(r.get('carga'))
        # ultima exec (mais recente antes da sessao atual)
        if ex_id not in last_by_ex:
            last_by_ex[ex_id] = {
                'carga': carga,
                'series': r.get('series'),
                'repeticoes': r.get('repeticoes'),
                'iniciado_em': (r.get('treino_sessoes') or {}).get('iniciado_em')
            }
        # PR anterior (max carga antes da sessao atual)
        if carga is not None:
            pr_prev_by_ex[ex_id] = max(pr_prev_by_ex.get(ex_id, float('-inf')), carga)

    for it in itens:
        ex_id = it.get('exercicio_id')
        carga_atual = _num(it.get('carga'))
        last = last_by_ex.get(ex_id)
        last_carga = _num((last or {}).get('carga'))

        it['last_carga'] = last_carga
        it['delta_carga'] = (carga_atual - last_carga) if (carga_atual is not None and last_carga is not None) else None

        prev_pr = pr_prev_by_ex.get(ex_id)
        it['is_pr'] = bool(carga_atual is not None and (prev_pr is None or carga_atual > prev_pr))

    
    notas_sessao = (
    supabase.table("personal_notes")
    .select("id,note,created_at, personal_id, student_read_at")
    .eq("student_id", usuario_id)
    .eq("sessao_id", sessao.get("id"))
    .order("created_at", desc=True)
    .execute()
    .data
    or []
    )

    notas_treino = (
    supabase.table("personal_notes")
    .select("id,note,created_at, personal_id, student_read_at")
    .eq("student_id", usuario_id)
    .eq("treino_id", treino.get("id"))
    .order("created_at", desc=True)
    .execute()
    .data
    or []
    )


    # Marca automaticamente como lidas as notas dessa sessão ao abrir o detalhe
    try:
        supabase.table("personal_notes").update(
            {"student_read_at": datetime.now(timezone.utc).isoformat()}
        ).eq("student_id", usuario_id).eq("sessao_id", sessao_id).is_("student_read_at", "null").execute()
    except Exception:
        pass

    return render_template(
    "historico_detalhe.html",
    sessao=sessao,
    treino=treino,
    itens=itens,
    notas_sessao=notas_sessao,
    notas_treino=notas_treino,
    )



@app.route("/notas")
@login_required
@student_mode_required
def notas():
    """Inbox de notas do Personal (aluno)."""
    usuario_id = session["usuario_id"]
    notes = (
        supabase.table("personal_notes")
        .select("id, personal_id, treino_id, sessao_id, note, created_at, student_read_at")
        .eq("student_id", usuario_id)
        .order("created_at", desc=True)
        .limit(200)
        .execute()
        .data
        or []
    )

    # tentar pegar nome do personal (se houver)
    personal_ids = sorted({n.get("personal_id") for n in notes if n.get("personal_id")})
    personal_map = {}
    if personal_ids:
        try:
            rows = (
                supabase.table("perfis")
                .select("id,nome,personal_display_name")
                .in_("id", personal_ids)
                .execute()
                .data
                or []
            )
            for r in rows:
                personal_map[r["id"]] = r.get("personal_display_name") or r.get("nome") or "Personal"
        except Exception:
            pass

    for n in notes:
        n["personal_nome"] = personal_map.get(n.get("personal_id"), "Personal")
        n["is_unread"] = n.get("student_read_at") is None

    return render_template("notas.html", notes=notes)


@app.route("/notas/<note_id>/lida", methods=["POST"])
@login_required
@student_mode_required
def notas_marcar_lida(note_id):
    usuario_id = session["usuario_id"]
    try:
        supabase.table("personal_notes").update({"student_read_at": datetime.now(timezone.utc).isoformat()}).eq("id", note_id).eq("student_id", usuario_id).execute()
    except Exception:
        pass
    # volta para página anterior se possível
    return redirect(request.referrer or url_for("notas"))


@app.route("/notas/marcar_todas", methods=["POST"])
@login_required
@student_mode_required
def notas_marcar_todas():
    usuario_id = session["usuario_id"]
    try:
        # marca só as não lidas
        supabase.table("personal_notes").update({"student_read_at": datetime.now(timezone.utc).isoformat()}).eq("student_id", usuario_id).is_("student_read_at", "null").execute()
    except Exception:
        pass
    return redirect(url_for("notas"))



@app.route("/criar_treino", methods=["GET"])
@login_required
def criar_treino():
    # Tela de escolha: criar manualmente ou com ajuda da IA
    return render_template("criar_treino_choice.html")


@app.route("/criar_treino/manual", methods=["GET", "POST"])
@login_required
def criar_treino_manual():
    if request.method == "POST":
        nome_treino = request.form.get("nome_treino")
        exercicios_ids = request.form.getlist("exercicios")

        if not nome_treino or not exercicios_ids:
            flash("Preencha o nome e selecione pelo menos um exercício.", "danger")
            return redirect(url_for("criar_treino"))

        # 🔢 calcula a próxima ordem
        last = supabase.table("treinos") \
            .select("ordem") \
            .eq("usuario_id", session["usuario_id"]) \
            .order("ordem", desc=True) \
            .limit(1) \
            .execute()

        last_ordem = last.data[0].get("ordem") if last.data else None
        next_ordem = (last_ordem + 1) if isinstance(last_ordem, int) else 1

        # ➕ cria o treino
        treino_resp = supabase.table("treinos").insert({
            "nome": nome_treino,
            "usuario_id": session["usuario_id"],
            "ordem": next_ordem
        }).execute()

        treino = treino_resp.data[0]

        # 🔗 associa exercícios ao treino
        for exercicio_id in exercicios_ids:
            supabase.table("treinos_exercicios").insert({
                "treino_id": treino["id"],
                "exercicio_id": exercicio_id
            }).execute()

        _invalidate_treinos_cache(session.get("usuario_id"))

        flash("Treino criado com sucesso!", "success")
        return redirect(url_for("ver_treinos"))

    # ===== GET =====
    exercicios = _sem_mesclados(supabase.table("exercicios") \
        .select("*") \
        .order("nome") \
        .execute().data)

    return render_template(
        "criar_treino.html",
        itens=agrupar_variacoes(exercicios),   # Supino → Reto, Halter, Inclinado…
        exercicios=exercicios
    )





# =========================
# IA - Exercícios novos (dedupe profissional)
# =========================

def _normalize_exercise_name(nome: str) -> str:
    """Normaliza nome para comparação/anti-duplicação.
    Mantém apenas letras/números, remove acentos e colapsa espaços.
    """
    nome = (nome or "").strip().lower()
    if not nome:
        return ""
    nome2 = unicodedata.normalize("NFKD", nome)
    nome2 = "".join(ch for ch in nome2 if not unicodedata.combining(ch))
    nome2 = re.sub(r"[^a-z0-9]+", " ", nome2)
    nome2 = re.sub(r"\s+", " ", nome2).strip()
    return nome2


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
        supabase.table("exercise_aliases").insert({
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
        session.pop("ia_workouts_preview", None)
        return {"ok": True, "saved": saved_count, "redirect": url_for("ver_treinos")}
    except Exception as e:
        app.logger.exception("Erro ao salvar prévia da IA")
        return {"ok": False, "error": str(e), "saved": 0}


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

        result = ai_generate_workouts(
            pedido=pedido,
            perfil=perfil,
            allowed_exercises=allowed,
            quantidade=qtd,
        )

        session["ia_workouts_preview"] = result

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
    session.pop("ia_workouts_preview", None)
    return render_template("ia_treinos.html", preview=None)


@app.route("/ia_treinos/salvar", methods=["POST"])
@login_required
def ia_treinos_salvar():
    preview = session.get("ia_workouts_preview") or {}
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


@app.route('/criar_treino_grupos', methods=['GET', 'POST'])
@login_required
def criar_treino_grupos():
    if request.method == 'POST':
        nome_treino = request.form.get("nome_treino")
        exercicios_ids = request.form.getlist("exercicios")

        # Criar treino
        novo_treino = supabase.table("treinos").insert({
            "nome": nome_treino,
            "usuario_id": session["usuario_id"]
        }).execute()

        treino_id = novo_treino.data[0]["id"]

        # Inserir exercícios vinculados ao treino
        for ex_id in exercicios_ids:
            # CARGA
            carga_raw = (request.form.get(f"carga_{ex_id}", "") or "").strip()
            carga = None
            if carga_raw != "":
                carga = float(carga_raw.replace(",", "."))

            # REPS
            reps_raw = (request.form.get(f"reps_{ex_id}", "") or "").strip()
            repeticoes = None
            if reps_raw != "":
                repeticoes = int(reps_raw)

            # COMENTÁRIO
            comentario = (request.form.get(f"comentario_{ex_id}", "") or "").strip() or None

            supabase.table("treinos_exercicios").insert({
                "treino_id": treino_id,
                "exercicio_id": ex_id,
                "carga": carga,
                "repeticoes": repeticoes,
                "comentario": comentario
            }).execute()

        return redirect(url_for("ver_treinos"))

    # ===== GET =====
    grupos_param = request.args.get("grupos", "")
    grupos = [g.strip() for g in grupos_param.split(",") if g.strip()]

    usuario_id = session.get("usuario_id")

    # Exercícios: globais + do próprio usuário (se colunas existirem). Fallback para compatibilidade.
    try:
        # supabase-py antigo pode não ter .or_(); fazemos duas consultas e unimos
        exercicios = []
        seen = set()

        # Globais
        r1 = (supabase.table("exercicios")
              .select("*")
              .in_("grupo", grupos)
              .eq("is_global", True)
              .execute())
        for e in (r1.data or []):
            eid = e.get("id")
            if eid is None or eid not in seen:
                exercicios.append(e)
                if eid is not None:
                    seen.add(eid)

        # Do usuário
        if usuario_id:
            r2 = (supabase.table("exercicios")
                  .select("*")
                  .in_("grupo", grupos)
                  .eq("owner_id", usuario_id)
                  .execute())
            for e in (r2.data or []):
                eid = e.get("id")
                if eid is None or eid not in seen:
                    exercicios.append(e)
                    if eid is not None:
                        seen.add(eid)
    except Exception:
        exercicios = (supabase.table("exercicios")
            .select("*")
            .in_("grupo", grupos)
            .execute()
            .data)
    exercicios = sorted(_sem_mesclados(exercicios),
                        key=lambda e: (e.get("grupo") or "", _normalize_exercise_name(e.get("nome") or "")))

    grupos_all = (supabase.table('grupos_musculares').select('nome').order('nome').execute().data) or []
    grupos_all = [g.get('nome') for g in grupos_all if g.get('nome')]

    return render_template(
        "criar_treino_grupos.html",
        itens=agrupar_variacoes(exercicios),   # Supino → Reto, Halter, Inclinado…
        exercicios=exercicios,
        grupos=grupos,
        grupos_all=grupos_all
    )

@app.route("/teste")
@login_required
def teste():
    return "Você está logado!"


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))














# =========================
# Notificações (Sino / Drawer)
# =========================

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
                    {"label": "Retomar", "action": "/treino_sessao/"+str(s.get("id")), "type": "link"},
                    {"label": "Finalizar agora", "action": "/notificacoes/finalizar_sessao", "type": "post", "payload": {"sessao_id": s.get("id")}, "primary": True},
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
                {"label": "Aceitar", "action": "/convite/aceitar", "type": "post", "payload": {"invite_id": c.get("id")}, "primary": True},
                {"label": "Recusar", "action": "/convite/recusar", "type": "post", "payload": {"invite_id": c.get("id")}},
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
                        "body": "Você está há alguns dias sem registrar peso/medidas.",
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
                "body": "Registre seu peso e medidas para acompanhar sua evolução.",
                "actions": [{"label": "Registrar", "action": "/checkins", "type": "link", "primary": True}],
            })

    # B) Progressão travada (mesma carga por 3 sessões) -> +10%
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

        for eid, h in history.items():
            if len(h) < 3:
                continue
            last3=h[:3]
            c0=last3[0]["max_carga"]; c1=last3[1]["max_carga"]; c2=last3[2]["max_carga"]
            if c0>0 and c0==c1==c2:
                # reps não caíram (heurística)
                if last3[0]["avg_reps"] >= last3[1]["avg_reps"] - 0.5:
                    sug=round(c0*1.10, 2)
                    treino_id=last3[0].get("treino_id")
                    nid=f"prog:{eid}:{treino_id}:{c0}"
                    if _is_dismissed(uid, nid):
                        continue
                    notifs.append({
                        "id": nid,
                        "created_at": now.isoformat(),
                        "title": "Hora de aumentar a carga",
                        "body": f"Você repetiu {c0:g}kg por 3 sessões. Sugestão: {sug:g}kg (+10%).",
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


@app.context_processor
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


@app.get("/notificacoes/painel")
@login_required
def notificacoes_painel():
    uid = session.get("usuario_id")
    # ao abrir, marca como visto
    _set_last_seen(uid)
    notifs = _build_notifications(uid)
    return render_template("_notificacoes_panel.html", notifs=notifs)


@app.post("/notificacoes/dismiss")
@login_required
def notificacoes_dismiss():
    uid = session.get("usuario_id")
    data = request.get_json(silent=True) or {}
    nid = (data.get("id") or "").strip()
    if nid:
        _dismiss(uid, nid)
    return jsonify({"ok": True})


@app.post("/notificacoes/clear_all")
@login_required
def notificacoes_clear_all():
    uid = session.get("usuario_id")
    _set_last_seen(uid)
    # Não precisamos gravar todos como "dismiss" — last_seen resolve a bolinha.
    return jsonify({"ok": True})


@app.post("/notificacoes/finalizar_sessao")
@login_required
def notificacoes_finalizar_sessao():
    uid = session.get("usuario_id")
    data = request.get_json(silent=True) or {}
    sid = data.get("sessao_id")
    if sid:
        try:
            supabase.table("treino_sessoes").update(
                {"finalizado_em": datetime.utcnow().isoformat()}
            ).eq("id", sid).eq("usuario_id", uid).execute()
        except Exception:
            pass
    return jsonify({"ok": True})


@app.post("/notificacoes/descartar_sessao")
@login_required
def notificacoes_descartar_sessao():
    uid = session.get("usuario_id")
    data = request.get_json(silent=True) or {}
    sid = data.get("sessao_id")
    if sid:
        try:
            # apaga séries + exercícios + sessão (best effort)
            exs = supabase.table("treino_sessao_exercicios").select("id").eq("sessao_id", sid).execute().data or []
            ex_ids = [x.get("id") for x in exs if x.get("id")]
            if ex_ids:
                supabase.table("treino_sessao_series").delete().in_("treino_sessao_exercicio_id", ex_ids).execute()
                supabase.table("treino_sessao_exercicios").delete().in_("id", ex_ids).execute()
            supabase.table("treino_sessoes").delete().eq("id", sid).eq("usuario_id", uid).execute()
        except Exception:
            pass
    return jsonify({"ok": True})


@app.post("/notificacoes/aplicar_progressao")
@login_required
def notificacoes_aplicar_progressao():
    uid = session.get("usuario_id")
    data = request.get_json(silent=True) or {}
    treino_id = data.get("treino_id")
    exercicio_id = data.get("exercicio_id")
    nova_carga = data.get("nova_carga")

    if treino_id and exercicio_id and nova_carga is not None:
        try:
            # aplica no treino-modelo do usuário
            supabase.table("treinos_exercicios").update(
                {"carga": nova_carga}
            ).eq("treino_id", treino_id).eq("exercicio_id", exercicio_id).execute()
        except Exception:
            pass

    return jsonify({"ok": True})


# =========================
# Admin: revisar GIFs de exercícios criados por usuários
# =========================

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

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 10000))
    app.run(host='0.0.0.0', port=port)
