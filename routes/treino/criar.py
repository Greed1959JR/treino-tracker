from flask import Blueprint, render_template, request, redirect, session
from config.supabase_client import supabase
import uuid

treino_criar_bp = Blueprint('treino_criar', __name__)

@treino_criar_bp.route("/criar_treino", methods=["GET", "POST"])
def criar_treino():
    if 'usuario_id' not in session:
        return redirect('/login')

    if request.method == "POST":
        nome = request.form.get("nome")
        usuario_id = session["usuario_id"]
        treino_id = str(uuid.uuid4())

        supabase.table("treinos").insert({
            "id": treino_id,
            "usuario_id": usuario_id,
            "nome": nome
        }).execute()

        return redirect("/treinos")

    return render_template("criar_treino.html")
