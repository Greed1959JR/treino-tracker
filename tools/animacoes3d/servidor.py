"""Gera as animações dos exercícios com o boneco 3D do app.

1. .venv\\Scripts\\python.exe tools\\animacoes3d\\servidor.py
2. Abra http://localhost:5002 e, no console do navegador, rode:
     folha()   -> confere início, meio e fim de cada exercício
     gerar()   -> grava as animações (ou só algumas: gerar(['supino_reto']))

Grava em static/gifs: grande/<nome>.webp (tela cheia), leve/<nome>.webp e thumbs/<nome>.jpg.
Só aceita acesso deste computador.
"""
import io
import os
import re

from flask import Flask, abort, request, send_from_directory
from PIL import Image

AQUI = os.path.dirname(os.path.abspath(__file__))
GIFS = os.path.join(AQUI, "..", "..", "static", "gifs")
CICLO_MS = 2200
app = Flask(__name__)
quadros: dict = {}


@app.before_request
def so_daqui():
    if request.method == "POST":
        nome = (request.view_args or {}).get("nome", "")
        if not re.fullmatch(r"[a-z0-9_]+", nome) or request.headers.get("Origin") != "http://localhost:5002":
            abort(400)


@app.get("/")
@app.get("/<path:arq>")
def pagina(arq="index.html"):
    r = send_from_directory(AQUI, arq)
    r.headers["Cache-Control"] = "no-store"
    return r


@app.post("/quadro/<nome>/<int:i>")
def quadro(nome, i):
    quadros.setdefault(nome, {})[i] = Image.open(io.BytesIO(request.get_data())).convert("RGB")
    return "ok"


@app.post("/fim/<nome>/<int:n>")
def fim(nome, n):
    qs = quadros[nome]
    fs = [qs[i] if i in qs else qs[n - i] for i in range(n)]  # a volta repete os quadros da ida
    del quadros[nome]
    for pasta, lado, q in (("grande", 500, 78), ("leve", 320, 72)):
        os.makedirs(os.path.join(GIFS, pasta), exist_ok=True)
        ims = [f if lado == f.width else f.resize((lado, lado), Image.LANCZOS) for f in fs]
        ims[0].save(os.path.join(GIFS, pasta, nome + ".webp"), "WEBP", save_all=True, append_images=ims[1:],
                    duration=round(CICLO_MS / n), loop=0, quality=q, method=4)
    fs[n // 4].resize((320, 320), Image.LANCZOS).save(
        os.path.join(GIFS, "thumbs", nome + ".jpg"), quality=80, optimize=True)
    return "ok"


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5002, threaded=True)
