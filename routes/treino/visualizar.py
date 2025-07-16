from flask import Blueprint, render_template, session, redirect
from config.supabase_client import supabase

treino_visualizar_bp = Blueprint('treino_visualizar', __name__)

@treino_visualizar_bp.route("/treinos")
def ver_treinos():
    if 'usuario_id' not in session:
        return redirect('/login')

    usuario_id = session['usuario_id']

    treinos = supabase.table("treinos").select("*") \
        .eq("usuario_id", usuario_id).execute().data

    return render_template("ver_treinos.html", treinos=treinos)

@treino_visualizar_bp.route("/treino/<id>")
def ver_treino_detalhado(id):
    if 'usuario_id' not in session:
        return redirect('/login')

    # Busca treino
    treino = supabase.table("treinos").select("*").eq("id", id).execute().data[0]

    # Busca associação de exercícios com o treino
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
