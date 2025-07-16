from flask import Flask
from routes.auth import auth_bp
from routes.menu import menu_bp

from routes.treino.visualizar import treino_visualizar_bp
from routes.treino.editar import treino_editar_bp
from routes.treino.criar import treino_criar_bp

from routes.exercicio.detalhe import exercicio_detalhe_bp
from routes.exercicio.adicionar import exercicio_adicionar_bp
from routes.exercicio.remover import exercicio_remover_bp
from routes.exercicio.editar_treino import exercicio_editar_treino_bp

app = Flask(__name__)
app.secret_key = 'chave-secreta-supersegura'

# Blueprints
app.register_blueprint(auth_bp)
app.register_blueprint(menu_bp)
app.register_blueprint(treino_visualizar_bp)
app.register_blueprint(treino_editar_bp)
app.register_blueprint(treino_criar_bp)
app.register_blueprint(exercicio_detalhe_bp)
app.register_blueprint(exercicio_adicionar_bp)
app.register_blueprint(exercicio_remover_bp)
app.register_blueprint(exercicio_editar_treino_bp)

if __name__ == '__main__':
    import os
    port = int(os.environ.get('PORT', 10000))
    app.run(host='0.0.0.0', port=port)
