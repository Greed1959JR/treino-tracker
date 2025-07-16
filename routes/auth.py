from flask import Blueprint, render_template, request, redirect, session
from config.supabase_client import supabase

auth_bp = Blueprint('auth', __name__)

# Rota principal redireciona para login
@auth_bp.route('/')
def home():
    return redirect('/login')

# Página de login
@auth_bp.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        nome = request.form.get('nome')
        senha = request.form.get('senha')

        result = supabase.table("usuarios").select("*") \
            .eq("Nome", nome).eq("Senha", senha).execute()

        if result.data:
            session["usuario"] = nome
            session["usuario_id"] = result.data[0]["id"]
            return redirect("/menu")
        return "Nome ou senha inválidos!"
    
    return render_template("login.html")

# Página de cadastro
@auth_bp.route('/cadastro', methods=['GET', 'POST'])
def cadastro():
    if request.method == 'POST':
        nome = request.form.get('nome')
        senha = request.form.get('senha')

        # Evita duplicação de nome
        existe = supabase.table("usuarios").select("*") \
            .eq("Nome", nome).execute()

        if existe.data:
            return "Esse nome de usuário já existe."

        supabase.table("usuarios").insert({"Nome": nome, "Senha": senha}).execute()
        return redirect('/login')

    return render_template("cadastro.html")

# Logout
@auth_bp.route('/logout')
def logout():
    session.clear()
    return redirect('/login')
