"""Backup do banco (todas as tabelas + fotos de progresso) num arquivo .zip no computador.

  .venv\\Scripts\\python.exe tools\\backup_banco.py                        faz o backup (só lê o banco)
  .venv\\Scripts\\python.exe tools\\backup_banco.py --restaurar ARQUIVO    mostra o que voltaria (não grava)
  .venv\\Scripts\\python.exe tools\\backup_banco.py --restaurar ARQUIVO --aplicar   grava de volta

- Ficam guardados os 8 mais recentes, na pasta backups/ (fora do GitHub).
- O arquivo tem dados pessoais dos usuários: não mande para ninguém.
- As SENHAS não entram (o Supabase não deixa copiar). Se o projeto inteiro sumir, os treinos voltam,
  mas cada pessoa teria que criar o login de novo.
- Restaurar só devolve o que falta: não apaga nem sobrescreve o que está no banco hoje.
- Cuidado: restaurar também traria de volta quem apagou a conta depois do backup.
"""
import argparse
import json
import os
import sys
import zipfile
from datetime import datetime

import requests
from dotenv import load_dotenv

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
load_dotenv(os.path.join(ROOT, (os.environ.get("TT_ENV_FILE") or ".env").strip()))
URL = os.environ["SUPABASE_URL"].rstrip("/")
KEY = os.environ["SUPABASE_SERVICE_ROLE_KEY"]
H = {"apikey": KEY, "Authorization": "Bearer " + KEY}
PASTA = os.path.join(ROOT, "backups")
MANTER = 8
NAO_COPIAR = {"password_resets"}  # links de troca de senha: temporários e sensíveis
BUCKET = "progresso"
# ordem para restaurar: primeiro quem os outros usam como referência
ORDEM = ["perfis", "usuarios", "grupos_musculares", "exercicios", "exercise_aliases", "treinos",
         "treinos_exercicios", "treino_sessoes", "treino_sessao_exercicios", "treino_sessao_series",
         "checkins", "desafios", "desafio_participantes", "avisos_preferencias", "avisos_enviados",
         "corpo_perfil"]


def definicoes():
    r = requests.get(URL + "/rest/v1/", headers=H, timeout=60)
    r.raise_for_status()
    return r.json()["definitions"]


def chave(definicao):
    return [c for c, p in definicao["properties"].items() if "<pk/>" in (p.get("description") or "")]


def ler_tabela(nome, pk):
    linhas, total = [], None
    while True:
        r = requests.get(f"{URL}/rest/v1/{nome}", timeout=60,
                         headers={**H, "Prefer": "count=exact", "Range": f"{len(linhas)}-{len(linhas) + 999}"},
                         params={"select": "*", "order": ",".join(pk)} if pk else {"select": "*"})
        if r.status_code == 416:
            break
        r.raise_for_status()
        pag = r.json()
        linhas += pag
        total = int(r.headers["content-range"].split("/")[1])
        if not pag or len(linhas) >= total:
            break
    if total is not None and len(linhas) < total:
        raise RuntimeError(f"{nome}: li {len(linhas)} de {total} linhas")
    return linhas


def fazer():
    os.makedirs(PASTA, exist_ok=True)
    defs = definicoes()
    destino = os.path.join(PASTA, f"backup-{datetime.now():%Y-%m-%d-%H%M%S}.zip")
    parcial = destino + ".parcial"  # só vira .zip se tudo der certo
    contagem = {}
    try:
        with zipfile.ZipFile(parcial, "w", zipfile.ZIP_DEFLATED) as z:
            for nome in sorted(set(defs) - NAO_COPIAR):
                linhas = ler_tabela(nome, chave(defs[nome]))
                z.writestr(f"tabelas/{nome}.json", json.dumps(linhas, ensure_ascii=False))
                contagem[nome] = len(linhas)
                print(f"  {nome:<28}{len(linhas):>6}")
                if nome == "fotos_progresso":
                    for f in linhas:
                        r = requests.get(f"{URL}/storage/v1/object/{BUCKET}/{f['caminho']}", headers=H, timeout=60)
                        r.raise_for_status()
                        z.writestr(f"fotos/{f['caminho']}", r.content)
            z.writestr("resumo.json", json.dumps({"feito_em": datetime.now().isoformat(), "linhas": contagem}))
        with zipfile.ZipFile(parcial) as z:
            if z.testzip():
                raise RuntimeError("o arquivo saiu corrompido")
        os.replace(parcial, destino)
    finally:
        if os.path.exists(parcial):
            os.remove(parcial)
    antigos = sorted(f for f in os.listdir(PASTA) if f.startswith("backup-") and f.endswith(".zip"))[:-MANTER]
    for f in antigos:
        os.remove(os.path.join(PASTA, f))
    print(f"\nBackup pronto: {os.path.relpath(destino, ROOT)} "
          f"({sum(contagem.values())} linhas, {os.path.getsize(destino) / 1024:.0f} KB)")


def restaurar(arquivo, aplicar):
    defs, erros = definicoes(), 0
    with zipfile.ZipFile(arquivo) as z:
        no_zip = [n[len("tabelas/"):-len(".json")] for n in z.namelist() if n.startswith("tabelas/")]
        ordem = [t for t in ORDEM if t in no_zip] + sorted(set(no_zip) - set(ORDEM))
        for nome in ordem:
            if nome not in defs:
                print(f"  {nome:<28} não existe neste banco, pulei")
                continue
            pk = chave(defs[nome])
            if not pk:
                print(f"  {nome:<28} sem chave primária, pulei")
                continue
            tem = {tuple(str(l[c]) for c in pk) for l in ler_tabela(nome, pk)}
            faltam = [l for l in json.loads(z.read(f"tabelas/{nome}.json"))
                      if tuple(str(l[c]) for c in pk) not in tem]
            if nome == "exercicios":  # um exercício unificado aponta para outro, que precisa vir antes
                faltam.sort(key=lambda l: l.get("mesclado_em") is not None)
            print(f"  {nome:<28}{len(faltam):>6} para devolver")
            if not aplicar:
                continue
            for i in range(0, len(faltam), 200):
                r = requests.post(f"{URL}/rest/v1/{nome}", json=faltam[i:i + 200], timeout=60,
                                  params={"on_conflict": ",".join(pk)},
                                  headers={**H, "Prefer": "resolution=ignore-duplicates,return=minimal"})
                if r.status_code >= 400:
                    erros += 1
                    print("     erro:", r.text[:200])
            if nome == "fotos_progresso":
                for l in faltam:
                    r = requests.post(f"{URL}/storage/v1/object/{BUCKET}/{l['caminho']}", timeout=60,
                                      headers={**H, "Content-Type": "image/jpeg"}, data=z.read(f"fotos/{l['caminho']}"))
                    if r.status_code >= 400 and "Duplicate" not in r.text:
                        erros += 1
                        print("     erro na foto:", r.text[:200])
    print("\nNada foi gravado. Para gravar, rode de novo com --aplicar." if not aplicar
          else f"\nTerminou com {erros} erro(s)." if erros else "\nRestauração concluída.")
    return 1 if erros else 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--restaurar", metavar="ARQUIVO")
    ap.add_argument("--aplicar", action="store_true")
    a = ap.parse_args()
    if a.restaurar:
        return restaurar(a.restaurar, a.aplicar)
    if a.aplicar:
        ap.error("--aplicar só vale junto com --restaurar")
    return fazer()


if __name__ == "__main__":
    sys.exit(main())
