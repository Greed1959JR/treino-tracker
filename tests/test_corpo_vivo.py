"""Desenho do corpo: perguntas, estimativas e o que mudou entre os check-ins."""
import os
import sys
import unittest
from datetime import date

from flask import Flask
from jinja2 import DictLoader

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.path.insert(0, os.path.dirname(__file__))
import corpo_vivo as C  # noqa: E402
from test_conta_desafios import Banco, Consulta  # noqa: E402

P = {"figura": "m", "altura_cm": 175, "silhueta": 3, "definicao": 2, "objetivo": "gordura"}


def ck(dia, **k):
    return {"data": f"2026-12-{dia:02d}", "peso": None, "cintura": None, "peito": None, "braco": None, "quadril": None, **k}


class Estimativa(unittest.TestCase):
    def test_figuras_vao_da_mais_fina_para_a_mais_larga(self):
        for figs in C.opcoes_silhueta().values():
            cinturas = [f["cintura"] for f in figs]
            self.assertEqual(cinturas, sorted(set(cinturas)))

    def test_medida_com_fita_vale_como_esta(self):
        ps = C.passos(P, [ck(8, peso=82, cintura=90), ck(1, peso=84, cintura=92)])
        self.assertEqual([p["medidas"]["cintura"] for p in ps], [92, 90])     # e em ordem de data

    def test_sem_fita_estima_pelo_peso_e_pela_roupa(self):
        c = lambda *cks: [p["medidas"]["cintura"] for p in C.passos(P, cks)]  # noqa: E731
        a, b = c(ck(1, peso=80), ck(8, peso=76))
        self.assertAlmostEqual(b / a, 1 - .9 * .05)
        a, b = c(ck(1, peso=80), ck(8, peso=80, roupa=-1))
        self.assertAlmostEqual(b / a, .98)
        a, b = c(ck(1, peso=80), ck(8, peso=81, roupa=-1))                    # subiu o peso, mas a roupa folgou
        self.assertAlmostEqual(b / a, .98)
        a, b = c(ck(1, peso=80), ck(8, peso=72, roupa=-1))                    # não soma duas vezes
        self.assertAlmostEqual(b / a, 1 - .9 * .1)

    def test_desenho_acompanha(self):
        m = C.montar(P, [ck(1, peso=84, cintura=92), ck(15, peso=80, cintura=87)], date(2026, 12, 18))
        a, b = (p["forma"] for p in m["passos"])
        self.assertLess(b["cintura"], a["cintura"])
        mud = {x["nome"]: x for x in m["passos"][1]["mudou"]}
        self.assertEqual((mud["Peso"]["txt"], mud["Cintura"]["txt"]), ("−4 kg", "−5 cm"))
        self.assertTrue(mud["Cintura"]["bom"])
        self.assertTrue(mud["Quadril"]["txt"].startswith("≈"))
        self.assertEqual(m["proximo"], "em 4 dias")

    def test_casos_de_borda(self):
        self.assertEqual(C.montar(P, [], date(2026, 12, 18))["passos"], [])
        self.assertEqual(len(C.montar(P, [ck(1, braco=35)], date(2026, 12, 18))["passos"]), 1)  # sem peso
        muitos = [ck(1 + i % 28, peso=80) | {"data": date.fromordinal(739000 + i).isoformat()} for i in range(300)]
        self.assertEqual(len(C.montar(P, muitos, date(2026, 12, 18))["passos"]), C.MAX_PASSOS)
        self.assertIsNone(C.montar(P, [ck(1, peso=80)], date(2026, 12, 18))["aviso"])
        self.assertIn("médico", C.montar(P, [ck(1, peso=50)], date(2026, 12, 18))["aviso"])


class Respostas(unittest.TestCase):
    ok = {"figura": "f", "altura_cm": "1,65", "peso": "60,5", "silhueta": "2", "definicao": "1", "objetivo": "massa", "cintura": ""}

    def test_valida(self):
        p, m, erro = C.ler_respostas(self.ok)
        self.assertEqual((p["altura_cm"], m, erro), (165, {"peso": 60.5}, None))
        for ruim in ({"altura_cm": "17"}, {"peso": ""}, {"peso": "abc"}, {"silhueta": "9"}, {"silhueta": "x"},
                     {"figura": ""}, {"objetivo": "outro"}, {"cintura": "900"}):
            self.assertIsNotNone(C.ler_respostas({**self.ok, **ruim})[2], ruim)


class ConsultaU(Consulta):
    def upsert(self, d, on_conflict):
        chaves = on_conflict.split(",")
        for r in self.sb.t[self.nome]:
            if all(r.get(k) == d[k] for k in chaves):
                self.col(*d)
                r.update(d)
                return self.select()
        return self.insert(d)


class BancoU(Banco):
    def table(self, nome):
        return ConsultaU(self, nome)


class Telas(unittest.TestCase):
    def setUp(self):
        self.b = BancoU()
        C.bp._got_registered_once = False
        app = Flask("teste")
        app.secret_key = "teste"
        app.jinja_loader = DictLoader({"corpo_perguntas.html": "{{ v.get('peso') }}|{{ tem_perfil }}"})
        app.add_url_rule("/login", "login", lambda: "login")
        app.add_url_rule("/checkins", "checkins", lambda: "medidas")
        C.init(app, lambda: self.b)
        self.app, self.c = app, app.test_client()

    def test_responder_mudar_e_apagar(self):
        self.assertIn("/login", self.c.get("/corpo/perguntas").headers["Location"])
        with self.c.session_transaction() as s:
            s["usuario_id"] = "eu"
        self.assertEqual(self.c.post("/corpo/perguntas", data={**Respostas.ok, "altura_cm": "9"}).get_data(as_text=True), "60,5|False")
        self.assertEqual(self.b.t["corpo_perfil"], [])                     # resposta errada não salva nada
        self.b.t["checkins"] = [{"usuario_id": "eu", "data": C.datetime.now(C.avisos.TZ).date().isoformat(), "braco": 30}]
        for peso in ("60,5", "61"):
            self.assertEqual(self.c.post("/corpo/perguntas", data={**Respostas.ok, "peso": peso}).status_code, 302)
        self.assertEqual((len(self.b.t["corpo_perfil"]), len(self.b.t["checkins"])), (1, 1))
        self.assertEqual((self.b.t["checkins"][0]["peso"], self.b.t["checkins"][0]["braco"]), (61, 30))  # não apaga o que já tinha
        with self.app.app_context():
            self.assertEqual(len(C.para_tela("eu", self.b.t["checkins"])["passos"]), 1)
            self.assertIsNone(C.para_tela("outro", [])["perfil"])
            self.c.post("/corpo/perguntas/apagar")
            self.assertEqual((self.b.t["corpo_perfil"], len(self.b.t["checkins"])), ([], 1))
            self.b.ausentes = {"corpo_perfil"}                             # SQL ainda não rodado: some sem quebrar
            self.assertIsNone(C.para_tela("eu", []))
        self.assertEqual(self.c.get("/corpo/perguntas").status_code, 302)


if __name__ == "__main__":
    unittest.main()
