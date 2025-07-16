from flask import Blueprint, render_template, session, redirect

menu_bp = Blueprint('menu', __name__)

@menu_bp.route('/menu')
def menu():
    if 'usuario_id' not in session:
        return redirect('/login')
    return render_template('menu.html')
