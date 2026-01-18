import os
from supabase import create_client, Client

SUPABASE_URL = (os.getenv("SUPABASE_URL") or "").strip()

# Por padrão, prefira ANON key (para combinar com RLS quando habilitado).
# Use service_role SOMENTE quando você quiser bypass total (ex.: rotas/admin),
# controlando via SUPABASE_USE_SERVICE_ROLE=true.
SUPABASE_ANON_KEY = (os.getenv("SUPABASE_ANON_KEY") or "").strip()
SUPABASE_SERVICE_ROLE_KEY = (os.getenv("SUPABASE_SERVICE_ROLE_KEY") or "").strip()
SUPABASE_KEY_FALLBACK = (os.getenv("SUPABASE_KEY") or "").strip()

USE_SERVICE_ROLE = (os.getenv("SUPABASE_USE_SERVICE_ROLE") or "").strip().lower() in ("1", "true", "yes")

SUPABASE_KEY = (
    (SUPABASE_SERVICE_ROLE_KEY if USE_SERVICE_ROLE else "")
    or SUPABASE_ANON_KEY
    or SUPABASE_KEY_FALLBACK
)

if not SUPABASE_URL:
    raise RuntimeError("SUPABASE_URL não configurada no Render.")
if not SUPABASE_KEY:
    raise RuntimeError("SUPABASE_KEY não configurada no Render (anon/service_role).")

supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY)
