from supabase import create_client

# Substitua pelos seus dados reais
SUPABASE_URL = "https://cedfdnlcssvmacetmulc.supabase.co"
SUPABASE_KEY = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6ImNlZGZkbmxjc3N2bWFjZXRtdWxjIiwicm9sZSI6ImFub24iLCJpYXQiOjE3NTI0MjYzMDksImV4cCI6MjA2ODAwMjMwOX0.NgT77E1NzffZRnzNdbVktzw9Ils8lS0RQpvpIknK9VY"

supabase = create_client(SUPABASE_URL, SUPABASE_KEY)
