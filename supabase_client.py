import os
from supabase import create_client, Client

SUPABASE_URL = os.environ.get("SUPABASE_URL")
SUPABASE_ANON_KEY = os.environ.get("SUPABASE_ANON_KEY")

def get_supabase_client(access_token: str | None = None) -> Client:
    """
    Retorna um client do Supabase.
    Se access_token for passado, usa JWT do usuário (RLS funciona).
    Se não, usa anon key.
    """
    if access_token:
        return create_client(
            SUPABASE_URL,
            SUPABASE_ANON_KEY,
            headers={
                "Authorization": f"Bearer {access_token}"
            }
        )

    return create_client(SUPABASE_URL, SUPABASE_ANON_KEY)
