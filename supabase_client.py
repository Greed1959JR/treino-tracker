import os
import time
from typing import Optional, Tuple, Dict

from supabase import create_client, Client

SUPABASE_URL = (os.getenv("SUPABASE_URL") or "").strip()
SUPABASE_ANON_KEY = (os.getenv("SUPABASE_ANON_KEY") or "").strip()
SUPABASE_SERVICE_ROLE_KEY = (os.getenv("SUPABASE_SERVICE_ROLE_KEY") or "").strip()
SUPABASE_KEY_FALLBACK = (os.getenv("SUPABASE_KEY") or "").strip()

if not SUPABASE_URL:
    raise RuntimeError("SUPABASE_URL nao configurada no ambiente.")

# Chave publica (anon) deve ser usada para requests normais com RLS.
if not SUPABASE_ANON_KEY and not SUPABASE_KEY_FALLBACK:
    raise RuntimeError("SUPABASE_ANON_KEY (ou SUPABASE_KEY) nao configurada no ambiente.")


def _pick_key(use_service_role: bool) -> str:
    if use_service_role:
        if not SUPABASE_SERVICE_ROLE_KEY:
            raise RuntimeError("SUPABASE_SERVICE_ROLE_KEY nao configurada no ambiente.")
        return SUPABASE_SERVICE_ROLE_KEY

    return SUPABASE_ANON_KEY or SUPABASE_KEY_FALLBACK


# =========================
# Client cache
# =========================
# Criar um client do supabase a cada request pode custar caro (TLS + pool HTTP).
# Como o app usa RLS via JWT, a forma segura de reaproveitar conexões é:
# - manter um client por (use_service_role, access_token/anon)
# - aplicar .postgrest.auth(token) no client correspondente
#
# OBS: em ambientes multi-worker (gunicorn), este cache é por worker-process.
# =========================
_CLIENT_CACHE: Dict[Tuple[bool, str], Tuple[Client, float]] = {}
_CACHE_MAX = int(os.getenv("SUPABASE_CLIENT_CACHE_MAX", "32"))
_CACHE_TTL_SECONDS = int(os.getenv("SUPABASE_CLIENT_CACHE_TTL", "3600"))  # 1h


def _cache_get(key: Tuple[bool, str]) -> Optional[Client]:
    now = time.time()
    item = _CLIENT_CACHE.get(key)
    if not item:
        return None
    client, ts = item
    if (now - ts) > _CACHE_TTL_SECONDS:
        # expira
        try:
            _CLIENT_CACHE.pop(key, None)
        except Exception:
            pass
        return None
    # refresh LRU timestamp
    _CLIENT_CACHE[key] = (client, now)
    return client


def _cache_put(key: Tuple[bool, str], client: Client) -> None:
    now = time.time()
    _CLIENT_CACHE[key] = (client, now)

    # Evict LRU se passar do limite
    if len(_CLIENT_CACHE) <= _CACHE_MAX:
        return
    # remove o mais antigo
    oldest_key = None
    oldest_ts = float("inf")
    for k, (_, ts) in _CLIENT_CACHE.items():
        if ts < oldest_ts:
            oldest_key, oldest_ts = k, ts
    if oldest_key is not None:
        _CLIENT_CACHE.pop(oldest_key, None)


def get_supabase_client(access_token: Optional[str] = None, *, use_service_role: bool = False) -> Client:
    """Retorna um client do Supabase (com cache por token).

    - Sem access_token: client anon (publico).
    - Com access_token: autentica o PostgREST com o JWT do usuario (RLS passa a valer).
    - use_service_role=True: usa service_role (bypassa RLS). Use somente em rotas admin.

    Compatibilidade:
    Algumas versoes do supabase-py nao aceitam `headers=` em create_client.
    Por isso, aplicamos o JWT usando `client.postgrest.auth(token)` quando disponivel.
    """
    key = _pick_key(use_service_role)

    token_key = access_token or "__anon__"
    cache_key = (use_service_role, token_key)

    client = _cache_get(cache_key)
    if client is None:
        client = create_client(SUPABASE_URL, key)
        # aplica auth se necessário
        if access_token:
            try:
                client.postgrest.auth(access_token)
            except Exception:
                try:
                    pg = getattr(client, "postgrest", None)
                    if pg and hasattr(pg, "session"):
                        pg.session.headers.update({"Authorization": f"Bearer {access_token}"})
                except Exception:
                    pass
        _cache_put(cache_key, client)
        return client

    # garante que o token está aplicado (barato e seguro)
    if access_token:
        try:
            client.postgrest.auth(access_token)
        except Exception:
            try:
                pg = getattr(client, "postgrest", None)
                if pg and hasattr(pg, "session"):
                    pg.session.headers.update({"Authorization": f"Bearer {access_token}"})
            except Exception:
                pass
    return client
