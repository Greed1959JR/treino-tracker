from flask import Blueprint, request, render_template, session, redirect
from config.supabase_client import supabase

exercicio_editar_treino_bp = Blueprint('exercicio_editar_treino', __name__)

@exercicio_editar_treino_bp.route('/treino/<id>/editar', methods=["GET", "POST"])
def editar_treino(id):
    if 'usuario_id' not in session:
        return redirect('/login')

    if request.method == "POST":
        for key, value in request.form.items():
            if key.startswith("carga_"):
                exercicio_id = key.replace("carga_", "")
                supabase.table("treinos_exercicios").update({
                    "carga": value
                }).eq("id", exercicio_id).execute()
            if key.startswith("comentario_"):
                exercicio_id = key.replace("comentario_", "")
                supabase.table("treinos_exercicios").update({
                    "comentario": value
                }).eq("id", exercicio_id).execute()

    # Após POST ou GET, recarrega os dados do treino
    treino = supabase.table("treinos").select("*").eq("id", id).execute().data[0]
    assoc = supabase.table("treinos_exercicios").select("*").eq("treino_id", id).execute().data

    detalhes = []
    for a in assoc:
        ex = supabase.table("exercicios").select("*").eq("id", a["exercicio_id"]).execute().data[0]
        detalhes.append({
            "id": a["id"],
            "exercicio": ex,
            "carga": a["carga"],
            "comentario": a["comentario"]
        })

    return render_template("ver_treino_detalhado.html", treino=treino, detalhes=detalhes)
