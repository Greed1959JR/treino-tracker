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


class Criados(unittest.TestCase):
    BOM = {"treino": "t1", "nome": "Remada Cavalinho", "grupo": "Costas", "series": 3, "reps": 10,
           "como_fazer": ["Segure o halter com as duas mãos.", "Puxe até a barriga.", "Desça devagar."]}

    def rodar(self, criados, **d):
        p = mt.ler_pedido({"quantidade": 2, "novos": ["1"], **d})
        pedido = {}

        def ia(payload):
            pedido.update(payload["response_format"]["json_schema"]["schema"]["properties"])
            return {"criados": criados, "resposta": ""}
        with mock.patch.object(ai_coach, "_chamar", side_effect=ia):
            r = ai_coach.gerar(p, EXS)
        return r, pedido

    def test_entra_no_treino_com_o_passo_a_passo(self):
        r, _ = self.rodar([self.BOM])
        self.assertEqual(r["treinos"][0]["exercicios"][-1]["id"], "novo-0")
        self.assertEqual(len(r["novos"]["novo-0"]["como"]), 3)

    def test_so_aceita_o_que_da_para_fazer_e_ainda_nao_existe(self):
        maquina = {**self.BOM, "nome": "Remada Articulada na Máquina"}
        for nome, criados, d in (
                ("já existe com outras palavras", [{**self.BOM, "nome": "Supino Reto com Halteres"}], {}),
                ("uma palavra só", [{**self.BOM, "nome": "Remada"}], {}),
                ("sem passo a passo", [{**self.BOM, "como_fazer": []}], {}),
                ("grupo errado", [{**self.BOM, "grupo": "Orelha"}], {}),
                ("aparelho em casa", [maquina], {"local": "halteres"}),
                ("peso sem equipamento", [self.BOM], {"local": "corpo"}),
                ("lixo", [None, 3, {"nome": None}], {}), ("não é lista", "x", {})):
            with self.subTest(nome):
                self.assertEqual(self.rodar(criados, **d)[0]["novos"], {})
        self.assertEqual(len(self.rodar([maquina])[0]["novos"]), 1)

    def test_com_dor_ou_desligado_nem_pede(self):
        for d in ({"dores": ["joelho"]}, {"novos": []}):
            r, pedido = self.rodar([self.BOM], **d)
            self.assertEqual(r["novos"], {})
            self.assertNotIn("criados", pedido)

    def test_todo_exercicio_novo_tem_animacao_e_instrucao(self):
        import re

        import conteudo_treino
        with open(os.path.join(RAIZ, "tools", "sql", "2026-12-exercicios-novos.sql"), encoding="utf-8") as f:
            linhas = re.findall(r"\('([^']+)', '([^']+)', '[^']+', '([^']+)\.gif'\)", f.read())
        self.assertEqual(len(linhas), 26)
        for nome, norm, arq in linhas:
            with self.subTest(nome):
                self.assertEqual(mt.normalizar(nome), norm)
                self.assertIn(norm, mt._EX)
                self.assertTrue(conteudo_treino.instrucao_para(nome))
                for pasta, ext in (("grande", "webp"), ("leve", "webp"), ("thumbs", "jpg")):
                    self.assertTrue(os.path.isfile(os.path.join(RAIZ, "static", "gifs", pasta, f"{arq}.{ext}")))


if __name__ == "__main__":
    unittest.main()
