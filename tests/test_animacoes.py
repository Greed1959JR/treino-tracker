"""Toda animação existe nos três tamanhos e o app usa as próprias, não as do Supabase.

  .venv\\Scripts\\python.exe -m unittest discover tests
"""
import os
import sys
import unittest

RAIZ = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, RAIZ)
GIFS = os.path.join(RAIZ, "static", "gifs")


def nomes(pasta):
    return {os.path.splitext(f)[0] for f in os.listdir(os.path.join(GIFS, pasta))}


class Animacoes(unittest.TestCase):
    def test_tres_tamanhos(self):
        self.assertEqual(nomes("leve"), nomes("grande"))
        self.assertEqual(nomes("leve"), nomes("thumbs"))

    def test_endereco_do_supabase_usa_a_animacao_local(self):
        import app as a
        with a.app.test_request_context("/"):
            m = a.ex_media("https://x.supabase.co/storage/v1/object/public/exercicios/stiff.gif")
            self.assertIn("gifs/leve/stiff.webp", m["anim"])
            self.assertIn("gifs/grande/stiff.webp", m["full"])
            self.assertIn("gifs/thumbs/stiff.jpg", m["poster"])
            for stem in a._GIF_POR_NOME.values():
                self.assertIn(stem, nomes("leve"))
            self.assertIn("rosca_alternada", a.ex_media(None, "Rosca alternada")["anim"])
            self.assertIn("ombro_maquina", a.ex_media("", "Ombro máquina")["anim"])
            self.assertEqual(a.ex_media(None, "Exercício inventado")["anim"], "")


if __name__ == "__main__":
    unittest.main()
