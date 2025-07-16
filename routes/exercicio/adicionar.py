from flask import Blueprint, render_template, request, redirect, session
from config.supabase_client import supabase
import uuid

exercicio_adicionar_bp = Blueprint('exercicio_adicionar', __name__)

@exercicio_adicionar_bp.route("/treino/<treino_id>/adicionar_exercicio", methods=["GET", "POST"])
def adicionar_exercicio(treino_id):
    if 'usuario_id' not in session:
        return redirect('/login')

    if request.method == "POST":
        exercicio_id = request.form.get("exercicio_id")
        carga = request.form.get("carga")
        comentario = request.form.get("comentario")

        supabase.table("treinos_exercicios").insert({
            "id": str(uuid.uuid4()),
            "treino_id": treino_id,
            "exercicio_id": exercicio_id,
            "carga": carga,
            "comentario": comentario
        }).execute()

        return redirect(f"/treino/{treino_id}")

    # GET → mostrar lista de exercícios disponíveis
    exercicios = supabase.table("exercicios").select("*").execute().data
    return render_template("adicionar_exercicio.html", treino_id=treino_id, exercicios=exercicios)
