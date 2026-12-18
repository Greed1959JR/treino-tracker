"""Bugs achados no teste de estresse: estes testes impedem que eles voltem.

  .venv\\Scripts\\python.exe -m unittest discover tests
"""
import os
import re
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

RAIZ = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, RAIZ)

import app as a
import lotes


class Consulta:
    """Imita o Supabase: no máximo 1000 linhas por pedido."""
    def __init__(self, linhas):
        self.linhas = linhas

    def range(self, ini, fim):
        self.corte = (ini, min(fim, ini + 999))
        return self

    def execute(self):
        ini, fim = self.corte
        return SimpleNamespace(data=self.linhas[ini:fim + 1])


class Lotes(unittest.TestCase):
    def test_passa_de_mil_linhas(self):
        for n in (0, 1, 999, 1000, 1001, 2500):
            self.assertEqual(len(lotes.todas(lambda: Consulta(list(range(n))))), n)

    def test_lista_grande_de_ids(self):
        tamanhos = []

        def busca(pedaco):
            tamanhos.append(len(pedaco))
            return Consulta(pedaco)
        ids = [f"id{i}" for i in range(820)]
        self.assertEqual(lotes.por_lotes(busca, ids + ids[:5] + [None]), ids)
        self.assertLessEqual(max(tamanhos), lotes.LOTE)
        self.assertEqual(lotes.por_lotes(busca, []), [])


class Numeros(unittest.TestCase):
    def test_recusa_o_que_nao_e_numero(self):
        for ruim in ("nan", "inf", "-inf", "abc", "", None):
            self.assertIsNone(a._num(ruim), ruim)
        self.assertEqual(a._num("42,5"), 42.5)


class Enderecos(unittest.TestCase):
    def test_botoes_das_notificacoes_existem(self):
        with open(os.path.join(RAIZ, "notificacoes.py"), encoding="utf-8") as f:
            fonte = f.read()
        acoes = re.findall(r'"action": f?"([^"]+)", "type": "(\w+)"', fonte)
        self.assertGreater(len(acoes), 5)
        mapa = a.app.url_map.bind("localhost")
        for url, tipo in acoes:
            url = re.sub(r"\{[^}]*\}", "00000000-0000-4000-8000-000000000000", url)
            mapa.match(url.split("#")[0].split("?")[0], method="GET" if tipo == "link" else "POST")


class TelaDeErro(unittest.TestCase):
    def setUp(self):
        self.c = a.app.test_client()

    def test_pagina_que_nao_existe(self):
        r = self.c.get("/nao-existe")
        self.assertEqual(r.status_code, 404)
        self.assertIn("Ir para o início", r.get_data(as_text=True))

    def test_erro_inesperado_nao_mostra_detalhe(self):
        antes = a.app.config.get("PROPAGATE_EXCEPTIONS")
        a.app.config["PROPAGATE_EXCEPTIONS"] = False
        try:
            with mock.patch.dict(a.app.view_functions, {"login": mock.Mock(side_effect=RuntimeError("segredo"))}), \
                    self.assertLogs(a.app.logger, "ERROR"):
                r = self.c.get("/login")
        finally:
            a.app.config["PROPAGATE_EXCEPTIONS"] = antes
        self.assertEqual(r.status_code, 500)
        self.assertNotIn("segredo", r.get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
