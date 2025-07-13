
from flask import Flask, render_template, request, redirect, session, url_for
from supabase_client import supabase

app = Flask(__name__)
app.secret_key = 'segredo_super_secreto'

@app.route('/')
def index():
    if 'usuario_id' in session:
        return redirect(url_for('menu'))
    return redirect(url_for('login'))

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        nome = request.form['nome']
        senha = request.form['senha']
        response = supabase.table('usuarios').select('*').eq('Nome', nome).eq('Senha', senha).execute()
        usuario = response.data[0] if response.data else None
        if usuario:
            session['usuario_id'] = usuario['id']
            session['usuario_nome'] = usuario['Nome']
            return redirect(url_for('menu'))
        else:
            return render_template('login.html', erro='Nome ou senha inválidos')
    return render_template('login.html')

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('login'))

@app.route('/menu')
def menu():
    try:
        if 'usuario_id' not in session:
            return redirect(url_for('login'))
        return render_template('menu.html', nome=session.get('usuario_nome'))
    except Exception as e:
        return f"Erro interno: {e}", 500


@app.route('/grupos')
def grupos():
    if 'usuario_id' not in session:
        return redirect(url_for('login'))
    return render_template('grupos.html')

@app.route('/exercicios/<grupo>')
def exercicios_grupo(grupo):
    if 'usuario_id' not in session:
        return redirect(url_for('login'))
    response = supabase.table('exercicios').select('*').eq('grupo', grupo).execute()
    exercicios = response.data
    return render_template('exercicios_grupo.html', grupo=grupo, exercicios=exercicios)

@app.route('/salvar_exercicio', methods=['POST'])
def salvar_exercicio():
    if 'usuario_id' not in session:
        return redirect(url_for('login'))

    nome = request.form['nome']
    grupo = request.form['grupo']
    gif = request.form['gif']

    supabase.table('exercicios').insert({
        'usuario_id': session['usuario_id'],
        'nome': nome,
        'grupo': grupo,
        'gif': gif
    }).execute()

    return redirect(url_for('grupos'))

if __name__ == '__main__':
    import os
    port = int(os.environ.get('PORT', 5000))
    app.run(host='0.0.0.0', port=port)
