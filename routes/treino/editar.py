from flask import Blueprint, request, redirect, session
from config.supabase_client import supabase

treino_editar_bp = Blueprint('treino_editar', __name__)

@treino_editar_bp.route("/treino/<id>/renomear", methods=["POST"])
def renomear_treino(id):
    if 'usuario_id' not in session:
        return redirect('/login')

    novo_nome = request.form.get("novo_nome")
    if novo_nome:
        supabase.table("treinos").update({"nome": novo_nome}).eq("id", id).execute()

    return redirect(f"/treino/{id}")
