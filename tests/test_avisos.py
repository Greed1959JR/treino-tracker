"""Lembrete de treino e resumo da semana, com o banco falso em memória.

  .venv\\Scripts\\python.exe -m unittest discover tests
"""
import os
import sys
import unittest
from datetime import date, datetime, timedelta

from flask import Flask
from jinja2 import DictLoader

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.path.insert(0, os.path.dirname(__file__))
import avisos  # noqa: E402
import estatisticas  # noqa: E402
from test_conta_desafios import Banco, Consulta, Erro  # noqa: E402

DOM = date(2026, 12, 20)  # domingo


class ConsultaU(Consulta):
    """Consulta falsa que também respeita a chave única dos avisos, como o banco de verdade."""

    def insert(self, d):
        if self.nome == "avisos_enviados" and d in self.sb.t[self.nome]:
            raise Erro("23505")
        return super().insert(d)

    def upsert(self, d, on_conflict):
        self.sb.t[self.nome] = [r for r in self.sb.t[self.nome] if r[on_conflict] != d[on_conflict]]
        return super().insert(d)


class BancoU(Banco):
    def table(self, nome):
        return ConsultaU(self, nome)


def as_(dia, hora):
    return datetime(dia.year, dia.month, dia.day, hora, 5, tzinfo=avisos.TZ)


class Contas(unittest.TestCase):
    def test_lembrar(self):
        p = estatisticas.precisa_lembrar
        fixos = [DOM - timedelta(days=7), DOM - timedelta(days=14)]
        self.assertTrue(p(fixos, DOM))
        self.assertFalse(p(fixos + [DOM], DOM))                       # já treinou hoje
        self.assertFalse(p(fixos, DOM + timedelta(days=1)))           # não é o dia da pessoa
        self.assertFalse(p([], DOM))                                  # nunca treinou
        novato = [DOM - timedelta(days=3)]
        self.assertTrue(p(novato, DOM))
        self.assertFalse(p(novato, DOM + timedelta(days=1)))

    def test_resumo(self):
        seg = DOM - timedelta(days=6)
        datas = {"velha": seg - timedelta(days=1), "a": seg, "b": DOM, "depois": DOM + timedelta(days=1)}
        s = lambda c, r, **k: {"carga": c, "repeticoes": r, "concluida": True, **k}  # noqa: E731
        execs = [{"sessao_id": "velha", "exercicio_id": "x", "series": 1, "carga": 50, "repeticoes": 10},
                 {"sessao_id": "a", "exercicio_id": "x",
                  "series_lista": [s(90, 5, tipo="A"), s("52,5", 10), s(60, 10, concluida=False)]},
                 {"sessao_id": "b", "exercicio_id": "novo", "series": 2, "carga": "20", "repeticoes": 10},
                 {"sessao_id": "depois", "exercicio_id": "x", "series": 9, "carga": 99, "repeticoes": 9}]
        r = estatisticas.resumo_semana(execs, datas, {"x": {"nome": "Supino", "grupo": "Peito"}}, seg)
        self.assertEqual((r["treinos"], r["dias"], r["volume"], r["series"]), (2, 2, 925, 3))
        self.assertEqual([(x["nome"], x["carga"], x["antes"]) for x in r["recordes"]], [("Supino", 52.5, 50)])
        self.assertEqual(r["dias_semana"], [True] + [False] * 5 + [True])


class Envio(unittest.TestCase):
    def setUp(self):
        self.b, self.saiu = BancoU(), []
        avisos.bp._got_registered_once = False
        app = Flask("teste")
        app.secret_key = "teste"
        app.jinja_loader = DictLoader({"semana.html": "{{ periodo }}|{{ r.treinos }}|{{ cartao.figura }}"})
        app.add_url_rule("/login", "login", lambda: "login")
        avisos.init(app, lambda: self.b, lambda uid, t, c, **k: self.saiu.append((uid, t, c, k)) or 1,
                    lambda g, nome: {"full": f"/fig/{nome}"})
        self.c = app.test_client()
        fim = lambda d: f"{d.isoformat()}T22:00:00+00:00"  # noqa: E731
        self.b.t["treino_sessoes"] = [
            {"id": "s1", "usuario_id": "eu", "finalizado_em": fim(DOM - timedelta(days=7))},
            {"id": "s2", "usuario_id": "eu", "finalizado_em": fim(DOM - timedelta(days=14))},
            {"id": "s3", "usuario_id": "eu", "finalizado_em": fim(DOM - timedelta(days=2))},
            {"id": "s4", "usuario_id": "outro", "finalizado_em": fim(DOM - timedelta(days=2))}]
        self.b.t["treino_sessao_exercicios"] = [
            {"id": "e1", "sessao_id": "s1", "exercicio_id": "x", "carga": 40, "series": 3, "repeticoes": 10},
            {"id": "e3", "sessao_id": "s3", "exercicio_id": "x", "carga": 50, "series": 3, "repeticoes": 10}]
        self.b.t["exercicios"] = [{"id": "x", "nome": "Supino", "grupo": "Peito", "gif": None}]

    def entrar(self, uid="eu"):
        with self.c.session_transaction() as s:
            s["usuario_id"] = uid

    def test_sem_ligar_ninguem_recebe(self):
        self.assertEqual(avisos.rodada(as_(DOM, 19)), 0)

    def test_envia_na_hora_e_uma_vez_so(self):
        self.b.t["avisos_preferencias"] = [
            {"usuario_id": "eu", "lembrete": True, "hora": 19, "resumo": True},
            {"usuario_id": "outro", "lembrete": True, "hora": 8, "resumo": False}]
        self.assertEqual(avisos.rodada(as_(DOM, 12)), 0)
        self.assertEqual(avisos.rodada(as_(DOM, 19)), 2)
        self.assertEqual(avisos.rodada(as_(DOM, 20)), 0)
        self.assertEqual({u for u, *_ in self.saiu}, {"eu"})
        self.assertEqual(self.saiu[1][2], "1 treino, 1.500 kg de volume, 1 recorde novo. Toque para ver.")
        self.assertEqual(self.saiu[1][3]["url"], "/semana?inicio=2026-12-14")
        self.assertFalse(avisos._reservar("eu", "resumo", DOM))      # dois servidores ao mesmo tempo

    def test_erro_com_um_nao_atrapalha_o_outro(self):
        self.b.t["avisos_preferencias"] = [{"usuario_id": u, "lembrete": True, "hora": 19, "resumo": False}
                                           for u in ("aaa", "eu")]
        original = avisos._sessoes
        self.addCleanup(setattr, avisos, "_sessoes", original)
        avisos._sessoes = lambda uid: 1 / 0 if uid == "aaa" else original(uid)
        self.assertEqual(avisos.rodada(as_(DOM, 19)), 1)

    def test_preferencias(self):
        self.assertEqual(self.c.get("/avisos").status_code, 401)
        self.entrar()
        self.assertFalse(self.c.get("/avisos").json["lembrete"])
        self.assertEqual(self.c.post("/avisos", json={"hora": 3, "lembrete": True}).status_code, 400)
        for hora in (7, 20):
            self.assertTrue(self.c.post("/avisos", json={"hora": hora, "lembrete": True, "resumo": False}).json["ok"])
        d = self.c.get("/avisos").json
        self.assertEqual((d["lembrete"], d["hora"], d["resumo"]), (True, 20, False))
        self.assertEqual(len(self.b.t["avisos_preferencias"]), 1)
        self.b.ausentes = {"avisos_preferencias"}
        self.assertEqual(self.c.get("/avisos").status_code, 503)

    def test_tela(self):
        self.assertEqual(self.c.get("/semana").status_code, 302)
        self.entrar()
        self.assertEqual(self.c.get("/semana?inicio=2026-12-16").get_data(as_text=True), "14/12 a 20/12|1|/fig/Supino")
        for ruim in ("abc", "0001-01-01", "9999-12-31"):
            self.assertEqual(self.c.get("/semana?inicio=" + ruim).status_code, 200)


if __name__ == "__main__":
    unittest.main()
