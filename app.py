from flask import Flask, render_template, request, redirect, session, url_for, abort, flash, jsonify, send_file, g
from datetime import datetime, timezone, date, timedelta
from zoneinfo import ZoneInfo

# Desenvolvimento local: carrega as variáveis do arquivo .env (se existir).
# Precisa vir ANTES de importar supabase_client, que lê as chaves na importação.
# No Render o .env não existe e as variáveis vêm do painel — nada muda lá.
# Banco de TESTE: rode com a variável TT_ENV_FILE=.env.teste para usar outro arquivo de chaves
# (outro projeto Supabase). Ver tools/BANCO_DE_TESTE.md.
try:
    from dotenv import load_dotenv
    import os as _os_env
    _env_alt = (_os_env.environ.get("TT_ENV_FILE") or "").strip()
    if _env_alt:
        load_dotenv(_env_alt, override=True)
    load_dotenv()
except ImportError:
    pass

from supabase_client import get_supabase_client
from variacoes import agrupar as agrupar_variacoes, familia_de as familia_variacao
import sys
import estatisticas
import lotes
import conteudo_treino
import os
import math
import secrets
import threading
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
        return xff.split(',')[0].strip()[:64]
    return request.remote_addr or 'unknown'


def _rate_limit(bucket: str, limit: int, window_seconds: int):
    """Retorna (allowed: bool, retry_after: int)."""
    now = datetime.now(timezone.utc).timestamp()
    if len(_RATE_BUCKETS) > 2000:  # não deixa a memória crescer para sempre
        for k in [k for k, v in list(_RATE_BUCKETS.items()) if not v or v[-1] < now - 3600]:
            _RATE_BUCKETS.pop(k, None)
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
from reportlab.lib.utils import simpleSplit
from io import BytesIO
from PIL import Image
import httpx
import requests
from postgrest.exceptions import APIError
from werkzeug.exceptions import HTTPException
import bcrypt
import hashlib
import base64
import json as _json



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


# Várias telas renovando o login no mesmo instante usam a mesma resposta
# (o código de renovação só vale uma vez: a segunda tentativa podia derrubar o login).
_REFRESH_LOCK = threading.Lock()
_REFRESH_FEITO: dict = {}   # refresh antigo -> (quando, tokens novos)


def _ensure_fresh_session_tokens():
    """Renova tokens se estiverem perto de expirar (faltando 2 minutos ou menos).

    Só encerra a sessão se o Supabase recusar a renovação. Se ele estiver fora do ar,
    mantém o login e tenta de novo na próxima tela.
    """
    access_token = session.get('access_token')
    refresh_token = session.get('refresh_token')
    if not access_token or not refresh_token:
        return

    exp = _jwt_get_exp(access_token)
    if not exp:
        return

    now = datetime.now(timezone.utc).timestamp()
    if exp - now > 120:
        return

    with _REFRESH_LOCK:
        for k in [k for k, v in _REFRESH_FEITO.items() if v[0] < now - 120]:
            _REFRESH_FEITO.pop(k, None)
        feito = _REFRESH_FEITO.get(refresh_token)
        if feito:
            payload = feito[1]
        else:
            try:
                r = _auth_refresh(refresh_token)
            except requests.RequestException:
                return
            if r.status_code == 429 or r.status_code >= 500:
                return
            if r.status_code >= 400:
                # sessão inválida/expirada -> força login
                session.clear()
                return
            payload = r.json() or {}
            if payload.get('access_token'):
                _REFRESH_FEITO[refresh_token] = (now, payload)

    if payload.get('access_token'):
        session['access_token'] = payload['access_token']
        session['refresh_token'] = payload.get('refresh_token') or refresh_token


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

    row = supabase.table("treinos").select("id,usuario_id").eq("id", treino_id).limit(1).execute().data
    if not row:
        abort(404)

    owner_id = row[0].get("usuario_id")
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

    te = supabase.table("treinos_exercicios").select("treino_id").eq("id", te_id).limit(1).execute().data
    if not te:
        abort(404)

    treino_id = te[0].get("treino_id")
    if not treino_id:
        abort(404)

    # Reaproveita a regra de acesso do treino
    assert_treino_owner(treino_id)


def assert_sessao_owner(sessao_id: str):
    """Garante que a sessão pertence ao usuário logado (404 se não existe ou é de outra pessoa)."""
    s = (supabase.table("treino_sessoes").select("id").eq("id", sessao_id)
         .eq("usuario_id", session.get("usuario_id")).limit(1).execute().data)
    if not s:
        abort(404)


# Cada série marcada no treino confere o dono do exercício. O dono nunca muda,
# então a resposta fica guardada por alguns minutos (menos espera a cada toque).
_DONO_SXE: dict = {}   # (usuario, exercício da sessão) -> quando conferiu


def assert_sessao_exercicio_owner(sxe_id: str):
    """Garante que um item de treino_sessao_exercicios pertence a uma sessão do usuário."""
    chave = (session.get("usuario_id"), str(sxe_id))
    if _time.time() - _DONO_SXE.get(chave, 0) < 600:
        return
    sxe = supabase.table("treino_sessao_exercicios").select("sessao_id").eq("id", sxe_id).limit(1).execute().data
    if not sxe:
        abort(404)
    assert_sessao_owner(sxe[0]["sessao_id"])
    if len(_DONO_SXE) > 5000:
        _DONO_SXE.clear()
    _DONO_SXE[chave] = _time.time()


# Alerta de erros (Sentry): só liga se SENTRY_DSN estiver configurada (painel do Render).
# Não envia dados pessoais: nada de nome, e-mail, cookies ou corpo dos formulários.
if os.getenv("SENTRY_DSN"):
    try:
        import sentry_sdk
        from sentry_sdk.integrations.flask import FlaskIntegration

        def _sentry_limpa(event, hint):
            req = event.get("request") or {}
            for k in ("cookies", "data", "env"):
                req.pop(k, None)
            hdr = req.get("headers") or {}
            for k in list(hdr):
                if k.lower() in ("cookie", "authorization", "x-csrf-token"):
                    hdr.pop(k, None)
            return event

        sentry_sdk.init(
            dsn=os.getenv("SENTRY_DSN"),
            integrations=[FlaskIntegration()],
            send_default_pii=False,
            traces_sample_rate=0.0,
            environment=os.getenv("SENTRY_ENV", "producao"),
            before_send=_sentry_limpa,
        )
    except Exception as _e:  # sem o pacote ou DSN inválida: o app segue normal
        print("Sentry não iniciou:", _e)

# Rodando com "python app.py" o módulo se chama __main__; assim coach.py, ia.py e admin.py
# encontram ESTE app em "from app import ..." em vez de carregar uma segunda cópia.
sys.modules.setdefault("app", sys.modules[__name__])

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
def _inject_ambiente():
    # faixa "BANCO DE TESTE" quando o app roda com outro arquivo de chaves (TT_ENV_FILE)
    return {"tt_banco_teste": bool((os.getenv("TT_ENV_FILE") or "").strip())}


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
    if len(request.path) > 500:  # nenhum endereço do app chega perto disso
        abort(404)
    # Protege qualquer request que muda estado
    if request.method in ('POST', 'PUT', 'PATCH', 'DELETE'):
        _csrf_validate_or_400()
        # toda rota que recebe JSON espera um objeto {...}; lista ou texto solto é pedido inválido
        if request.is_json and not isinstance(request.get_json(silent=True) or {}, dict):
            abort(400)


# =========================
# Telas de erro: em português e com saída, no lugar da página branca em inglês
# =========================
_ERROS = {
    400: ("Não deu para concluir", "Abra a tela de novo e repita a ação."),
    403: ("Sem acesso", "Esta parte não está disponível para a sua conta."),
    404: ("Não encontrado", "Isto não existe mais ou não é da sua conta."),
    405: ("Não encontrado", "Esta tela não existe."),
    413: ("Arquivo muito grande", "Envie um arquivo menor."),
    500: ("Algo deu errado", "O erro foi registrado. Tente de novo em instantes."),
    503: ("Sem resposta agora", "Seus dados estão guardados. Espere alguns segundos e tente de novo."),
}


def _resposta_erro(codigo):
    titulo, texto = _ERROS.get(codigo, _ERROS[500])
    g.tela_de_erro = True  # a tela de erro não busca perfil nem sininho (o banco pode estar fora)
    aceita = request.accept_mimetypes
    if (request.is_json or request.headers.get("X-Requested-With") or request.path.startswith("/api/")
            or aceita["application/json"] > aceita["text/html"]):
        return jsonify({"ok": False, "error": texto}), codigo
    tentar = request.full_path.rstrip("?") if request.method == "GET" and codigo in (500, 503) else ""
    if tentar.startswith("//"):  # endereço que sairia do app
        tentar = ""
    return render_template("erro.html", titulo=titulo, texto=texto, tentar=tentar), codigo


@app.errorhandler(HTTPException)
def _erro_http(e):
    return _resposta_erro(e.code) if e.code in _ERROS else e


@app.errorhandler(APIError)
def _erro_do_banco(e):
    cod = str(getattr(e, "code", "") or "")
    if cod in ("PGRST116", "22P02"):           # nada encontrado / endereço com id inválido
        return _resposta_erro(404)
    if cod == "PGRST301" or "JWT expired" in str(e):   # login vencido
        session.clear()
        return redirect(url_for("login")) if request.method == "GET" else _resposta_erro(400)
    if cod == "42501":
        return _resposta_erro(403)
    if cod[:2] in ("22", "23"):                # valor que o banco não aceita
        app.logger.warning("banco recusou um valor em %s %s: %s", request.method, request.path, cod)
        return _resposta_erro(400)
    app.logger.error("erro do banco em %s %s", request.method, request.path, exc_info=e)
    return _resposta_erro(503)


@app.errorhandler(httpx.HTTPError)
@app.errorhandler(requests.RequestException)
def _erro_de_rede(e):
    app.logger.error("sem resposta do banco em %s %s", request.method, request.path, exc_info=e)
    return _resposta_erro(503)


@app.errorhandler(Exception)
def _erro_inesperado(e):
    app.logger.error("erro em %s %s", request.method, request.path, exc_info=e)
    return _resposta_erro(500)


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
    # marcar série não muda perfil nem sininho: não precisa refazer essas buscas a cada toque
    if request.method in ("POST", "PUT", "PATCH", "DELETE") and not request.path.startswith("/sessao_exercicio/"):
        _invalidate_user_cache(session.get("usuario_id"))
    return resp


def _skip_user_context() -> bool:
    """Requests que não renderizam páginas não precisam de perfil/notificações."""
    p = request.path or ""
    return bool(g.get("tela_de_erro")) or p.startswith("/static/") or p in ("/sw.js", "/favicon.ico", "/manifest.webmanifest")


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


def _hoje() -> date:
    """Hoje no Brasil (o servidor usa o horário de Londres: depois das 21h ele já está em amanhã)."""
    return datetime.now(_SP_TZ).date()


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

# Lembrete de treino e resumo da semana (liga o envio só no site publicado)
import avisos
avisos.init(app, lambda: get_supabase_client(use_service_role=True), push_descanso.enviar,
            lambda g, nome: ex_media(g, nome))
import relatorios  # corpo (mapa muscular) e relatório do mês
relatorios.init(app)
import corpo_vivo  # desenho do corpo que muda a cada check-in
corpo_vivo.init(app, lambda: get_supabase_client(use_service_role=True))
if os.getenv("RENDER") == "true":
    avisos.iniciar()

# Fotos de progresso (privadas, no Supabase Storage)
import fotos_progresso
fotos_progresso.init(app, lambda: get_supabase_client(use_service_role=True))

# Privacidade, apagar conta e verificação do app da Play Store
import conta
conta.init(app, get_service_client=lambda: get_supabase_client(use_service_role=True), login=_auth_signin,
           admin_headers=_auth_admin_headers, supabase_url=_SUPABASE_URL, is_admin=_is_admin,
           rate_limit=_rate_limit, ao_apagar=lambda uid: (_invalidate_user_cache(uid), push_descanso._cancelar(uid)))

# Desafio entre amigos
import desafios
desafios.init(app, lambda: get_supabase_client(use_service_role=True), _rate_limit)


_GIF_THUMBS_DIR = os.path.join(app.static_folder or "static", "gifs", "thumbs")
_GIF_LEVE_DIR = os.path.join(app.static_folder or "static", "gifs", "leve")
_GIF_GRANDE_DIR = os.path.join(app.static_folder or "static", "gifs", "grande")
_GIF_THUMB_EXISTS: dict = {}
# Muda quando as animações são refeitas (tools/animacoes3d): faz o celular baixar as novas.
_GIF_VERSAO = "3d1"

# Animação de exercícios que não têm GIF no banco (nome sem acento → arquivo).
# Nomes iguais ao do arquivo ("Cadeira Flexora" → cadeira_flexora) são achados sozinhos.
_GIF_POR_NOME = {
    "agachamento_sumo": "sumo",
    "cadeira_na_parede": "cadeira_parede",
    "coice_de_gluteo": "coice_gluteo",
    "elevacao_de_joelhos_na_barra": "elevacao_joelhos_barra",
    "flexao_de_braco": "flexao",
    "flexao_de_joelhos": "flexao_joelhos",
    "panturrilha_sem_peso": "panturrilha_livre",
    "ponte_de_gluteo": "ponte_gluteo",
    "subida_no_banco": "subida_banco",
    "bicpes_no_banco_45": "rosca_inclinada",
    "crunch": "abdominal_supra",
    "encolhimento_ombro": "encolhimento",
    "gluteo_no_cross_over": "gluteo_cross",
    "puxada_baixa_barra": "remada_baixa_barra",
    "rosca_no_banco_inclinada": "rosca_inclinada",
    "triceps_corda_na_polia_de_costa": "triceps_corda_costas",
    "triceps_corda_na_polia_de_costas": "triceps_corda_costas",
    "tripecs_unilateral_na_polia": "triceps_unilateral",
    "triceps_unilateral_na_polia": "triceps_unilateral",
}


# exercícios que a IA costuma criar e já têm animação pronta: o nome INTEIRO precisa bater
_GIF_DA_IA = [(re.compile(rf"(?:{r})"), stem) for r, stem in (
    (r"(abdominal )?(canivete|em v)( completo)?|abdominal canivete( completo)?", "abdominal_canivete"),
    (r"prancha( alta)? com toques? (no|nos|de) ombros?( alternados?)?", "prancha_toque_ombro"),
    (r"agachamento (com salto|saltado)|salto (agachado|com agachamento)|pulo agachado", "agachamento_salto"),
    (r"flexao( de bracos?)? (com (os )?pes elevados|declinada)", "flexao_pes_elevados"),
    (r"corrida (parada|estacionaria|no lugar)|(corrida|pular) com joelhos altos|joelhos altos", "corrida_parada"),
    (r"(elevacao|ponte)( de| pelvica| do)?( quadril| gluteos?)? (unilateral|com uma perna( so)?|com um pe)",
     "elevacao_pelvica_unilateral"),
)]


def gif_pelo_nome(nome) -> str:
    """Nome do arquivo de animação para um exercício sem GIF, ou ''."""
    t = unicodedata.normalize("NFKD", str(nome or "")).encode("ascii", "ignore").decode().lower()
    stem = re.sub(r"[^a-z0-9]+", "_", t).strip("_")
    stem = _GIF_POR_NOME.get(stem, stem)
    stem = next((s for r, s in _GIF_DA_IA if r.fullmatch(stem.replace("_", " "))), stem)
    if stem and os.path.isfile(os.path.join(_GIF_LEVE_DIR, stem + ".webp")):
        return stem + ".gif"
    return ""


def _completar_gif(row):
    if row and not (row.get("gif") or "").strip():
        row["gif"] = gif_pelo_nome(row.get("nome")) or row.get("gif")
    return row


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
def ex_media(g, nome=None):
    """{'anim': url do GIF animado, 'poster': url do JPG estático ou ''}."""
    g = (g or "").strip() or gif_pelo_nome(nome)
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
            if "gifs/leve/" in leve["anim"]:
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
                os.path.isfile(os.path.join(_GIF_GRANDE_DIR, stem + ".webp")),
            )
        tem_poster, tem_leve, tem_grande = _GIF_THUMB_EXISTS[stem]
        if tem_poster:
            poster = url_for("static", filename=f"gifs/thumbs/{stem}.jpg", m=_GIF_VERSAO)
        if tem_leve:
            # 320 px em WebP: leve e com pouca RAM; a "grande" só abre na tela cheia
            anim = url_for("static", filename=f"gifs/leve/{stem}.webp", m=_GIF_VERSAO)
            full = anim
        if tem_grande:
            full = url_for("static", filename=f"gifs/grande/{stem}.webp", m=_GIF_VERSAO)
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

    rows = lotes.todas(lambda: supabase.table("exercicios").select("id,grupo").order("id"))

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

def _get_exercicios_by_ids_cached(ids: list[str]):
    """Busca exercícios por IDs com cache em memória (TTL). Sempre as mesmas colunas: o cache é um só."""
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
        sb = g.sb
        rows = lotes.por_lotes(lambda p: sb.table("exercicios").select("id, nome, gif, grupo, instrucoes").in_("id", p).order("id"), missing)
        for r in rows:
            _EX_CACHE["by_id"][r["id"]] = _completar_gif(r)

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
    return _num(v)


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
    n = _num(v)
    return int(n) if n is not None else None


def _validate_exec_fields(carga_raw: str | None, series_raw: str | None, repeticoes_raw: str | None):
    """Retorna (ok, carga, series, repeticoes, mensagem)."""
    carga = _parse_float_or_none(carga_raw)
    series = _parse_int_or_none(series_raw)
    reps = _parse_int_or_none(repeticoes_raw)

    if carga is not None and not 0 <= carga <= CARGA_MAX:
        return False, None, None, None, f"A carga precisa ficar entre 0 e {CARGA_MAX} kg."
    if series is not None and not 1 <= series <= SERIES_MAX:
        return False, None, None, None, f"Séries precisa ficar entre 1 e {SERIES_MAX}."
    if reps is not None and not 1 <= reps <= REPS_MAX:
        return False, None, None, None, f"Repetições precisa ficar entre 1 e {REPS_MAX}."

    return True, carga, series, reps, ""


def _get_exercise_history_rows(usuario_id: str, exercicio_ids, *, before_iso: str | None = None):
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
        sb = g.sb

        def q_s():
            q = (sb.table('treino_sessoes').select('id,iniciado_em,finalizado_em')
                 .eq('usuario_id', usuario_id).not_.is_('finalizado_em', 'null'))
            if before_iso:
                q = q.lt('iniciado_em', before_iso)
            return q.order('iniciado_em', desc=True).order('id')

        sessoes = lotes.todas(q_s)
        sessao_map = {s['id']: s for s in sessoes if s.get('id')}
        sessao_ids = list(sessao_map.keys())
        if not sessao_ids:
            return []

        # 2) exercicios executados nessas sessoes
        rows = lotes.por_lotes(
            lambda p: (sb.table('treino_sessao_exercicios').select('id,sessao_id,exercicio_id,carga,series,repeticoes')
                       .in_('sessao_id', p).in_('exercicio_id', exercicio_ids).order('id')), sessao_ids)
        ordem = {sid: i for i, sid in enumerate(sessao_ids)}
        rows.sort(key=lambda r: ordem.get(r.get('sessao_id'), 0))  # da mais nova para a mais antiga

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


CARGA_MAX, SERIES_MAX, REPS_MAX = 2000, 30, 1000
_UUID = re.compile(r"[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}")


def _num(v):
    """Número digitado ("37,5") ou None. Recusa "nan", "inf" e texto."""
    try:
        if v is None or v == "" or isinstance(v, bool):
            return None
        n = float(str(v).strip().replace(",", "."))
        return n if math.isfinite(n) else None
    except (TypeError, ValueError):
        return None


def _texto(v, maximo):
    """Texto digitado, sem espaços sobrando e com tamanho limitado ("" se vier outra coisa)."""
    return " ".join(v.replace("\x00", "").split())[:maximo] if isinstance(v, str) else ""


def _ids_validos(ids):
    """Ids de exercícios marcados numa tela: sem repetidos, e só os globais ou da própria pessoa."""
    ids = [str(i) for i in dict.fromkeys(ids or []) if _UUID.fullmatch(str(i))]
    sb, uid = g.sb, session.get("usuario_id")
    ok = {r["id"] for r in lotes.por_lotes(
        lambda p: sb.table("exercicios").select("id,is_global,owner_id").in_("id", p).order("id"), ids)
        if r.get("is_global") or r.get("owner_id") == uid}
    return [i for i in ids if i in ok]


def _exercicios_para_escolher():
    """Lista de escolha, em ordem alfabética: os globais e os que a própria pessoa criou."""
    uid = session.get("usuario_id")
    rows = lotes.todas(lambda: supabase.table("exercicios").select("*").order("nome").order("id"))
    return [r for r in _sem_mesclados(rows) if r.get("is_global") or r.get("owner_id") == uid]


def _criar_treino_com(nome, linhas):
    """Cria o treino no fim da lista, já com os exercícios (na ordem em que vieram)."""
    uid = session["usuario_id"]
    ult = (supabase.table("treinos").select("ordem").eq("usuario_id", uid).not_.is_("ordem", "null")
           .order("ordem", desc=True).limit(1).execute().data) or []
    novo = supabase.table("treinos").insert(
        {"nome": nome, "usuario_id": uid, "ordem": int(ult[0]["ordem"]) + 1 if ult else 1}).execute().data[0]
    try:
        supabase.table("treinos_exercicios").insert(
            [{"treino_id": novo["id"], "ordem": i, **x} for i, x in enumerate(linhas, start=1)]).execute()
    except Exception:
        supabase.table("treinos").delete().eq("id", novo["id"]).execute()  # não deixa treino vazio para trás
        raise
    finally:
        _invalidate_treinos_cache(uid)
    return novo["id"]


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
            .limit(1)
            .execute()
        ).data
        row = row[0] if row else None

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
    except Exception:
        app.logger.exception("salvar exercicio")
        return jsonify({"ok": False, "error": "Não consegui salvar agora. Tente de novo."}), 400

    if hasattr(resp, "error") and resp.error:
        return jsonify({"ok": False, "error": str(resp.error)}), 400

    return jsonify({"ok": True})

@app.post("/sessao_serie/<uuid:serie_id>/concluir")
@login_required
def concluir_sessao_serie(serie_id):
    """Marca/desmarca uma série. JSON: {"concluida": true/false} (se não vier, alterna)."""
    serie_id = str(serie_id)
    r = (supabase.table("treino_sessao_series").select("treino_sessao_exercicio_id,concluida")
         .eq("id", serie_id).limit(1).execute().data)
    if not r:
        return jsonify({"ok": False, "error": "Série não encontrada."}), 404
    assert_sessao_exercicio_owner(r[0]["treino_sessao_exercicio_id"])
    desejado = (request.get_json(silent=True) or {}).get("concluida")
    novo = (not r[0].get("concluida")) if desejado is None else bool(desejado)
    supabase.table("treino_sessao_series").update({"concluida": novo}).eq("id", serie_id).execute()
    return jsonify({"ok": True, "concluida": novo})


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
        .select("carga,series,repeticoes,comentario,ordem, exercicios!fk_exercicio(nome,grupo,gif)")
        .eq("treino_id", treino_id)
        .order("ordem")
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
    y = height - 50

    def escrever(texto, x, fonte="Helvetica", tamanho=11, depois=15):
        """Escreve quebrando a linha na margem e passando para a próxima página quando precisa."""
        nonlocal y
        for linha in simpleSplit(str(texto), fonte, tamanho, width - x - 40) or [""]:
            if y < 50:
                pdf.showPage()
                y = height - 50
            pdf.setFont(fonte, tamanho)
            pdf.drawString(x, y, linha)
            y -= depois

    escrever(treino["nome"], 40, "Helvetica-Bold", 16, 20)
    y -= 10
    for n, item in enumerate(itens, start=1):
        ex = item["exercicios"]
        if y < 80:
            pdf.showPage()
            y = height - 50
        grupo = f" ({ex['grupo']})" if ex.get("grupo") else ""
        escrever(f"{n}. {ex.get('nome') or 'Exercício'}{grupo}", 40, "Helvetica-Bold", 11, 14)
        carga = _num(item.get("carga"))
        escrever(f"{item.get('series') or '-'} séries x {item.get('repeticoes') or '-'} reps  |  "
                 + (f"{_fmt_kg(carga)} kg" if carga is not None else "carga livre"), 56, depois=14)
        if item.get("comentario"):
            escrever(item["comentario"], 56, "Helvetica-Oblique", 10, 13)
        y -= 8

    pdf.save()
    buffer.seek(0)

    return send_file(
        buffer,
        as_attachment=True,
        download_name=(re.sub(r'[\\/:*?"<>|\x00-\x1f]+', " ", treino["nome"]).strip()[:80] or "treino") + ".pdf",
        mimetype="application/pdf"
    )

@app.route("/treino/<treino_id>/reordenar_exercicios", methods=["POST"])
@login_required
def reordenar_exercicios_treino(treino_id):
    assert_treino_owner(treino_id)

    data = request.get_json(silent=True) or {}
    ids = data.get("ids", [])

    if not isinstance(ids, list) or not 0 < len(ids) <= 200 or not all(_UUID.fullmatch(str(i)) for i in ids):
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

def _ensure_sessao_series(sessao_id: str, itens=None):
    """Garante que existam linhas em treino_sessao_series para cada exercício da sessão.
    Só cria para exercício que ainda não tem nenhuma: quem toca em "Iniciar" de novo no meio do
    treino não pode perder as séries já marcadas.
    """
    novos = itens is not None   # acabou de criar: nenhum exercício tem série ainda
    if not novos:
        itens = (supabase.table("treino_sessao_exercicios").select("id, series, carga, repeticoes")
                 .eq("sessao_id", sessao_id).execute().data) or []

    ids = [it["id"] for it in itens if it.get("id")]
    if not ids:
        return
    ja_tem = set() if novos else {
        s["treino_sessao_exercicio_id"] for s in
              (supabase.table("treino_sessao_series").select("treino_sessao_exercicio_id")
               .in_("treino_sessao_exercicio_id", ids).execute().data or [])}

    inserts = []
    for it in itens:
        sxe_id = it.get("id")
        if not sxe_id or sxe_id in ja_tem:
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


# Dois toques em "Iniciar" ao mesmo tempo criavam dois treinos abertos: um pedido por pessoa de cada vez.
_TRAVAS_INICIAR = [threading.Lock() for _ in range(64)]


@app.route("/treino/<treino_id>/iniciar", methods=["POST"])
@login_required
def iniciar_treino(treino_id):
    with _TRAVAS_INICIAR[hash(session["usuario_id"]) % len(_TRAVAS_INICIAR)]:
        return _iniciar_treino(treino_id)


def _iniciar_treino(treino_id):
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
        .select("id, exercicio_id, carga, series, repeticoes, comentario, ordem")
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

        # carga: a da última vez ou a que está escrita no treino, a maior das duas
        # (1º treino usa a do treino; "Aplicar sugestão" e aumentos feitos em Editar também valem)
        cargas = [c for c in (_num((ultimo or {}).get("carga")), _num(a.get("carga"))) if c is not None]
        ultima_carga = max(cargas) if cargas else None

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
        itens = supabase.table("treino_sessao_exercicios").upsert(
            inserts,
            on_conflict="sessao_id,exercicio_id",
        ).execute().data or None
        # Gera as séries de cada exercício
        _ensure_sessao_series(sessao_id, itens)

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
        r = not sessao.get("treino_id") and [] or (supabase.table("treinos").select("nome").eq("id", sessao["treino_id"]).limit(1).execute().data) or []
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
        .eq("usuario_id", usuario_id)
        .single()
        .execute()
        .data
    )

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
    itens_treino = [] if not treino_id else (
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
    nomes_por_id, gifs_por_nome = {}, {}
    if exercicio_ids:
        exs = (
            supabase
            .table("exercicios")
            .select("id, nome, gif")
            .in_("id", exercicio_ids)
            .execute()
            .data or []
        )
        nomes_por_id = {e["id"]: e.get("nome") for e in exs}
        gifs_por_nome = {e.get("nome"): e.get("gif") for e in exs}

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
    # figura da imagem para postar: o exercício do recorde ou o primeiro com animação
    candidatos = [r["nome"] for r in resumo["recordes"]] + resumo["exercicios"]
    resumo["figura"] = next((f for f in (ex_media(gifs_por_nome.get(n), n).get("full") for n in candidatos) if f), "")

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
        .eq("usuario_id", usuario_id)
        .single()
        .execute()
        .data
    )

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
        # campo que ficou vazio no treino de hoje não apaga o que já estava no treino
        novos = {k: item[k] for k in ("carga", "series", "repeticoes") if item.get(k) is not None}
        if not novos or not treino_id:
            continue
        supabase.table("treinos_exercicios").update(novos).eq("treino_id", treino_id).eq("exercicio_id", item["exercicio_id"]).execute()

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
        return redirect(url_for("perfil")) if _is_admin() else redirect(url_for("boas_vindas"))

    return render_template("cadastro.html")




@app.get("/exportar/historico.csv")
@login_required
def exportar_historico_csv():
    """Baixa todo o histórico de treinos finalizados em CSV (abre no Excel / Google Planilhas)."""
    import csv
    from io import StringIO
    uid = session["usuario_id"]
    tz_br = ZoneInfo("America/Sao_Paulo")
    sb = g.sb
    sessoes = lotes.todas(lambda: sb.table("treino_sessoes").select("*").eq("usuario_id", uid)
                          .not_.is_("finalizado_em", "null").order("iniciado_em").order("id"))
    _nomear_treinos(sessoes)
    execs = lotes.por_lotes(
        lambda p: (sb.table("treino_sessao_exercicios")
                   .select("id,sessao_id,exercicio_id,carga,series,repeticoes,comentario,ordem")
                   .in_("sessao_id", p).order("id")), [s["id"] for s in sessoes])
    series = _series_da_sessao([e["id"] for e in execs]) if execs else {}
    ex_map = _get_exercicios_by_ids_cached(list({e["exercicio_id"] for e in execs if e.get("exercicio_id")})) if execs else {}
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

    def celula(v):
        """Texto que começa com = + - @ viraria fórmula no Excel: a aspa simples evita."""
        v = str(v or "")
        return "'" + v if v[:1] in ("=", "+", "-", "@", "\t", "\r") else v

    buf = StringIO()
    w = csv.writer(buf, delimiter=";")   # ";" = Excel em português abre certinho
    w.writerow(["Data", "Hora", "Duração (min)", "Treino", "Exercício", "Grupo", "Série", "Tipo",
                "Carga (kg)", "Repetições", "Feita", "Comentário", "Observação do treino"])
    tipos = {"N": "Normal", "A": "Aquecimento", "D": "Drop-set"}
    for s in sessoes:
        ini, fim = br(s.get("iniciado_em")), br(s.get("finalizado_em"))
        dur = int((fim - ini).total_seconds() // 60) if ini and fim else ""
        base = [ini.strftime("%d/%m/%Y") if ini else "", ini.strftime("%H:%M") if ini else "", dur,
                celula(s.get("treino_nome"))]
        for e in sorted(por_sessao.get(s["id"], []), key=lambda x: x.get("ordem") or 0):
            ex = ex_map.get(e.get("exercicio_id")) or {}
            meio = [celula(ex.get("nome")), celula(ex.get("grupo"))]
            lst = series.get(e["id"]) or []
            if lst:
                for k in lst:
                    w.writerow(base + meio + [k.get("numero_serie"), tipos.get(k.get("tipo") or "N", ""),
                                              num_br(k.get("carga")), k.get("repeticoes") or "",
                                              "sim" if k.get("concluida") else "não",
                                              celula(e.get("comentario")), celula(s.get("observacao"))])
            else:
                w.writerow(base + meio + [f"{e.get('series') or ''} séries", "Normal", num_br(e.get("carga")),
                                          e.get("repeticoes") or "", "", celula(e.get("comentario")), celula(s.get("observacao"))])
    nome = f"treino-tracker-historico-{_hoje().isoformat()}.csv"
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
    # Compara nomes normalizados (sem acento/maiúscula/pontuação) e ignora cópias antigas
    # já unificadas: "Ombro maquina" e "Ombro máquina" acham o mesmo exercício.
    from variacoes import normalizar as _norm
    try:
        sb_s = get_supabase_client(use_service_role=True)
        rows = lotes.todas(lambda: sb_s.table("exercicios").select("id,nome,status")
                           .eq("is_global", True).order("id"))
    except Exception:
        app.logger.exception("programa: exercicios")
        rows = []
    if not rows:  # sem a lista, o programa seria criado vazio
        flash("Não consegui montar o programa agora. Tente de novo em instantes.", "warning")
        return redirect(url_for("programas"))
    por_norm = {}
    for r in rows:
        if (r.get("status") or "") == "merged":
            continue
        por_norm.setdefault(_norm(r.get("nome")), r["id"])
    por_nome = {e[0]: por_norm.get(_norm(e[0])) for t_ in prog["treinos"] for e in t_["exercicios"]}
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


_OBJETIVOS = {
    "massa": "Ganhar massa muscular",
    "emagrecer": "Emagrecer e definir",
    "forca": "Ficar mais forte",
    "saude": "Saúde e disposição",
}
_NIVEIS = {"iniciante": "Iniciante", "intermediario": "Intermediário", "avancado": "Avançado"}


def _programa_recomendado(nivel: str, dias: int) -> str:
    """Escolhe um dos programas prontos (conteudo_treino.PROGRAMAS) pelas respostas."""
    if nivel == "iniciante" or dias <= 2:
        return "iniciante-full-body"
    if dias == 4:
        return "superior-inferior-4x"
    return "abc-push-pull-legs"  # 3, 5 ou 6 dias (ABC 1x ou 2x na semana)


@app.route("/boas-vindas", methods=["GET", "POST"])
@login_required
def boas_vindas():
    """Primeiro uso: 3 perguntas rápidas e a sugestão de um programa pronto."""
    if request.method == "POST":
        objetivo = request.form.get("objetivo") if request.form.get("objetivo") in _OBJETIVOS else "massa"
        nivel = request.form.get("nivel") if request.form.get("nivel") in _NIVEIS else "iniciante"
        try:
            dias = min(6, max(2, int(request.form.get("dias") or 3)))
        except ValueError:
            dias = 3
        session["meta_semanal"] = dias
        try:  # guarda a meta (se a coluna já existir no banco)
            get_supabase_client(use_service_role=True).table("perfis").update(
                {"meta_semanal": dias}).eq("id", session["usuario_id"]).execute()
        except Exception:
            pass
        session["onboarding"] = {"objetivo": objetivo, "nivel": nivel, "dias": dias}
        return redirect(url_for("boas_vindas", passo="sugestao"))

    resp = session.get("onboarding")
    if request.args.get("passo") == "sugestao" and resp:
        prog = conteudo_treino.programa(_programa_recomendado(resp["nivel"], resp["dias"]))
        return render_template("boas_vindas.html", sugestao=prog, resp=resp,
                               objetivo_txt=_OBJETIVOS.get(resp["objetivo"], ""),
                               nivel_txt=_NIVEIS.get(resp["nivel"], ""),
                               outros=[p_ for p_ in conteudo_treino.PROGRAMAS if p_["slug"] != prog["slug"]])
    return render_template("boas_vindas.html", sugestao=None, objetivos=_OBJETIVOS, niveis=_NIVEIS)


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
        dt = estatisticas.data_local(value, _SP_TZ) if "T" in str(value) else _parse_iso_dt(value)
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
        return lotes.todas(lambda: supabase.table("treino_sessoes").select("*").eq("usuario_id", usuario_id)
                           .order("iniciado_em", desc=True).order("id"))

    def _q_checkin():
        return (supabase.table("checkins").select("data,peso").eq("usuario_id", usuario_id)
                .order("data", desc=True).limit(1).execute()).data or []

    def _q_notif():
        # já deixa o sininho pronto enquanto o resto carrega (senão ele consulta depois, em fila)
        if not _cache_fresh(_NOTIF_CACHE.get(usuario_id)):
            _NOTIF_CACHE[usuario_id] = (_time.time(), dict(_compute_notification_badge(usuario_id)))

    _r = _em_paralelo(treinos=_q_treinos, sessoes=_q_sessoes, checkin=_q_checkin,
                      meta=lambda: _meta_semanal(usuario_id), notif=_q_notif)
    if _r["treinos"] is None or _r["sessoes"] is None:
        return _resposta_erro(503)  # melhor avisar do que mostrar "0 treinos"
    treinos = _r["treinos"]

    total_treinos = len(treinos)
    if treinos:
        featured_treino_name = (treinos[0].get("nome") or "Meu treino").strip() or "Meu treino"

    sessoes = _r["sessoes"]

    treinos_map = {t.get("id"): (t.get("nome") or "Treino") for t in treinos if t.get("id")}

    # dias em que terminou um treino (treino só aberto não conta), no horário do Brasil
    today = _hoje()
    recent_days = [today - timedelta(days=i) for i in range(6, -1, -1)]
    active_days = {estatisticas.data_local(s.get("finalizado_em"), _SP_TZ) for s in sessoes if s.get("finalizado_em")}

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

    last_session = next((s for s in sessoes if s.get("finalizado_em")), None)
    if last_session:
        last_workout_name = treinos_map.get(last_session.get("treino_id")) or last_session.get("treino_nome") or "Ver histórico"
        raw_last = last_session["finalizado_em"]
        dia_last = estatisticas.data_local(raw_last, _SP_TZ)
        if dia_last:
            diff = (today - dia_last).days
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
    sb = g.sb
    sessoes = lotes.todas(lambda: sb.table("treino_sessoes").select("id,finalizado_em").eq("usuario_id", uid)
                          .not_.is_("finalizado_em", "null").order("finalizado_em", desc=True).order("id"))
    sessao_data = {s["id"]: estatisticas.data_local(s.get("finalizado_em"), tz_br) for s in sessoes}
    execs = lotes.por_lotes(
        lambda p: (sb.table("treino_sessao_exercicios").select("id,sessao_id,exercicio_id,carga,series,repeticoes")
                   .in_("sessao_id", p).order("id")), sessao_data)
    # séries detalhadas (quando existem) para recordes mais precisos
    por_sxe = _series_da_sessao([e["id"] for e in execs]) if execs else {}
    for e in execs:
        e["series_lista"] = por_sxe.get(e["id"]) or []

    ex_ids = list({e["exercicio_id"] for e in execs if e.get("exercicio_id")})
    ex_map = _get_exercicios_by_ids_cached(ex_ids) if ex_ids else {}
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

@app.route('/analytics')
@login_required
def analytics():
    """Dashboard simples de graficos por exercicio."""
    usuario_id = session['usuario_id']

    sb = g.sb
    sessoes = lotes.todas(lambda: sb.table('treino_sessoes').select('id').eq('usuario_id', usuario_id)
                          .not_.is_('finalizado_em', 'null').order('id'))
    sxes = lotes.por_lotes(lambda p: sb.table('treino_sessao_exercicios').select('id,exercicio_id')
                           .in_('sessao_id', p).order('id'), [s['id'] for s in sessoes])
    exs = lotes.por_lotes(lambda p: sb.table('exercicios').select('id,nome,grupo').in_('id', p).order('id'),
                          [r.get('exercicio_id') for r in sxes])

    # ordena por grupo/nome
    exs.sort(key=lambda e: ((e.get('grupo') or ''), (e.get('nome') or '')))
    return render_template('analytics.html', exercicios=exs)


def _evolucao_exercicio(usuario_id, exercicio_id):
    """Um ponto por treino finalizado (carga máx., 1RM estimado, volume) + resumo.
    Usado na página de gráfico do exercício e no painel "Evolução" da tela de treino."""
    tz_br = ZoneInfo("America/Sao_Paulo")
    sb = g.sb
    sessoes = lotes.todas(lambda: sb.table("treino_sessoes").select("id, finalizado_em").eq("usuario_id", usuario_id)
                          .not_.is_("finalizado_em", "null").order("finalizado_em", desc=True).order("id"))
    sessao_dt = {s["id"]: s.get("finalizado_em") for s in sessoes}
    rows = lotes.por_lotes(
        lambda p: (sb.table("treino_sessao_exercicios").select("id, sessao_id, carga, series, repeticoes")
                   .eq("exercicio_id", exercicio_id).in_("sessao_id", p).order("id")), sessao_dt)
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
    return pontos, resumo


@app.route("/analytics/exercicio/<exercicio_id>")
@login_required
def analytics_exercicio(exercicio_id):
    usuario_id = session.get("usuario_id")
    if not usuario_id:
        return redirect(url_for("login"))

    ex_res = supabase.table("exercicios").select("id,nome,grupo,gif,instrucoes").eq("id", exercicio_id).limit(1).execute()
    if not ex_res.data:
        abort(404)
    exercicio = ex_res.data[0]

    pontos, resumo = _evolucao_exercicio(usuario_id, exercicio_id)
    return render_template("analytics_exercicio.html", exercicio=exercicio, pontos=pontos, resumo=resumo,
                           instrucao=conteudo_treino.instrucao_para(
                               exercicio.get("nome"), exercicio.get("instrucoes"), exercicio.get("grupo")))


@app.get("/api/exercicio/<exercicio_id>/evolucao")
@login_required
def api_evolucao_exercicio(exercicio_id):
    """Pontos do gráfico de um exercício (só do próprio usuário) para o painel da tela de treino."""
    if not _UUID.fullmatch(exercicio_id):
        abort(404)
    try:
        pontos, resumo = _evolucao_exercicio(session["usuario_id"], exercicio_id)
    except Exception:
        app.logger.exception("evolucao do exercicio")
        return jsonify({"ok": False, "error": "Não foi possível carregar agora."}), 500
    return jsonify({"ok": True, "pontos": pontos[-30:], "resumo": resumo})


@app.route("/checkins", methods=["GET", "POST"])
@login_required
def checkins():
    """Check-in de peso e medidas."""
    usuario_id = session.get("usuario_id")
    if not usuario_id:
        return redirect(url_for("login"))

    if request.method == "POST":
        data_str = (request.form.get("data") or "").strip()
        try:
            dia = date.fromisoformat(data_str) if data_str else _hoje()
        except ValueError:
            dia = None
        if not dia or not date(2000, 1, 1) <= dia <= _hoje():
            flash("Confira a data: ela não pode ser no futuro.", "warning")
            return redirect(url_for("checkins"))
        data_str = dia.isoformat()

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
        for k, (a, b) in corpo_vivo.LIMITES.items():
            if payload[k] is not None and not a <= payload[k] <= b:
                flash(f"Confira: {corpo_vivo.NOMES[k].lower()}.", "warning")
                return redirect(url_for("checkins"))
        if request.form.get("roupa") in ("-1", "0", "1"):  # só aparece depois das perguntas sobre o corpo
            payload["roupa"] = int(request.form["roupa"])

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
        .select("*")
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
        vivo=corpo_vivo.para_tela(usuario_id, rows),
        pontos=pontos,
        fotos=fotos,
        hoje=_hoje().isoformat(),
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
    except Exception:
        app.logger.exception("grupos")
        flash("Não consegui carregar os grupos agora. Tente de novo em instantes.", "danger")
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
        except Exception:
            app.logger.exception("detalhe do exercicio")
            flash("Não consegui salvar agora. Tente de novo.", "danger")
            return redirect(url_for("exercicio_detalhe", id=id))

    # Sempre recarrega os dados do exercício após POST ou GET
    ex = supabase.table("treinos_exercicios") \
        .select("*, exercicio:exercicios!fk_exercicio(*)") \
        .eq("id", id).single().execute().data
    if isinstance(ex.get("exercicio"), list):
        ex["exercicio"] = ex["exercicio"][0]

    # Extrai nome e gif da relação com a tabela `exercicios`
    ex["nome"] = ex["exercicio"]["nome"]
    ex["gif"] = ex["exercicio"]["gif"] or gif_pelo_nome(ex["exercicio"].get("nome"))

    return render_template("exercicio_detalhe.html", ex=ex)

@app.route("/sessao_exercicio/<sxe_id>/remover", methods=["POST"])
@login_required
def remover_sessao_exercicio(sxe_id):
    assert_sessao_exercicio_owner(sxe_id)
    supabase.table("treino_sessao_exercicios").delete().eq("id", sxe_id).execute()
    return jsonify({"ok": True})


@app.route("/historico/<sessao_id>/remover", methods=["POST"])
@login_required
def remover_historico(sessao_id):
    assert_sessao_owner(sessao_id)
    supabase.table("treino_sessoes").delete().eq("id", sessao_id).execute()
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
            novos_ids = [ex_id for ex_id in _ids_validos(selecionados) if ex_id not in set_existentes]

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

    todos = _exercicios_para_escolher()
    grupos = sorted({e["grupo"] for e in todos if e.get("grupo")})
    exercicios = [e for e in todos if not grupo or e.get("grupo") == grupo]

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
    treino_id = request.form.get('treino_id') or ""
    assert_treino_owner(treino_id)
    exercicio_id = next(iter(_ids_validos([request.form.get('exercicio_id')])), None)
    if not exercicio_id:
        flash("Escolha um exercício da lista.", "warning")
        return redirect(url_for('editar_treino', id=treino_id))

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
    exs = sorted(_sem_mesclados(exs), key=lambda e: _normalize_exercise_name(e.get("nome") or ""))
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
    nome = _texto(payload.get("nome"), 80)
    grupo = _texto(payload.get("grupo"), 40)
    instrucoes = _texto(payload.get("instrucoes"), 1000) or None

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
    except Exception:
        app.logger.exception("criar exercicio")
        return jsonify({"ok": False, "error": "Não consegui criar o exercício agora. Tente de novo."}), 503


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

    if not isinstance(ordem_ids, list) or not ordem_ids or not all(isinstance(i, str) for i in ordem_ids):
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
    assert_treino_owner(id)  # valida dono primeiro
    # O histórico é da pessoa: ao apagar o treino, o banco guarda o nome dele em
    # treino_sessoes.treino_nome (tools/sql/2026-12-estresse.sql). Sem essa coluna, apagar
    # o treino apagaria junto todos os treinos já feitos: então não apaga.
    try:
        supabase.table("treino_sessoes").select("treino_nome").limit(1).execute()
    except APIError:
        feitos = (supabase.table("treino_sessoes").select("id").eq("treino_id", id)
                  .not_.is_("finalizado_em", "null").limit(1).execute().data)
        if feitos:
            flash("Este treino tem histórico e não pode ser excluído por enquanto.", "warning")
            return redirect(url_for("ver_treinos"))
    supabase.table("treinos").delete().eq("id", id).execute()  # leva junto os exercícios do treino
    _invalidate_treinos_cache(session.get("usuario_id"))
    flash("Treino excluído. Os treinos que você já fez continuam no histórico.", "success")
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
        sb = g.sb
        sessoes = lotes.todas(lambda: sb.table("treino_sessoes").select("id,iniciado_em").eq("usuario_id", usuario_id)
                              .not_.is_("finalizado_em", "null").neq("id", sessao_atual_id)
                              .order("iniciado_em", desc=True).order("id"))
        if not sessoes:
            return out
        ordem = {s["id"]: i for i, s in enumerate(sessoes)}
        quando = {s["id"]: s.get("iniciado_em") for s in sessoes}
        rows = lotes.por_lotes(
            lambda p: (sb.table("treino_sessao_exercicios").select("id,sessao_id,exercicio_id,carga,series,repeticoes")
                       .in_("sessao_id", p).in_("exercicio_id", exercicio_ids).order("id")), ordem)
    except Exception:
        app.logger.exception("historico_para_sessao")
        return out

    ultimo = {}   # exercicio_id -> sxe mais recente
    for r in rows:
        ex = r.get("exercicio_id")
        if ex not in ultimo or ordem.get(r["sessao_id"], 1e9) < ordem.get(ultimo[ex]["sessao_id"], 1e9):
            ultimo[ex] = r

    # séries detalhadas: da última vez (anterior) e de todas (para o recorde)
    series_por_sxe = _series_da_sessao([r["id"] for r in rows])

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
    sb = g.sb
    try:
        rows = lotes.por_lotes(
            lambda p: (sb.table("treino_sessao_series")
                       .select("id,treino_sessao_exercicio_id,numero_serie,carga,repeticoes,concluida,tipo")
                       .in_("treino_sessao_exercicio_id", p).order("id")), sxe_ids)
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
    tipo = str(d.get("tipo") or "N").upper()[:1]
    if tipo not in ("N", "A", "D"):
        tipo = "N"
    # vazio ou zero = sem repetições; valor impossível é recusado, e não some sem avisar
    reps, carga = _num(d.get("repeticoes")), _num(d.get("carga"))
    reps = int(reps) if reps else None
    if (reps is not None and not 1 <= reps <= REPS_MAX) or (carga is not None and not 0 <= carga <= CARGA_MAX):
        return jsonify({"ok": False, "error": "Confira a carga e as repetições."}), 400
    row = {"treino_sessao_exercicio_id": sxe_id, "numero_serie": numero, "carga": carga, "repeticoes": reps,
           "concluida": bool(d.get("concluida")), "tipo": tipo}
    try:
        supabase.table("treino_sessao_series").upsert(
            row, on_conflict="treino_sessao_exercicio_id,numero_serie").execute()
    except APIError as e:
        if str(e.code) != "23503":
            raise
        # o exercício saiu do treino enquanto a série esperava a internet voltar
        return jsonify({"ok": False, "error": "Esse exercício não está mais no treino."}), 404

    # resumo do exercício: nº de séries e melhor série feita (sem aquecimento)
    try:
        todas = _series_da_sessao([sxe_id]).get(sxe_id, [])
        # aquecimento fica de fora: "series" é o que o próximo treino vai repetir
        upd = {"series": max(1, sum((s.get("tipo") or "N") != "A" for s in todas))}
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
    restantes = sum((s.get("tipo") or "N") != "A" for s in _series_da_sessao([sxe_id]).get(sxe_id, []))
    supabase.table("treino_sessao_exercicios").update({"series": max(1, restantes)}).eq("id", sxe_id).execute()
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
                .eq("id", sessao_id).eq("usuario_id", usuario_id).limit(1).execute().data or [{}])[0]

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

    if not _UUID.fullmatch(sessao_id):
        abort(404)
    # Rodada 1 (em paralelo): sessão + itens + grupos + aquece o cache de exercícios (variações)
    r1 = _em_paralelo(sessao=_sessao, itens=_itens, grupos=_grupos, todos=_todos_exercicios_cached)
    sessao = r1["sessao"]
    # (os itens só são usados depois de confirmar que a sessão é do usuário)
    if sessao is None or r1["itens"] is None:
        return _resposta_erro(503)
    if not sessao:
        abort(404)
    if sessao.get("finalizado_em"):  # treino já terminado abre no histórico, não volta a ser editado
        return redirect(url_for("historico_detalhe", sessao_id=sessao_id))
    itens = r1["itens"]
    grupos_all = r1["grupos"] or []

    # Rodada 2 (em paralelo): séries, histórico, detalhes dos exercícios e nome do treino
    exercicio_ids = [i["exercicio_id"] for i in itens if i.get("exercicio_id")]
    r2 = _em_paralelo(
        series=lambda: _series_da_sessao([i["id"] for i in itens if i.get("id")]),
        hist=lambda: _historico_para_sessao(usuario_id, list(set(exercicio_ids)), sessao_id),
        ex=lambda: _get_exercicios_by_ids_cached(exercicio_ids) if exercicio_ids else {},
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
        # "Anterior": aquecimento compara com aquecimento, série de trabalho com série de trabalho
        ant = [a for a in (h.get("anterior") or []) if a.get("tipo") != "A"]
        filas = {True: iter([a for a in (h.get("anterior") or []) if a.get("tipo") == "A"]), False: iter(ant)}
        for s in lst:
            s["tipo"] = (s.get("tipo") or "N")
            s["carga_txt"] = _fmt_kg(_num(s.get("carga")))
            a = next(filas[s["tipo"] == "A"], None)
            s["anterior_txt"] = (f"{_fmt_kg(a['carga'])} kg × {a['reps'] or '-'}" if a and a.get("carga") is not None
                                 else (f"{a['reps']} reps" if a and a.get("reps") else "—"))
        i["series_lista"] = lst
        i["pr_txt"] = _fmt_kg(h.get("pr_carga")) if h.get("pr_carga") else ""
        i["ultima_txt"] = " · ".join(
            f"{_fmt_kg(a['carga']) if a.get('carga') is not None else '-'}×{a.get('reps') or '-'}"
            for a in ant[:5])
        i["exercicios"] = ex_map.get(i.get("exercicio_id"), {})
        i["instrucao"] = conteudo_treino.instrucao_para(
            i["exercicios"].get("nome"), i["exercicios"].get("instrucoes"), i["exercicios"].get("grupo"))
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
        .eq('usuario_id', usuario_id)
        .single()
        .execute()
        .data
    )

    payload = request.get_json(silent=True) or request.form or {}
    nome = _texto(payload.get('nome'), 80)
    grupo = _texto(payload.get('grupo'), 40)
    instrucoes = _texto(payload.get('instrucoes'), 1000) or None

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
    except Exception:
        app.logger.exception("criar exercicio na sessao")
        return jsonify({'ok': False, 'error': 'Não consegui criar o exercício agora. Tente de novo.'}), 503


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
    rows = [_completar_gif(r) for r in lotes.todas(lambda: client.table("exercicios").select("*").order("id"))]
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
    except Exception:
        app.logger.exception("salvar exercicio")
        return jsonify({"ok": False, "error": "Não consegui salvar agora. Tente de novo."}), 400

    if hasattr(resp, "error") and resp.error:
        return jsonify({"ok": False, "error": str(resp.error)}), 400

    return jsonify({"ok": True})


@app.route("/sessao/<sessao_id>/finalizar", methods=["POST"])
@login_required
def finalizar_sessao(sessao_id):
    assert_sessao_owner(sessao_id)

    observacao = (request.form.get("observacao") or "").replace("\x00", "").strip()[:2000] or None

    supabase.table("treino_sessoes").update({
        "finalizado_em": datetime.now(timezone.utc).isoformat(),
        "observacao": observacao
    }).eq("id", sessao_id).is_("finalizado_em", "null").execute()  # tocar 2x não muda a hora do fim

    return redirect(f"/sessao/{sessao_id}/finalizado_v2")


def _nomear_treinos(sessoes):
    """Põe `treino_nome` em cada sessão (treino já apagado usa o nome que ficou guardado)."""
    sb = g.sb
    nomes = {t["id"]: t["nome"] for t in lotes.por_lotes(
        lambda p: sb.table("treinos").select("id, nome").in_("id", p).order("id"),
        [s.get("treino_id") for s in sessoes])}
    for s in sessoes:
        s["treino_nome"] = nomes.get(s.get("treino_id")) or s.get("treino_nome") or "Treino"


@app.route("/historico")
@login_required
def historico():
    uid = session["usuario_id"]
    sessoes = lotes.todas(lambda: supabase.table("treino_sessoes").select("*").eq("usuario_id", uid)
                          .order("iniciado_em", desc=True).order("id"))
    _nomear_treinos(sessoes)
    return render_template("historico_lista.html", sessoes=sessoes)


@app.route("/historico/<sessao_id>")
@login_required
def historico_detalhe(sessao_id):
    usuario_id = session["usuario_id"]

    sessao = supabase.table("treino_sessoes")         .select("*")         .eq("id", sessao_id)         .eq("usuario_id", usuario_id)         .single()         .execute().data

    if not sessao:
        abort(404)

    _nomear_treinos([sessao])
    treino = {"id": sessao.get("treino_id"), "nome": sessao["treino_nome"]}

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

    hist_rows = _get_exercise_history_rows(usuario_id, ex_ids, before_iso=before_iso)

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

    notas_treino = [] if not treino["id"] else (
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
        nome_treino = _texto(request.form.get("nome_treino"), 80)
        ids = _ids_validos(request.form.getlist("exercicios"))
        if not nome_treino or not ids:
            flash("Preencha o nome e selecione pelo menos um exercício.", "danger")
            return redirect(url_for("criar_treino_manual"))
        _criar_treino_com(nome_treino, [{"exercicio_id": i} for i in ids])
        flash("Treino criado com sucesso!", "success")
        return redirect(url_for("ver_treinos"))

    # ===== GET =====
    exercicios = _exercicios_para_escolher()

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


@app.route('/criar_treino_grupos', methods=['GET', 'POST'])
@login_required
def criar_treino_grupos():
    if request.method == 'POST':
        nome_treino = _texto(request.form.get("nome_treino"), 80)
        ids = _ids_validos(request.form.getlist("exercicios"))
        de_novo = url_for("criar_treino_grupos", grupos=request.args.get("grupos", ""))
        if not nome_treino or not ids:
            flash("Preencha o nome e selecione pelo menos um exercício.", "danger")
            return redirect(de_novo)
        linhas = []
        for ex_id in ids:
            ok, carga, _, reps, msg = _validate_exec_fields(
                request.form.get(f"carga_{ex_id}"), None, request.form.get(f"reps_{ex_id}"))
            if not ok:
                flash(msg, "warning")
                return redirect(de_novo)
            linhas.append({"exercicio_id": ex_id, "carga": carga, "repeticoes": reps,
                           "comentario": _texto(request.form.get(f"comentario_{ex_id}"), 500) or None})
        _criar_treino_com(nome_treino, linhas)
        return redirect(url_for("ver_treinos"))

    # ===== GET =====
    grupos_param = request.args.get("grupos", "")
    grupos = [g.strip() for g in grupos_param.split(",") if g.strip()]

    exercicios = sorted((e for e in _exercicios_para_escolher() if e.get("grupo") in grupos),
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

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))














# =========================
# Notificações (Sino / Drawer) -> notificacoes.py
# =========================
import notificacoes  # noqa: E402

notificacoes.instalar(app, supabase_proxy=supabase, login_required_dec=login_required,
                      em_paralelo=_em_paralelo, cache_fresh=_cache_fresh,
                      skip_user_context=_skip_user_context, notif_cache=_NOTIF_CACHE)
_compute_notification_badge = notificacoes._compute_notification_badge
_build_notifications = notificacoes._build_notifications


# =========================
# Admin: revisar GIFs de exercícios criados por usuários
# =========================

# Telas em arquivos próprios. Importar aqui no fim: elas usam o que foi definido acima.
import admin  # noqa: E402,F401
import coach  # noqa: E402,F401
import ia  # noqa: E402,F401

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 10000))
    app.run(host='0.0.0.0', port=port)
