
import os
from flask import Flask, render_template, request, redirect, session, url_for
from flask_sqlalchemy import SQLAlchemy
from supabase_client import supabase
app = Flask(__name__)
app.secret_key = 'segredo_super_secreto'

# Banco SQLite
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///treino.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
db = SQLAlchemy(app)

# Modelos
class Usuario(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    nome = db.Column(db.String(100), nullable=False)
    senha = db.Column(db.String(100), nullable=False)

class Exercicio(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    nome = db.Column(db.String(100), nullable=False)
    grupo = db.Column(db.String(50), nullable=False)
    gif = db.Column(db.String(100), nullable=False)

class Treino(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    nome = db.Column(db.String(100), nullable=False)
    usuario_id = db.Column(db.Integer, db.ForeignKey('usuario.id'), nullable=False)

class TreinoExercicio(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    treino_id = db.Column(db.Integer, db.ForeignKey('treino.id'), nullable=False)
    exercicio_id = db.Column(db.Integer, db.ForeignKey('exercicio.id'), nullable=False)
    comentario = db.Column(db.String(200))
    carga = db.Column(db.String(50))  # pode ser '40kg', '5x10', etc.


# SEED de exercícios
def seed_exercicios():
    if Exercicio.query.first():
        return

    exercicios = [
        Exercicio(nome='Supino Reto', grupo='peito', gif='/static/gifs/supino_reto.gif'),
        Exercicio(nome='Supino Inclinado', grupo='peito', gif='/static/gifs/supino_inclinado.gif'),
        Exercicio(nome='Supino Declinado', grupo='peito', gif='/static/gifs/supino_declinado.gif'),
        Exercicio(nome='Crucifixo', grupo='peito', gif='/static/gifs/crucifixo.gif'),
        Exercicio(nome='Crossover', grupo='peito', gif='/static/gifs/crossover.gif'),

        Exercicio(nome='Puxada Frente', grupo='costas', gif='/static/gifs/puxada_frontal.gif'),
        Exercicio(nome='Puxada Costas', grupo='costas', gif='/static/gifs/puxada_nuca.gif'),
        Exercicio(nome='Remada Baixa', grupo='costas', gif='/static/gifs/remada_baixa.gif'),
        Exercicio(nome='Remada Curvada', grupo='costas', gif='/static/gifs/remada_curvada.gif'),
        Exercicio(nome='Crucifixo Invertido', grupo='costas', gif='/static/gifs/crucifixo_invertido.gif'),
        Exercicio(nome= 'Remada Unilateral', grupo='costas', gif='/static/gifs/remada_unilateral.gif'),

        Exercicio(nome='Agachamento', grupo='pernas', gif='/static/gifs/agachamento.gif'),
        Exercicio(nome='Cadeira Extensora', grupo='pernas', gif='/static/gifs/extensora.gif'),
        Exercicio(nome='Mesa Flexora', grupo='pernas', gif='/static/gifs/mesa_flexora.gif'),
        Exercicio(nome='Leg Press', grupo='pernas', gif='/static/gifs/leg_press.gif'),
        Exercicio(nome='Passada', grupo='pernas', gif='/static/gifs/passada.gif'),
        Exercicio(nome='Stiff', grupo='pernas', gif='/static/gifs/stiff.gif'),
        Exercicio(nome='Sumo', grupo='pernas', gif='/static/gifs/sumo.gif'),
        Exercicio(nome='Cadeira Extensora', grupo='pernas', gif='/static/gifs/cadeira_extensora.gif'),

        Exercicio(nome='Panturrilha Leg Press', grupo='panturilha', gif='/static/gifs/panturrilha_leg_press.gif'),
        Exercicio(nome='Panturrilha Cross', grupo='panturilha', gif='/static/gifs/panturrilha.gif'),
        Exercicio(nome='Panturrilha em Pé', grupo='panturilha', gif='/static/gifs/panturrilha_em_pe.gif'),
        

        Exercicio(nome='Elevação de Quadril', grupo='glúteos', gif='/static/gifs/elevacao_quadril.gif'),
        Exercicio(nome='Bulgaro', grupo='glúteos', gif='/static/gifs/bulgaro.gif'),
        Exercicio(nome='Gluteo Maquina', grupo='glúteos', gif='/static/gifs/gluteo_maquina.gif'),
        Exercicio(nome='Abdutora Cross', grupo='glúteos', gif='/static/gifs/abdutora_cross.gif'),
        Exercicio(nome='Cadeira Abdutora', grupo='glúteos', gif='/static/gifs/cadeira_abdutora.gif'),
  

        Exercicio(nome='Rosca Direta', grupo='biceps', gif='/static/gifs/rosca_direta.gif'),
        Exercicio(nome='Rosca Concentrada', grupo='biceps', gif='/static/gifs/rosca_concentrada.gif'),
        Exercicio(nome='Rosca Scott', grupo='biceps', gif='/static/gifs/rosca_scott.gif'),
        Exercicio(nome='Rosca Martelo', grupo='biceps', gif='/static/gifs/rosca_martelo.gif'),
        Exercicio(nome='Rosca Inversa', grupo='biceps', gif='/static/gifs/rosca_inversa.gif'),

        Exercicio(nome='Tríceps Corda', grupo='triceps', gif='/static/gifs/triceps_corda.gif'),
        Exercicio(nome='Tríceps Testa', grupo='triceps', gif='/static/gifs/triceps_testa.gif'),
        Exercicio(nome='Triceps Banco', grupo='triceps', gif='/static/gifs/triceps_banco.gif'),

        Exercicio(nome='Elevação Lateral', grupo='ombro', gif='/static/gifs/elevacao_lateral.gif'),
        Exercicio(nome='Elevação Frontal', grupo='ombro', gif='/static/gifs/elevacao_frontal.gif'),
        Exercicio(nome='Desenvolvimento Halteres', grupo='ombro', gif='/static/gifs/desenvolvimento_halteres.gif'),

        Exercicio(nome='Abdominal Supra', grupo='abdomen', gif='/static/gifs/abdominal_supra.gif'),
        Exercicio(nome='Elevação de Pernas', grupo='abdomen', gif='/static/gifs/elevacao_pernas.gif'),
        Exercicio(nome='Prancha', grupo='abdomen', gif='/static/gifs/prancha.gif'),
    ]

    db.session.bulk_save_objects(exercicios)
    db.session.commit()

# Rotas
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
