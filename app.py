
from flask import Flask, render_template, request, redirect, session, url_for
from supabase import create_client, Client
import os

# Supabase direto no código
SUPABASE_URL = "https://cedfdnlcssvmacetmulc.supabase.co"
SUPABASE_KEY = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6ImNlZGZkbmxjc3N2bWFjZXRtdWxjIiwicm9sZSI6ImFub24iLCJpYXQiOjE3NTI0MjYzMDksImV4cCI6MjA2ODAwMjMwOX0.NgT77E1NzffZRnzNdbVktzw9Ils8lS0RQpvpIknK9VY"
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

        res = supabase.table("usuarios").select("*").eq("Nome", nome).eq("Senha", senha).execute()
        if res.data:
            session["usuario"] = nome
            return redirect("/")
        else:
            return "Nome ou senha incorretos!"
    return render_template("login.html")

@app.route("/cadastro", methods=["GET", "POST"])
def cadastro():
    if request.method == "POST":
        nome = request.form["nome"]
        senha = request.form["senha"]

        existe = supabase.table("usuarios").select("*").eq("Nome", nome).execute()
        if existe.data:
            return "Esse nome já está em uso."
        supabase.table("usuarios").insert({"Nome": nome, "Senha": senha}).execute()
        return redirect("/login")
    return render_template("cadastro.html")

@app.route("/remover/<int:id>")
def remover(id):
    if "usuario" not in session:
        return redirect("/login")
    supabase.table("exercicios").delete().eq("id", id).execute()
    return redirect("/")

@app.route("/logout")
def logout():
    session.clear()
    return redirect("/login")

@app.route("/adicionar", methods=["GET", "POST"])
def adicionar():
    if "usuario" not in session:
        return redirect("/login")

    if request.method == "POST":
        nome = request.form["nome"]
        grupo = request.form["grupo"]
        carga = request.form["carga"]
        usuario = session["usuario"]
        supabase.table("exercicios").insert({
            "nome": nome,
            "grupo": grupo,
            "carga": carga,
            "usuario": usuario
        }).execute()
        return redirect("/")

    return render_template("adicionar.html")

@app.route("/grupo/<grupo>")
def grupo(grupo):
    if "usuario" not in session:
        return redirect("/login")
    usuario = session["usuario"]
    res = supabase.table("exercicios").select("*").eq("grupo", grupo).eq("usuario", usuario).execute()
    exercicios = res.data or []
    return render_template("grupo.html", grupo=grupo, exercicios=exercicios)

@app.route("/ver_exercicios/<nome>")
def ver_exercicios(nome):
    res = supabase.table("exercicios").select("*").eq("usuario", nome).execute()
    exercicios = res.data or []
    return render_template("ver_exercicios.html", nome=nome, exercicios=exercicios)

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)
