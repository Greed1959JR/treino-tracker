from supabase import create_client, Client

SUPABASE_URL = "https://togkcfuwsghrzzyhhfie.supabase.co"
SUPABASE_KEY = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6InRvZ2tjZnV3c2docnp6eWhoZmllIiwicm9sZSI6InNlcnZpY2Vfcm9sZSIsImlhdCI6MTc2ODI2NDkxMSwiZXhwIjoyMDgzODQwOTExfQ.1hLVIBzauATIC9eciQUx-M_3lIk-WF1MwnlJggwCKX0"

supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY)


