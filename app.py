import os
from flask import Flask, render_template, request, redirect, session, url_for
from supabase_client import supabase
app = Flask(__name__)

from supabase import create_client, Client

# Supabase
SUPABASE_URL = os.getenv("https://cedfdnlcssvmacetmulc.supabase.co")
SUPABASE_KEY = os.getenv("eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6ImNlZGZkbmxjc3N2bWFjZXRtdWxjIiwicm9sZSI6ImFub24iLCJpYXQiOjE3NTI0MjYzMDksImV4cCI6MjA2ODAwMjMwOX0.NgT77E1NzffZRnzNdbVktzw9Ils8lS0RQpvpIknK9VY")
supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY)

app.secret_key = 'segredo_super_secreto'

# Banco SQLite
# Modelos

@app.route('/')
def home():
    return redirect('/login')

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        nome = request.form.get("nome")
        senha = request.form.get("senha")

        # Consulta na tabela 'usuarios'
        result = supabase.table("usuarios").select("*").eq("Nome", nome).eq("Senha", senha).execute()

        if result.data:
            session["usuario"] = nome
            return redirect("/menu")  # Redireciona para o menu, por exemplo
        else:
            return "Nome ou senha inválidos!"

    return render_template("login.html")

@app.route("/cadastro", methods=["GET", "POST"])
def cadastro():
    if request.method == "POST":
        nome = request.form.get("nome")
        senha = request.form.get("senha")

        # Verifica se nome já existe
        result = supabase.table("usuarios").select("*").eq("Nome", nome).execute()
        if result.data:
            return "Esse nome de usuário já está em uso."

        # Insere novo usuário
        supabase.table("usuarios").insert({"Nome": nome, "Senha": senha}).execute()
        return redirect("/login")

    return render_template("cadastro.html")

@app.route('/menu')
def menu():
    if 'usuario_id' not in session:
        return redirect('/login')
    return render_template('menu.html')
    
@app.route('/grupos', methods=['GET', 'POST'])
def grupos():
    if 'usuario_id' not in session:
        return redirect('/login')

    if request.method == 'POST':
        grupos_selecionados = request.form.getlist('grupos')
        return redirect(url_for('criar_treino_grupos', grupos=','.join(grupos_selecionados)))

    grupos = db.session.query(Exercicio.grupo).distinct().all()
    return render_template('grupos.html', grupos=[g[0] for g in grupos])


@app.route('/exercicio/<int:id>')
def exercicio_unico(id):
    if 'usuario_id' not in session:
        return redirect('/login')
    ex = Exercicio.query.get_or_404(id)
    return render_template('exercicio.html', ex=ex)

@app.route('/exercicios/<grupo>')
def exercicios_por_grupo(grupo):
    if 'usuario_id' not in session:
        return redirect('/login')
    exs = Exercicio.query.filter_by(grupo=grupo).all()
    return render_template('exercicios_grupo.html', grupo=grupo, exs=exs)


@app.route('/ver_treinos')
def ver_treinos():
    if 'usuario_id' not in session:
        return redirect('/login')

    treinos = Treino.query.filter_by(usuario_id=session['usuario_id']).all()
    return render_template('ver_treinos.html', treinos=treinos)

@app.route('/treino/<int:id>')
def treino_detalhado(id):
    if 'usuario_id' not in session:
        return redirect('/login')

    treino = Treino.query.get_or_404(id)

    assoc = TreinoExercicio.query.filter_by(treino_id=treino.id).all()
    detalhes = []

    for a in assoc:
        exercicio = Exercicio.query.get(a.exercicio_id)
        detalhes.append({
            'exercicio': exercicio,
            'carga': a.carga,
            'comentario': a.comentario
        })

    return render_template('ver_treino_detalhado.html', treino=treino, detalhes=detalhes)

@app.route('/treino/<int:id>/editar', methods=['GET', 'POST'])
def editar_treino(id):
    if 'usuario_id' not in session:
        return redirect('/login')

    treino = Treino.query.get_or_404(id)
    assoc = TreinoExercicio.query.filter_by(treino_id=treino.id).all()
    associados_ids = [a.exercicio_id for a in assoc]
    todos_exs = Exercicio.query.all()

    if request.method == 'POST':
        for a in assoc:
            a.carga = request.form.get(f"carga_{a.id}")
            a.comentario = request.form.get(f"comentario_{a.id}")

        novos_ids = request.form.getlist('exercicios')
        for ex_id in novos_ids:
            ex_id_int = int(ex_id)
            if ex_id_int not in associados_ids:
                carga = request.form.get(f"carga_{ex_id}")
                comentario = request.form.get(f"comentario_{ex_id}")
                novo = TreinoExercicio(
                    treino_id=treino.id,
                    exercicio_id=ex_id_int,
                    carga=carga,
                    comentario=comentario
                )
                db.session.add(novo)

        db.session.commit()
        return redirect(url_for('treino_detalhado', id=treino.id))

    return render_template(
        'editar_treino.html',
        treino=treino,
        associados=assoc,
        todos_exs=todos_exs,
        associados_ids=associados_ids
    )


@app.route('/criar_treino', methods=['GET', 'POST'])
def criar_treino():
    if 'usuario_id' not in session:
        return redirect('/login')

    if request.method == 'POST':
        nome_treino = request.form.get('nome_treino')
        exercicios_ids = request.form.getlist('exercicios')

        if not nome_treino or not exercicios_ids:
            return 'Preencha o nome e selecione pelo menos um exercício'

        novo_treino = Treino(nome=nome_treino, usuario_id=session['usuario_id'])
        db.session.add(novo_treino)
        db.session.commit()

        for ex_id in exercicios_ids:
            comentario = request.form.get(f"comentario_{ex_id}")
            carga = request.form.get(f"carga_{ex_id}")
            assoc = TreinoExercicio(
                treino_id=novo_treino.id,
                exercicio_id=int(ex_id),
                comentario=comentario,
                carga=carga
            )
            db.session.add(assoc)

        db.session.commit()
        return redirect('/ver_treinos')

    grupos = db.session.query(Exercicio.grupo).distinct().all()
    return render_template('criar_treino_todos.html', grupos=grupos, Exercicio=Exercicio)

@app.route('/criar_treino_grupos')
def criar_treino_grupos():
    if 'usuario_id' not in session:
        return redirect('/login')

    grupos = request.args.get('grupos', '').split(',')
    exercicios = Exercicio.query.filter(Exercicio.grupo.in_(grupos)).all()
    return render_template('criar_treino_grupos.html', grupos=grupos, exercicios=exercicios)



@app.before_first_request
def inicializar():
    db.create_all()
    seed_exercicios()

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 10000))
    app.run(host='0.0.0.0', port=port)
