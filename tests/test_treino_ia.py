"""Treino IA: o que a pessoa marcou (local, dor, quantidade) vale sempre, com ou sem a IA.

  .venv\\Scripts\\python.exe -m unittest discover tests
"""
import itertools
import os
import sys
import unittest
from unittest import mock

RAIZ = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, RAIZ)

import ai_coach
import montador_treino as mt

GRUPOS = {"peito": "Peito", "costas": "Costas", "ombro": "Ombro", "quad": "Perna", "posterior": "Perna"}
EXS = [{"id": f"id-{n}", "nome": n, "grupo": GRUPOS.get(d[0].split("_")[0], "Outro")} for n, d in mt._EX.items()]


def gerar(**d):
    p = mt.ler_pedido(d)
    return p, ai_coach.gerar(p, EXS, usar_ia=False)


class Regras(unittest.TestCase):
    def test_local_dor_e_quantidade_sempre_respeitados(self):
        dores = [[], *[[d] for d in mt.DORES], ["joelho", "lombar"]]
        for q, local, nivel, tempo, div, dor in itertools.product(
                range(1, 7), mt.LOCAIS, mt.NIVEIS, ("30", "75"), mt.DIVISOES, dores):
            with self.subTest(q=q, local=local, nivel=nivel, tempo=tempo, div=div, dor=dor):
                p, r = gerar(quantidade=q, local=local, nivel=nivel, tempo=tempo, divisao=div, dores=dor)
                self.assertEqual(len(r["treinos"]), q)
                for t in r["treinos"]:
                    ids = [e["id"] for e in t["exercicios"]]
                    self.assertEqual(len(ids), len(set(ids)), "exercício repetido")
                    self.assertGreaterEqual(len(ids), 3)
                    for e in t["exercicios"]:
                        for x in [e["id"], *e["opcoes"]]:  # vale também para o botão Trocar
                            _, onde, piora, _ = mt._EX[x[3:]]
                            self.assertIn(local[0] if local != "corpo" else "c", onde)
                            self.assertFalse(set(piora.split()) & set(dor))
                        self.assertTrue(2 <= e["series"] <= 5 and 4 <= e["reps"] <= 60)

    def test_entende_o_texto(self):
        casos = {
            "tenho dor no joelho e quero foco em glúteo": (["joelho"], ["gluteo"], "academia"),
            "Treino de peito e tríceps": ([], ["peito", "triceps"], "academia"),
            "em casa só com halteres": ([], [], "halteres"),
            "não quero treinar perna": ([], [], "academia"),
            "meu ombro esquerdo dói": (["ombro"], [], "academia"),
            "sem dor no ombro": ([], [], "academia"),
            "treino em casa sem equipamento": ([], [], "corpo"),
        }
        for texto, (dores, foco, local) in casos.items():
            p = mt.ler_pedido({"texto": texto})
            self.assertEqual((p["dores"], p["foco"], p["local"]), (dores, foco, local), texto)

    def test_pedido_estragado_nao_quebra(self):
        for lixo in (None, [], {}, "x" * 9000, -5, float("inf")):
            d = {k: lixo for k in ("objetivo", "nivel", "local", "divisao", "quantidade", "tempo", "dores", "foco", "texto")}
            self.assertTrue(gerar(**d)[1]["treinos"])

    def test_um_treino_com_foco(self):
        _, r = gerar(quantidade=1, foco=["peito", "triceps"])
        self.assertEqual(r["treinos"][0]["nome"], "Peito e tríceps")
        tipos = {mt._EX[e["id"][3:]][0] for e in r["treinos"][0]["exercicios"]}
        self.assertLessEqual(tipos, {"peito_base", "peito_iso", "triceps"})


class ComIA(unittest.TestCase):
    def rodar(self, resposta):
        p = mt.ler_pedido({"quantidade": 1, "local": "halteres", "dores": ["joelho"], "texto": "oi"})
        with mock.patch.object(ai_coach, "_chamar", side_effect=resposta if callable(resposta) else lambda _: resposta):
            return ai_coach.gerar(p, EXS)

    def test_escolha_proibida_ou_repetida_e_trocada(self):
        ruim = {"exercicio": "leg press", "series": 99, "reps": 900}
        igual = {"exercicio": "supino reto halter", "series": 3, "reps": 10}
        r = self.rodar({"t1": {"v1": ruim, "v2": igual, "v3": igual, "v4": None, "v5": "x"}, "resposta": "ok"})
        nomes = [e["id"][3:] for e in r["treinos"][0]["exercicios"]]
        self.assertTrue(r["com_ia"])
        self.assertNotIn("leg press", nomes)
        self.assertEqual(len(nomes), len(set(nomes)))
        self.assertIn("supino reto halter", nomes)

    def test_ia_fora_do_ar(self):
        def cai(_):
            raise ai_coach.IAIndisponivel("teste")
        with self.assertLogs("app", "WARNING"):
            r = self.rodar(cai)
        self.assertFalse(r["com_ia"])
        self.assertTrue(r["treinos"][0]["exercicios"])


if __name__ == "__main__":
    unittest.main()
