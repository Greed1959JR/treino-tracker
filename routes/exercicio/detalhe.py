from flask import Blueprint, render_template, request, redirect, session
from config.supabase_client import supabase

exercicio_detalhe_bp = Blueprint('exercicio_detalhe', __name__)

@exercicio_detalhe_bp.route('/exercicio/<id>/detalhe', methods=["GET", "POST"])
def exercicio_detalhe(id):
    if 'usuario_id' not in session:
        return redirect('/login')

    if request.method == "POST":
        carga = request.form.get("carga")
        comentario = request.form.get("comentario")

        supabase.table("treinos_exercicios").update({
            "carga": carga,
            "comentario": comentario
        }).eq("id", id).execute()

    # Recarrega os dados do exercício
    ex = supabase.table("treinos_exercicios") \
        .select("*, exercicio:exercicio_id(*)") \
        .eq("id", id).execute().data[0]

    # Organiza os campos
    ex["nome"] = ex["exercicio"]["nome"]
    ex["gif"] = ex["exercicio"]["gif"]

    return render_template("exercicio_detalhe.html", ex=ex)
