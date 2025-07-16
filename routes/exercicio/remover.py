from flask import Blueprint, redirect, session
from config.supabase_client import supabase

exercicio_remover_bp = Blueprint('exercicio_remover', __name__)

@exercicio_remover_bp.route("/exercicio/<id>/remover", methods=["POST"])
def remover_exercicio(id):
    if 'usuario_id' not in session:
        return redirect('/login')

    # Busca treino_id antes de remover
    resultado = supabase.table("treinos_exercicios").select("*").eq("id", id).execute()
    if not resultado.data:
        return "Exercício não encontrado", 404

    treino_id = resultado.data[0]["treino_id"]

    # Remove da tabela de associação
    supabase.table("treinos_exercicios").delete().eq("id", id).execute()

    return redirect(f"/treino/{treino_id}")
