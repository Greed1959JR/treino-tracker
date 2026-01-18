import os
from typing import Optional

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


def get_supabase_client(access_token: Optional[str] = None, *, use_service_role: bool = False) -> Client:
    """Retorna um client do Supabase.

    - Sem access_token: client anon (publico).
    - Com access_token: autentica o PostgREST com o JWT do usuario (RLS passa a valer).
    - use_service_role=True: usa service_role (bypassa RLS). Use somente em rotas admin.

    Compatibilidade:
    Algumas versoes do supabase-py nao aceitam `headers=` em create_client.
    Por isso, aplicamos o JWT usando `client.postgrest.auth(token)` quando disponivel.
    """

    key = _pick_key(use_service_role)
    client: Client = create_client(SUPABASE_URL, key)

    if access_token:
        # Para RLS funcionar, precisamos que o PostgREST envie Authorization: Bearer <jwt>
        try:
            # supabase-py v1/v2
            client.postgrest.auth(access_token)
        except Exception:
            # Fallback bem defensivo: tenta setar headers diretamente se existir
            try:
                pg = getattr(client, "postgrest", None)
                if pg is not None and hasattr(pg, "headers"):
                    pg.headers["Authorization"] = f"Bearer {access_token}"
            except Exception:
                # Se nao conseguir setar, deixe falhar em runtime na query (melhor do que crashar aqui)
                pass

    return client


def get_service_client() -> Client:
    """Client com service_role (bypassa RLS)."""
    return get_supabase_client(use_service_role=True)
