
from flask import Flask, render_template, request, redirect, session, url_for
from supabase import create_client, Client
import os

# Supabase direto no código para evitar erro de env
SUPABASE_URL = "https://cedfdnlcssvmacetmulc.supabase.co"
SUPABASE_KEY = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6ImNlZGZkbmxjc3N2bWFjZXRtdWxjIiwicm9sZSI6ImFub24iLCJpYXQiOjE3NTI0MjYzMDksImV4cCI6MjA2ODAwMjMwOX0.NgT77E1NzffZRnzNdbVktzw9Ils8lS0RQpvpIknK9VY"
supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY)

app = Flask(__name__)
app.secret_key = 'segredo_super_secreto'

@app.route("/")
def home():
    return redirect(url_for("login"))

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        nome = request.form.get("nome")
        senha = request.form.get("senha")
        result = supabase.table("usuarios").select("*").eq("Nome", nome).eq("Senha", senha).execute()
        if result.data:
            session["usuario"] = nome
            return redirect(url_for("menu"))
        else:
            return "Login inválido"
    return render_template("login.html")

@app.route("/cadastro", methods=["GET", "POST"])
def cadastro():
    if request.method == "POST":
        nome = request.form.get("nome")
        senha = request.form.get("senha")
        result = supabase.table("usuarios").select("*").eq("Nome", nome).execute()
        if result.data:
            return "Esse nome de usuário já existe."
        supabase.table("usuarios").insert({"Nome": nome, "Senha": senha}).execute()
        return redirect(url_for("login"))
    return render_template("cadastro.html")

@app.route("/menu")
def menu():
    if "usuario" not in session:
        return redirect(url_for("login"))
    return render_template("menu.html", usuario=session["usuario"])

@app.route("/grupos", methods=["GET", "POST"])
def grupos():
    if "usuario" not in session:
        return redirect(url_for("login"))

    if request.method == "POST":
        grupos_selecionados = request.form.getlist("grupos")
        if not grupos_selecionados:
            return "Nenhum grupo selecionado"
        return redirect(url_for("criar_treino_grupos", grupos=",".join(grupos_selecionados)))

    res = supabase.table("exercicios").select("grupo").eq("usuario", session["usuario"]).execute()
    grupos = list(set([g["grupo"] for g in res.data if "grupo" in g]))
    return render_template("grupos.html", grupos=grupos)

@app.route("/exercicios/<grupo>")
def exercicios_por_grupo(grupo):
    if "usuario" not in session:
        return redirect(url_for("login"))

    res = supabase.table("exercicios").select("*").eq("usuario", session["usuario"]).eq("grupo", grupo).execute()
    exs = res.data
    return render_template("exercicios_grupo.html", grupo=grupo, exs=exs)

@app.route("/criar_treino_grupos")
def criar_treino_grupos():
    if "usuario" not in session:
        return redirect(url_for("login"))

    grupos_str = request.args.get("grupos", "")
    if not grupos_str:
        return "Nenhum grupo selecionado."

    grupos = grupos_str.split(",")
    res = supabase.table("exercicios").select("*").eq("usuario", session["usuario"]).execute()
    exercicios = [e for e in res.data if e["grupo"] in grupos]
    return render_template("criar_treino_grupos.html", grupos=grupos, exercicios=exercicios)

@app.route("/logout")
def logout():
    session.pop("usuario", None)
    return redirect(url_for("login"))

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    app.run(host='0.0.0.0', port=port)
