"""Mapa muscular, recuperação e relatório do mês."""
import os
import sys
import unittest
from datetime import date, timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
import estatisticas as E  # noqa: E402
import relatorios as R  # noqa: E402

HOJE = date(2026, 12, 18)


class Musculos(unittest.TestCase):
    def test_nomes_parecidos_nao_se_confundem(self):
        m = lambda nome, grupo="": {k for k, v in E.musculos_de({"nome": nome, "grupo": grupo}).items() if v == 1}  # noqa: E731
        self.assertEqual(m("Cadeira Abdutora", "Perna"), {"gluteo"})
        self.assertEqual(m("Cadeira adutora", "Perna"), {"adutor"})
        self.assertEqual(m("Extensora", "Perna"), {"quadriceps"})
        self.assertEqual(m("Mesa Flexora", "Perna"), {"posterior"})
        self.assertEqual(m("Panturrilha Leg Press", "Panturrilha"), {"panturrilha"})
        self.assertEqual(m("Crucifixo Invertido", "Ombro"), {"ombro"})
        self.assertEqual(m("Búlgaro", "Perna"), {"quadriceps"})
        self.assertEqual(m("Meu exercício", "Bíceps"), {"biceps"})
        self.assertEqual(m("Meu exercício", "Cardio"), set())

    def test_todos_tem_nome(self):
        usados = {m for _, p in E._POR_NOME for m in p} | {m for p in E._POR_GRUPO.values() for m in p}
        self.assertEqual(usados, set(E.MUSCULOS))

    def test_volume_e_recuperacao(self):
        datas = {"a": HOJE, "b": HOJE - timedelta(days=4)}
        ex = {"s": {"nome": "Supino Reto", "grupo": "Peito"}, "r": {"nome": "Remada Baixa", "grupo": "Costas"}}
        execs = [{"sessao_id": "a", "exercicio_id": "s", "series": 4, "carga": 50, "repeticoes": 10},
                 {"sessao_id": "b", "exercicio_id": "r", "series": 3, "carga": 40, "repeticoes": 10},
                 {"sessao_id": "a", "exercicio_id": "r", "series": 0}]
        r = E.resumo_periodo(execs, datas, ex, HOJE - timedelta(days=6), HOJE)
        self.assertEqual((r["musculos"]["peito"], r["musculos"]["triceps"], r["musculos"]["costas"]), (4, 2, 3))
        # tríceps só ajudou: não conta como treinado; exercício sem série feita também não
        self.assertEqual(E.recuperacao(execs, datas, ex, HOJE), {"peito": 0, "costas": 4})
        self.assertEqual([E.nivel_volume(n) for n in (0, .5, 4, 7, 10)], [0, 1, 2, 3, 4])


class Mes(unittest.TestCase):
    def test_virada_de_ano(self):
        self.assertEqual(R._mes(date(2026, 1, 1), -1), date(2025, 12, 1))
        self.assertEqual(R._mes(date(2026, 12, 1), 1), date(2027, 1, 1))

    def test_mes_em_andamento_compara_os_mesmos_dias(self):
        datas = {"a": date(2026, 12, 2), "b": date(2026, 11, 3), "c": date(2026, 11, 28)}
        execs = [{"sessao_id": s, "exercicio_id": "x", "series": 2, "carga": c, "repeticoes": 10}
                 for s, c in (("a", 60), ("b", 50), ("c", 50))]
        antigos = R.avisos._sessoes, R.avisos.execucoes_de, R.avisos.exercicios_por_id
        R.avisos._sessoes = lambda uid: datas
        R.avisos.execucoes_de = lambda s: [e for e in execs if e["sessao_id"] in s]
        R.avisos.exercicios_por_id = lambda ids: {"x": {"nome": "Supino", "grupo": "Peito", "gif": None}}
        try:
            r = R.mes_de("eu", date(2026, 12, 1), HOJE)
            self.assertEqual(r["comp"]["treinos"]["txt"], "+0%")       # só o treino de 03/11 entra na conta
            self.assertEqual(r["comp"]["volume"]["txt"], "+20%")
            self.assertEqual([x["nome"] for x in r["recordes"]], ["Supino"])
            nov = R.mes_de("eu", date(2026, 11, 1), HOJE)
            self.assertEqual((nov["treinos"], nov["comp"]["treinos"]), (2, None))
            self.assertEqual(R.mes_de("eu", date(2026, 10, 1), HOJE)["treinos"], 0)
        finally:
            R.avisos._sessoes, R.avisos.execucoes_de, R.avisos.exercicios_por_id = antigos

    def test_grade_do_ano(self):
        g = R.grade_do_ano(2026, {date(2026, 1, 1)}, HOJE)
        self.assertEqual(g[:3], [None] * 3)                               # 01/01/2026 é quinta
        self.assertTrue(g[3]["on"])
        self.assertEqual(len(g), 3 + 365)


if __name__ == "__main__":
    unittest.main()
