
from flask import Flask, render_template, request, redirect, session, url_for
from supabase import create_client, Client
import os

# Supabase direto no código
SUPABASE_URL = "https://cedfdnlcssvmacetmulc.supabase.co"
SUPABASE_KEY = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6ImNlZGZkbmxjc3N2bWFjZXRtdWxjIiwicm9sZSI6ImFub24iLCJpYXQiOjE3NTI0MjYzMDksImV4cCI6MjA2ODAwMjMwOX0.NgT77E1NzffZRnzNdbVktzw9Ils8lS0RQpvpIknK9VY"  # ATUALIZE SUA CHAVE AQUI
supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY)

app = Flask(__name__)
app.secret_key = "segredo"

@app.route("/")
def index():
    if "usuario" not in session:
        return redirect("/login")
    usuario = session["usuario"]
    result = supabase.table("exercicios").select("*").eq("usuario", usuario).execute()
    exercicios = result.data or []
    return render_template("index.html", exercicios=exercicios)

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        nome = request.form["nome"]
        senha = request.form["senha"]
        result = supabase.table("usuarios").select("*").eq("Nome", nome).eq("Senha", senha).execute()
        if result.data:
            session["usuario"] = nome
            return redirect("/")
        return render_template("login.html", erro="Credenciais inválidas.")
    return render_template("login.html")

@app.route("/logout")
def logout():
    session.clear()
    return redirect("/login")

@app.route("/criar", methods=["GET", "POST"])
def criar():
    if "usuario" not in session:
        return redirect("/login")
    if request.method == "POST":
        nome = request.form["nome"]
        grupo = request.form["grupo"]
        carga = request.form["carga"]
        supabase.table("exercicios").insert({
            "nome": nome,
            "grupo": grupo,
            "carga": int(carga),
            "usuario": session["usuario"]
        }).execute()
        return redirect("/")
    return render_template("criar.html")

@app.route("/grupos")
def grupos():
    if "usuario" not in session:
        return redirect("/login")
    usuario = session["usuario"]
    result = supabase.table("exercicios").select("grupo").eq("usuario", usuario).execute()
    grupos = list(set([e["grupo"] for e in result.data]))
    return render_template("grupos.html", grupos=grupos)

@app.route("/excluir/<id>")
def excluir(id):
    if "usuario" not in session:
        return redirect("/login")
    supabase.table("exercicios").delete().eq("id", id).execute()
    return redirect("/")

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 10000))
    app.run(host="0.0.0.0", port=port)
