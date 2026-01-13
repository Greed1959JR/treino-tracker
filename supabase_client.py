from supabase import create_client, Client

SUPABASE_URL = "https://togkcfuwsghrzzyhhfie.supabase.co"
SUPABASE_KEY = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6InRvZ2tjZnV3c2docnp6eWhoZmllIiwicm9sZSI6InNlcnZpY2Vfcm9sZSIsImlhdCI6MTc2ODI2NDkxMSwiZXhwIjoyMDgzODQwOTExfQ.1hLVIBzauATIC9eciQUx-M_3lIk-WF1MwnlJggwCKX0"

supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY)

import os
from supabase import create_client, Client

SUPABASE_URL = os.getenv("https://togkcfuwsghrzzyhhfie.supabase.co")
SUPABASE_KEY = os.getenv("eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6InRvZ2tjZnV3c2docnp6eWhoZmllIiwicm9sZSI6InNlcnZpY2Vfcm9sZSIsImlhdCI6MTc2ODI2NDkxMSwiZXhwIjoyMDgzODQwOTExfQ.1hLVIBzauATIC9eciQUx-M_3lIk-WF1MwnlJggwCKX0Y") or os.getenv("eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6InRvZ2tjZnV3c2docnp6eWhoZmllIiwicm9sZSI6ImFub24iLCJpYXQiOjE3NjgyNjQ5MTEsImV4cCI6MjA4Mzg0MDkxMX0.mGjhXGUSiS_Wdj-sKVYXVeuTt1WSsJvewYrRN4JZocA") or os.getenv("sb_secret_-1YIyw5RvCtyPzjEFUx33w_kukv2oUD")

if not SUPABASE_URL or not SUPABASE_KEY:
    raise RuntimeError("Configure SUPABASE_URL e SUPABASE_KEY no Render.")

supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY)


