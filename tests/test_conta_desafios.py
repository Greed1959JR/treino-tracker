"""Testes do "Apagar minha conta" e dos desafios com um banco FALSO em memória.

  .venv\\Scripts\\python.exe -m unittest discover tests

Não acessa a internet nem o Supabase.
"""
import os
import re
import sys
import unittest
from datetime import date

import werkzeug
from flask import Flask
from jinja2 import DictLoader

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
import conta  # noqa: E402
import desafios  # noqa: E402

# o cliente de teste do Flask 2.2 lê werkzeug.__version__, que não existe no Werkzeug 3.x
werkzeug.__version__ = getattr(werkzeug, "__version__", "3")

TABELAS = ("perfis usuarios exercicios exercise_aliases treinos treinos_exercicios treino_sessoes "
           "treino_sessao_exercicios treino_sessao_series checkins notification_dismissals notification_state "
           "password_resets personal_notes personal_invites personal_student_links push_subscriptions "
           "fotos_progresso desafios desafio_participantes avisos_preferencias avisos_enviados corpo_perfil").split()
# (filha, coluna) -> mãe: apagar a mãe antes da filha dá erro, como no banco de verdade
FKS = {("treino_sessao_series", "treino_sessao_exercicio_id"): "treino_sessao_exercicios",
       ("treino_sessao_exercicios", "sessao_id"): "treino_sessoes",
       ("treino_sessao_exercicios", "exercicio_id"): "exercicios",
       ("treino_sessoes", "treino_id"): "treinos", ("treinos_exercicios", "treino_id"): "treinos",
       ("treinos_exercicios", "exercicio_id"): "exercicios", ("exercise_aliases", "exercise_id"): "exercicios",
       ("exercicios", "mesclado_em"): "exercicios", ("checkins", "usuario_id"): "perfis",
       ("notification_state", "usuario_id"): "perfis", ("notification_dismissals", "usuario_id"): "perfis",
       ("desafio_participantes", "desafio_id"): "desafios"}


class Erro(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


def colunas_do_sql():
    """{tabela: colunas} lido dos arquivos de estrutura em tools/sql."""
    pasta, achou = os.path.join(os.path.dirname(__file__), "..", "tools", "sql"), {}
    for arq in ("schema_banco_teste.sql", "2026-12-series-e-premium.sql", "2026-12-desafios.sql", "2026-12-avisos.sql",
                "2026-12-corpo.sql"):
        with open(os.path.join(pasta, arq), encoding="utf-8") as f:
            sql = f.read()
        for nome, corpo in re.findall(r'create table if not exists public\."?(\w+)"? \((.*?)\n\);', sql, re.S):
            achou[nome] = {m for m in re.findall(r'^\s+"?(\w+)"?\s', corpo, re.M) if m != "primary"}
        for nome, coluna in re.findall(r"alter table public\.(\w+)\s+add column if not exists (\w+)", sql):
            achou[nome].add(coluna)
    return achou


COLUNAS = colunas_do_sql()


class Consulta:
    def __init__(self, sb, nome):
        self.sb, self.nome, self.filtros, self.acao, self.ord, self.faixa = sb, nome, [], ("select",), None, None

    def col(self, *nomes):
        errados = set(nomes) - COLUNAS[self.nome]
        if errados:
            raise AssertionError(f"coluna que não existe em {self.nome}: {errados}")

    def select(self, campos="*"): self.col(*(campos.split(",") if campos != "*" else [])); return self
    def insert(self, d): self.col(*d); self.acao = ("insert", d); return self
    def update(self, d): self.col(*d); self.acao = ("update", d); return self
    def delete(self): self.acao = ("delete",); return self
    def eq(self, c, v): self.col(c); self.filtros.append(lambda r: r.get(c) == v); return self
    def neq(self, c, v): self.col(c); self.filtros.append(lambda r: r.get(c) != v); return self
    def gte(self, c, v): self.col(c); self.filtros.append(lambda r: (r.get(c) or "") >= v); return self
    def lt(self, c, v): self.col(c); self.filtros.append(lambda r: r.get(c) is not None and r[c] < v); return self
    def in_(self, c, vs): self.col(c); vs = list(vs); self.filtros.append(lambda r: r.get(c) in vs); return self
    def order(self, c, desc=False): self.col(c); self.ord = (c, desc); return self
    def range(self, a, b): self.faixa = (a, b + 1); return self
    def limit(self, n): self.faixa = (0, n); return self

    def execute(self):
        if self.nome in self.sb.ausentes:
            raise Erro("42P01")
        if self.nome in self.sb.quebradas:
            raise Erro("500")
        t = self.sb.t[self.nome]
        achados = [r for r in t if all(f(r) for f in self.filtros)]
        if self.acao[0] == "insert":
            t.append(dict(self.acao[1]))
        elif self.acao[0] == "update":
            for r in achados:
                r.update(self.acao[1])
        elif self.acao[0] == "delete":
            for r in achados:
                for (filha, col), mae in FKS.items():
                    if mae == self.nome and any(f.get(col) == r["id"] for f in self.sb.t[filha] if f not in achados):
                        raise Erro("23503")
            self.sb.t[self.nome] = [r for r in t if r not in achados]
        if self.ord:
            achados = sorted(achados, key=lambda r: str(r.get(self.ord[0])), reverse=self.ord[1])
        if self.faixa:
            achados = achados[slice(*self.faixa)]
        return type("R", (), {"data": [dict(r) for r in achados]})


class Banco:
    def __init__(self):
        self.t, self.ausentes, self.quebradas, self.arquivos = {n: [] for n in TABELAS}, set(), set(), set()
        self.storage = self

    def table(self, nome): return Consulta(self, nome)
    def from_(self, _bucket): return self
    def list(self, pasta, opcoes=None):
        achou = [{"name": a.split("/", 1)[1], "id": a} for a in sorted(self.arquivos) if a.startswith(pasta + "/")]
        return achou[:(opcoes or {}).get("limit", 100)]
    def remove(self, caminhos): self.arquivos -= set(caminhos)


def cenario():
    """"eu" treina e também é coach de "outro"."""
    b = Banco()
    b.t.update(
        perfis=[{"id": "eu"}, {"id": "outro"}],
        exercicios=[{"id": "global", "owner_id": "eu", "created_by": "eu", "is_global": True},
                    {"id": "meu", "owner_id": "eu", "created_by": "eu", "is_global": False},
                    {"id": "emprestado", "owner_id": "eu", "created_by": "eu", "is_global": False},
                    {"id": "dele", "owner_id": "outro", "created_by": "outro", "is_global": False}],
        treinos=[{"id": "t1", "usuario_id": "eu", "created_by": "eu"},
                 {"id": "t2", "usuario_id": "outro", "created_by": "eu", "assigned_by_personal_id": "eu"}],
        treinos_exercicios=[{"id": "te1", "treino_id": "t1", "exercicio_id": "meu"},
                            {"id": "te2", "treino_id": "t2", "exercicio_id": "emprestado"}],
        treino_sessoes=[{"id": f"s{i}", "usuario_id": "eu", "treino_id": "t1"} for i in range(1205)]
        + [{"id": "so", "usuario_id": "outro", "treino_id": "t2"}],
        treino_sessao_exercicios=[{"id": f"i{i}", "sessao_id": f"s{i}", "exercicio_id": "meu"} for i in range(1205)]
        + [{"id": "io", "sessao_id": "so", "exercicio_id": "emprestado"}],
        treino_sessao_series=[{"id": f"x{i}", "treino_sessao_exercicio_id": f"i{i}"} for i in range(1205)]
        + [{"id": "xo", "treino_sessao_exercicio_id": "io"}],
        checkins=[{"id": "c1", "usuario_id": "eu"}, {"id": "c2", "usuario_id": "outro"}],
        notification_state=[{"usuario_id": "eu"}], password_resets=[{"user_id": "eu", "token": "x"}],
        personal_notes=[{"id": "n1", "personal_id": "eu", "student_id": "outro"}],
        personal_student_links=[{"id": "l1", "personal_id": "eu", "student_id": "outro"}],
        push_subscriptions=[{"id": 1, "usuario_id": "eu"}, {"id": 2, "usuario_id": "outro"}],
        fotos_progresso=[{"id": i, "usuario_id": "eu", "caminho": f"eu/{i}.jpg"} for i in range(130)],
        desafios=[{"id": "d1", "criado_por": "eu"}, {"id": "d2", "criado_por": "eu"}],
        desafio_participantes=[{"desafio_id": "d1", "usuario_id": "eu"}, {"desafio_id": "d1", "usuario_id": "outro"},
                               {"desafio_id": "d2", "usuario_id": "eu"}])
    b.arquivos = {f"eu/{i}.jpg" for i in range(130)} | {"eu/orfa.jpg", "outro/1.jpg"}
    return b


def onde_aparece(b, uid):
    return [(n, r) for n, rows in b.t.items() for r in rows if uid in r.values()]


class ApagarDados(unittest.TestCase):
    def test_apaga_tudo_da_pessoa_e_preserva_os_outros(self):
        b = cenario()
        conta.apagar_dados(b, "eu")
        self.assertEqual(onde_aparece(b, "eu"), [])
        self.assertEqual(b.arquivos, {"outro/1.jpg"})
        self.assertEqual([t["id"] for t in b.t["treinos"]], ["t2"])
        self.assertEqual([t["id"] for t in b.t["treinos_exercicios"]], ["te2"])
        self.assertEqual([s["id"] for s in b.t["treino_sessao_series"]], ["xo"])
        self.assertEqual({e["id"] for e in b.t["exercicios"]}, {"global", "emprestado", "dele"})
        self.assertEqual([d["id"] for d in b.t["desafios"]], ["d1"])
        self.assertEqual(len(b.t["checkins"]), 1)
        self.assertEqual(len(b.t["push_subscriptions"]), 1)
        conta.apagar_dados(b, "eu")  # rodar de novo não pode dar erro

    def test_funciona_sem_as_tabelas_opcionais(self):
        b = cenario()
        b.ausentes = {"push_subscriptions", "fotos_progresso", "desafios", "desafio_participantes"}
        conta.apagar_dados(b, "eu")
        self.assertFalse([1 for n, _ in onde_aparece(b, "eu") if n not in b.ausentes])

    def test_erro_de_verdade_nao_e_escondido(self):
        b = cenario()
        b.quebradas = {"push_subscriptions"}
        with self.assertRaises(Erro):
            conta.apagar_dados(b, "eu")


class Paginas(unittest.TestCase):
    def setUp(self):
        self.b, self.login_apagado, self.admin = cenario(), [], False
        conta.bp._got_registered_once = desafios.bp._got_registered_once = False
        app = self.app = Flask("teste")
        app.secret_key = "teste"
        nomes = "apagar_conta conta_apagada privacidade desafios desafio desafio_entrar".split()
        app.jinja_loader = DictLoader({n + ".html": n for n in nomes})
        app.add_url_rule("/login", "login", lambda: "login")
        livre = lambda *a, **k: (True, 0)  # noqa: E731
        conta.init(app, get_service_client=lambda: self.b, login=None, admin_headers=None, supabase_url="",
                   is_admin=lambda: self.admin, rate_limit=livre, ao_apagar=lambda uid: None)
        desafios.init(app, lambda: self.b, livre)
        for nome, f in (("_senha_confere", lambda uid, s: s == "certa"), ("_apagar_login", self.login_apagado.append)):
            self.addCleanup(setattr, conta, nome, getattr(conta, nome))
            setattr(conta, nome, f)
        self.c = app.test_client()

    def entrar(self, uid, nome="Ana"):
        with self.c.session_transaction() as s:
            s["usuario_id"], s["nome"] = uid, nome

    def apagar(self, **f):
        return self.c.post("/apagar-conta", data={"senha": "certa", "confirmar": "apagar", **f})

    def test_so_apaga_com_senha_e_confirmacao(self):
        self.entrar("eu")
        self.assertEqual(self.apagar(senha="errada").status_code, 400)
        self.assertEqual(self.apagar(confirmar="sim").status_code, 400)
        self.admin = True
        self.assertEqual(self.apagar().status_code, 302)
        self.assertEqual((self.login_apagado, len(self.b.t["perfis"])), ([], 2))
        self.admin = False
        self.assertEqual(self.apagar().status_code, 200)
        self.assertEqual(self.login_apagado, ["eu"])
        with self.c.session_transaction() as s:
            self.assertNotIn("usuario_id", s)

    def test_falha_no_meio_mantem_login_para_tentar_de_novo(self):
        self.entrar("eu")
        self.b.quebradas = {"checkins"}
        self.assertEqual(self.apagar().status_code, 500)
        self.assertEqual(self.login_apagado, [])
        self.b.quebradas = set()
        self.assertEqual(self.apagar().status_code, 200)
        self.assertEqual(self.login_apagado, ["eu"])

    def test_sem_login(self):
        self.assertEqual(self.c.get("/apagar-conta").status_code, 200)
        self.assertEqual(self.c.get("/privacidade").status_code, 200)
        self.assertEqual(self.apagar().status_code, 302)
        self.assertEqual(self.c.get("/desafios").status_code, 302)

    def test_assetlinks(self):
        url = "/.well-known/assetlinks.json"
        self.assertEqual(self.c.get(url).status_code, 404)
        os.environ.update(ANDROID_PACKAGE="com.x", ANDROID_CERT_SHA256="AA, BB")
        self.addCleanup(lambda: [os.environ.pop(k) for k in ("ANDROID_PACKAGE", "ANDROID_CERT_SHA256")])
        self.assertEqual(self.c.get(url).json[0]["target"]["sha256_cert_fingerprints"], ["AA", "BB"])

    def test_desafio_do_comeco_ao_fim(self):
        self.b.t["desafios"], self.b.t["desafio_participantes"] = [], []
        self.entrar("eu")
        pagina = self.c.post("/desafios/criar", data={"nome": "Verão", "dias": "30", "apelido": "Ana"}).location
        codigo = self.b.t["desafios"][0]["codigo"]
        self.assertEqual(self.c.get(pagina).status_code, 200)
        self.entrar("outro", "Beto")
        self.assertEqual(self.c.get(pagina).status_code, 404)            # de fora não vê
        self.assertEqual(self.c.post(pagina + "/sair").status_code, 404)
        self.c.get("/desafios/entrar?codigo=" + codigo)                  # abrir o link não inscreve
        self.assertEqual(len(self.b.t["desafio_participantes"]), 1)
        self.c.post("/desafios/entrar", data={"codigo": codigo.lower()})
        self.c.post("/desafios/entrar", data={"codigo": codigo})         # repetir não duplica
        self.assertEqual([p["apelido"] for p in self.b.t["desafio_participantes"]], ["Ana", "Beto"])
        self.c.post(pagina + "/sair")
        self.assertEqual(len(self.b.t["desafios"]), 1)
        self.entrar("eu")
        self.c.post(pagina + "/sair")
        self.assertEqual(self.b.t["desafios"], [])                       # último a sair apaga o desafio

    def test_desafios_sem_as_tabelas(self):
        self.b.ausentes = {"desafios", "desafio_participantes"}
        self.entrar("eu")
        self.assertEqual(self.c.get("/desafios").status_code, 503)


class Ranking(unittest.TestCase):
    def test_conta_dias_no_horario_de_brasilia(self):
        s = [{"usuario_id": "a", "finalizado_em": x} for x in (
            "2026-12-01T02:59:00+00:00",   # ainda 30/11 no Brasil: fora
            "2026-12-01T03:00:00+00:00", "2026-12-01T22:00:00Z",  # mesmo dia: conta 1
            "2026-12-08T02:59:00+00:00",   # 07/12 no Brasil: dentro
            "2026-12-08T03:00:00+00:00")]  # 08/12: fora
        self.assertEqual(desafios.contar_dias(s, date(2026, 12, 1), date(2026, 12, 7)), {"a": 2})

    def test_empate_divide_posicao(self):
        p = [{"usuario_id": u, "apelido": u} for u in "abc"]
        r = desafios.montar_ranking(p, {"a": 1, "b": 3, "c": 3}, "a")
        self.assertEqual([(x["apelido"], x["pos"], x["eu"]) for x in r], [("b", 1, False), ("c", 1, False), ("a", 3, True)])


if __name__ == "__main__":
    unittest.main()
