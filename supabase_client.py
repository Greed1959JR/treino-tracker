import os
from supabase import create_client, Client

SUPABASE_URL = (os.getenv("SUPABASE_URL") or "").strip()
SUPABASE_KEY = (
    (os.getenv("SUPABASE_SERVICE_ROLE_KEY") or "").strip()
    or (os.getenv("SUPABASE_ANON_KEY") or "").strip()
    or (os.getenv("SUPABASE_KEY") or "").strip()
)

if not SUPABASE_URL:
    raise RuntimeError("SUPABASE_URL não configurada no Render.")
if not SUPABASE_KEY:
    raise RuntimeError("SUPABASE_KEY não configurada no Render (service_role/anon).")

supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY)
