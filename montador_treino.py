"""Monta os treinos do "Treino IA".

Quem manda nas regras é este arquivo, não a IA:
- a divisão da semana e os músculos de cada dia;
- o que dá para fazer em casa, com halteres ou sem nada;
- os exercícios que pioram cada dor.
A IA só escolhe entre as opções que já passaram por essas regras. Assim ela não consegue
passar um aparelho de academia para quem treina em casa, e se ela estiver fora do ar o
treino sai do mesmo jeito (preencher com escolhas=None).
"""
from __future__ import annotations

import random
import re

from variacoes import normalizar

# nome normalizado -> (tipo, onde dá para fazer, dores que ele piora, ordem de preferência)
# onde: a = academia, h = em casa com halteres, c = em casa sem nada
_EX = {
    "supino reto": ("peito_base", "a", "ombro punho", 1),
    "supino reto halter": ("peito_base", "ah", "", 2),
    "supino inclinado": ("peito_base", "a", "ombro punho", 3),
    "supino inclinado halter": ("peito_base", "ah", "ombro", 2),
    "supino declinado": ("peito_base", "a", "ombro punho", 5),
    "crucifixo": ("peito_iso", "ah", "ombro", 2),
    "crucifixo inclinado": ("peito_iso", "ah", "ombro", 3),
    "crossover": ("peito_iso", "a", "", 1),
    "puxada frontal": ("costas_vert", "a", "", 1),
    "puxada nuca": ("costas_vert", "a", "ombro cervical", 9),
    "pull over": ("costas_iso", "ah", "ombro", 3),
    "remada baixa": ("costas_hor", "a", "", 1),
    "puxada baixa barra": ("costas_hor", "a", "", 4),
    "remada curvada": ("costas_hor", "ah", "lombar", 2),
    "remada unilateral": ("costas_hor", "ah", "", 2),
    "ombro maquina": ("ombro_base", "a", "ombro", 1),
    "elevacao frontal": ("ombro_base", "ah", "ombro", 4),
    "elevacao lateral": ("ombro_lat", "ah", "", 1),
    "crucifixo invertido": ("ombro_post", "ah", "lombar", 1),
    "encolhimento": ("trapezio", "ah", "cervical", 1),
    "rosca direta": ("biceps", "a", "punho", 1),
    "rosca alternada": ("biceps", "ah", "", 2),
    "rosca martelo": ("biceps", "ah", "", 2),
    "rosca scott": ("biceps", "a", "punho", 3),
    "rosca concentrada": ("biceps", "ah", "", 4),
    "rosca no banco inclinada": ("biceps", "a", "ombro", 4),
    "rosca inversa": ("biceps", "a", "punho", 6),
    "triceps corda": ("triceps", "a", "", 1),
    "triceps testa": ("triceps", "ah", "punho", 2),
    "triceps banco": ("triceps", "ahc", "ombro punho", 3),
    "triceps corda na polia de costas": ("triceps", "a", "ombro", 4),
    "triceps unilateral na polia": ("triceps", "a", "", 4),
    "agachamento": ("quad_base", "ah", "joelho lombar cervical quadril", 1),
    "agachamento maquina": ("quad_base", "a", "joelho", 2),
    "leg press": ("quad_base", "a", "quadril", 1),
    "agachamento sumo": ("quad_base", "ah", "joelho quadril lombar", 4),
    "bulgaro": ("quad_base", "ahc", "joelho quadril", 4),
    "passada": ("quad_base", "ahc", "joelho quadril", 5),
    "cadeira extensora": ("quad_iso", "a", "joelho", 1),
    "stiff": ("posterior", "ah", "lombar", 1),
    "mesa flexora": ("posterior", "a", "", 1),
    "elevacao quadril": ("gluteo", "ah", "", 1),
    "gluteo maquina": ("gluteo", "a", "", 2),
    "cadeira abdutora": ("gluteo_lat", "a", "", 1),
    "abdutora cross": ("gluteo_lat", "a", "", 4),
    "abducao de quadril no cabo": ("gluteo_lat", "a", "", 4),
    "panturrilha em pe": ("panturrilha", "ah", "", 1),
    "panturrilha": ("panturrilha", "a", "", 2),
    "panturrilha leg press": ("panturrilha", "a", "", 3),
    "prancha": ("abdomen", "ahc", "ombro", 1),
    "abdominal supra": ("abdomen", "ahc", "cervical lombar", 1),
    "elevacao pernas": ("abdomen", "ahc", "lombar quadril", 2),
    # peso do corpo e clássicos que faltavam (tools/sql/2026-12-exercicios-novos.sql)
    "flexao de braco": ("peito_base", "ahc", "ombro punho", 3),
    "flexao inclinada": ("peito_base", "hc", "punho", 3),
    "flexao de joelhos": ("peito_base", "hc", "punho", 4),
    "flexao diamante": ("triceps", "hc", "ombro punho", 4),
    "flexao pike": ("ombro_base", "hc", "ombro punho cervical", 4),
    "triceps frances": ("triceps", "ah", "ombro", 3),
    "triceps coice": ("triceps", "ah", "lombar", 4),
    "barra fixa": ("costas_vert", "a", "ombro", 5),
    "barra fixa supinada": ("costas_vert", "a", "ombro punho", 5),
    "remada invertida": ("costas_hor", "a", "", 5),
    "super homem": ("costas_iso", "hc", "lombar cervical", 3),
    "remada alta": ("ombro_lat", "a", "ombro punho", 5),
    "levantamento terra": ("posterior", "a", "lombar joelho quadril", 4),
    "agachamento sem peso": ("quad_base", "c", "joelho quadril", 1),
    "agachamento goblet": ("quad_base", "ah", "joelho quadril", 3),
    "cadeira na parede": ("quad_iso", "hc", "joelho", 2),
    "subida no banco": ("quad_base", "ahc", "joelho", 5),
    "panturrilha sem peso": ("panturrilha", "c", "", 1),
    "ponte de gluteo": ("gluteo", "hc", "", 2),
    "coice de gluteo": ("gluteo", "hc", "joelho punho", 3),
    "prancha lateral": ("abdomen", "ahc", "ombro", 3),
    "abdominal bicicleta": ("abdomen", "ahc", "cervical lombar quadril", 3),
    "inseto morto": ("abdomen", "ahc", "", 2),
    "escalador": ("abdomen", "hc", "ombro punho quadril", 4),
    "elevacao de joelhos na barra": ("abdomen", "a", "ombro", 4),
    "polichinelo": ("cardio", "hc", "joelho ombro", 1),
}
# nestes a "repetição" é segundo parado
SEGUNDOS = {"prancha", "prancha lateral", "cadeira na parede"}
# exercício novo cadastrado pelo admin, ainda fora da lista acima: só academia e sem dor marcada
_TIPO_DO_GRUPO = {"peito": "peito_iso", "costas": "costas_iso", "ombro": "ombro_lat", "biceps": "biceps",
                  "triceps": "triceps", "perna": "quad_iso", "gluteo": "gluteo", "panturrilha": "panturrilha",
                  "abdomen": "abdomen", "trapezio": "trapezio"}

# quando não sobra opção de um tipo (por dor ou equipamento), tenta estes
_TROCA = {
    "peito_base": ["peito_iso"], "peito_iso": ["peito_base"],
    "costas_vert": ["costas_hor", "costas_iso"], "costas_hor": ["costas_vert", "costas_iso"],
    "costas_iso": ["costas_hor", "costas_vert"],
    "ombro_base": ["ombro_lat", "ombro_post"], "ombro_lat": ["ombro_post", "ombro_base"],
    "ombro_post": ["ombro_lat", "costas_hor"], "trapezio": ["ombro_post"],
    "quad_base": ["quad_iso", "gluteo"], "quad_iso": ["quad_base", "gluteo"],
    "posterior": ["gluteo", "gluteo_lat"], "gluteo": ["gluteo_lat", "posterior"],
    "gluteo_lat": ["gluteo", "panturrilha"],
}

# para completar um treino que ficou curto
_COMPLETAR = ("abdomen panturrilha gluteo triceps biceps ombro_lat costas_hor quad_iso peito_iso posterior "
              "gluteo_lat quad_base ombro_post costas_vert peito_base abdomen gluteo quad_base").split()

# cada dia: nome e a ordem dos tipos (com pouco tempo, ficam só os primeiros)
_DIAS = {
    "full1": ("Corpo todo A", "quad_base peito_base costas_vert posterior ombro_lat abdomen biceps triceps"),
    "full2": ("Corpo todo B", "posterior costas_hor peito_base quad_base ombro_base triceps panturrilha biceps"),
    "full3": ("Corpo todo C", "quad_base costas_vert peito_iso gluteo ombro_lat biceps triceps abdomen"),
    "empurrar": ("Peito, ombro e tríceps", "peito_base ombro_base triceps peito_base ombro_lat peito_iso triceps peito_iso"),
    "puxar": ("Costas e bíceps", "costas_vert costas_hor biceps costas_hor ombro_post biceps trapezio costas_iso"),
    "pernas": ("Pernas", "quad_base posterior quad_iso panturrilha quad_base gluteo posterior abdomen"),
    "superior": ("Superior", "peito_base costas_hor ombro_base costas_vert biceps triceps ombro_lat peito_iso"),
    "inferior": ("Inferior", "quad_base posterior gluteo panturrilha quad_iso abdomen gluteo_lat quad_base"),
    "peito": ("Peito", "peito_base peito_base peito_iso peito_base peito_iso abdomen abdomen peito_base"),
    "costas": ("Costas", "costas_vert costas_hor costas_hor costas_iso ombro_post trapezio costas_hor abdomen"),
    "ombros": ("Ombros e abdômen", "ombro_base ombro_lat ombro_post abdomen trapezio ombro_base abdomen abdomen"),
    "bracos": ("Bíceps e tríceps", "biceps triceps biceps triceps biceps triceps biceps triceps"),
}
_DIVISOES = {
    "full": ["full1", "full2", "full3"],
    "superior_inferior": ["superior", "inferior"],
    "ppl": ["empurrar", "puxar", "pernas"],
    "um_grupo": ["peito", "costas", "pernas", "ombros", "bracos"],
}
DIVISOES = {"auto": "Escolher por mim", "full": "Corpo todo", "superior_inferior": "Superior e inferior",
            "ppl": "Empurrar, puxar, pernas", "um_grupo": "Um grupo por dia"}
MUSCULOS = {
    "peito": ("Peito", "peito_base peito_iso peito_base peito_iso"),
    "costas": ("Costas", "costas_vert costas_hor costas_hor costas_iso"),
    "ombro": ("Ombros", "ombro_base ombro_lat ombro_post ombro_lat"),
    "biceps": ("Bíceps", "biceps biceps biceps biceps"),
    "triceps": ("Tríceps", "triceps triceps triceps triceps"),
    "perna": ("Pernas", "quad_base posterior quad_iso panturrilha quad_base"),
    "gluteo": ("Glúteos", "gluteo quad_base gluteo_lat posterior gluteo"),
    "abdomen": ("Abdômen", "abdomen abdomen abdomen"),
}
DORES = {"joelho": "Joelho", "lombar": "Lombar", "ombro": "Ombro", "punho": "Punho", "quadril": "Quadril",
         "cervical": "Pescoço"}
OBJETIVOS = {"massa": "Ganhar massa", "emagrecer": "Emagrecer", "forca": "Ficar mais forte", "saude": "Saúde"}
NIVEIS = {"iniciante": "Iniciante", "intermediario": "Intermediário", "avancado": "Avançado"}
LOCAIS = {"academia": "Academia", "halteres": "Casa com halteres", "corpo": "Casa sem equipamento"}
TEMPOS = {"30": "30 min", "45": "45 min", "60": "1 hora", "75": "Mais de 1 hora"}

# objetivo -> faixa de repetições dos exercícios grandes e dos menores
REPS = {"massa": ((8, 12), (10, 15)), "emagrecer": ((10, 15), (12, 20)),
        "forca": ((4, 6), (8, 12)), "saude": ((10, 12), (12, 15))}
_GRANDES = {"peito_base", "costas_vert", "costas_hor", "ombro_base", "quad_base", "posterior"}

_PALAVRAS_MUSCULO = {
    "peito": "peito|peitoral", "costas": "costas|dorsal", "ombro": "ombros?|deltoides?", "biceps": "biceps|bracos?",
    "triceps": "triceps|bracos?", "perna": "pernas?|coxas?|quadriceps", "gluteo": "gluteos?|bumbum|bunda",
    "abdomen": "abdomen|abdominal|abdominais|barriga|core"}
_PALAVRAS_DOR = {"joelho": "joelhos?", "lombar": "lombar|coluna", "ombro": "ombros?", "punho": "punhos?",
                 "quadril": "quadril", "cervical": "cervical|pescoco"}
_DOI_ANTES = r"(?:dor|dores|doi|doem|doendo|lesao|lesionei|machuquei|operei|cirurgia|problemas?)"
_DOI_DEPOIS = r"(?:doi|doem|doendo|machucad[oa]|lesionad[oa]|ruim)"


def _um_de(valor, opcoes, padrao):
    return valor if isinstance(valor, str) and valor in opcoes else padrao


def _inteiro(valor, minimo, maximo, padrao):
    try:
        return max(minimo, min(maximo, int(valor)))
    except (TypeError, ValueError, OverflowError):
        return padrao


def ler_pedido(d: dict) -> dict:
    """Limpa o que veio da tela e completa com o que der para entender do texto livre."""
    def lista(nome, opcoes):
        v = d.get(nome)
        return [x for x in opcoes if x in v] if isinstance(v, list) else []

    p = {
        "objetivo": _um_de(d.get("objetivo"), OBJETIVOS, "massa"),
        "nivel": _um_de(d.get("nivel"), NIVEIS, "iniciante"),
        "local": _um_de(d.get("local"), LOCAIS, "academia"),
        "divisao": _um_de(d.get("divisao"), DIVISOES, "auto"),
        "quantidade": _inteiro(d.get("quantidade"), 1, 6, 3),
        "tempo": _inteiro(d.get("tempo"), 20, 120, 60),
        "dores": lista("dores", DORES),
        "foco": lista("foco", MUSCULOS),
        "novos": bool(d.get("novos")),
        "texto": re.sub(r"\s+", " ", str(d.get("texto") or "")).strip()[:500],
    }
    t = normalizar(p["texto"])
    if not t:
        return p
    for dor, palavras in _PALAVRAS_DOR.items():
        if dor not in p["dores"] and re.search(
                rf"\b(?<!sem ){_DOI_ANTES}(?: \w+){{0,4}} (?:{palavras})\b"
                rf"|\b(?:{palavras})(?: \w+){{0,2}} {_DOI_DEPOIS}\b", t):
            p["dores"].append(dor)
    if "hernia" in t and "lombar" not in p["dores"]:
        p["dores"].append("lombar")
    if not p["foco"]:
        for musculo, palavras in _PALAVRAS_MUSCULO.items():
            if musculo in p["dores"]:
                continue
            for m in re.finditer(rf"\b(?:{palavras})\b", t):
                antes = " ".join(t[:m.start()].split()[-4:])  # "não quero treinar perna", "dor no peito"
                if not re.search(rf"\b(nao|sem|menos|evit\w+|odeio|exceto|{_DOI_ANTES})\b", antes):
                    p["foco"].append(musculo)
                    break
    if p["local"] == "academia" and "academia" not in t:
        if re.search(r"\b(so|apenas|somente|tenho)\b.{0,20}\bhalter|\bcasa\b.*\bhalter|\bhalter.*\bcasa\b", t):
            p["local"] = "halteres"
        elif re.search(r"\b(sem (equipamentos?|aparelhos?)|peso do corpo|peso corporal|em casa)\b", t):
            p["local"] = "corpo"
    return p


def catalogo(exercicios: list[dict], local: str, dores: list[str]) -> dict[str, dict]:
    """Só o que a pessoa pode fazer: id -> {id, nome, grupo, tipo, ordem}."""
    letra = {"academia": "a", "halteres": "h", "corpo": "c"}[local]
    out = {}
    for e in exercicios:
        tipo, onde, piora, ordem = _EX.get(normalizar(e.get("nome"))) or (
            _TIPO_DO_GRUPO.get(normalizar(e.get("grupo"))), "a", "", 7)
        if not tipo or letra not in onde or set(piora.split()) & set(dores):
            continue
        out[e["id"]] = {"id": e["id"], "nome": e["nome"], "grupo": e.get("grupo") or "", "tipo": tipo, "ordem": ordem}
    return out


def _dias_da_semana(p: dict) -> list[str]:
    n = p["quantidade"]
    if p["local"] == "corpo":  # sem peso não há exercício que chegue para um dia só de costas ou só de peito
        return [_DIVISOES["full"][i % 3] for i in range(n)]
    if p["divisao"] != "auto":
        base = _DIVISOES[p["divisao"]]
        return [base[i % len(base)] for i in range(n)]
    if n <= 2 or (n == 3 and p["nivel"] == "iniciante"):
        return _DIVISOES["full"][:n]
    return {3: ["empurrar", "puxar", "pernas"],
            4: ["superior", "inferior"] * 2,
            5: ["empurrar", "puxar", "pernas", "superior", "inferior"],
            6: ["empurrar", "puxar", "pernas"] * 2}[n]


def _intercalar(musculos: list[str]) -> list[str]:
    filas = [MUSCULOS[m][1].split() for m in musculos]
    return [f[i] for i in range(max(map(len, filas))) for f in filas if i < len(f)]


def montar_vagas(p: dict, cat: dict[str, dict]) -> list[dict]:
    """Os treinos ainda sem exercício: cada vaga tem o tipo e as opções permitidas."""
    total = 4 if p["tempo"] <= 30 else 5 if p["tempo"] <= 45 else 6 if p["tempo"] <= 60 else 8
    if p["nivel"] == "iniciante":
        total = min(total, 7)

    if p["quantidade"] == 1 and p["foco"] and p["divisao"] == "auto":  # "treino de peito e tríceps"
        nomes = [MUSCULOS[m][0] for m in p["foco"]]
        nome = nomes[0] if len(nomes) == 1 else ", ".join(nomes[:-1]) + " e " + nomes[-1].lower()
        brutos = [(nome, _intercalar(p["foco"]))]
    else:
        brutos = []
        for dia in _dias_da_semana(p):
            nome, tipos = _DIAS[dia]
            tipos = tipos.split()
            for m in p["foco"]:  # foco: mais um exercício do músculo nos dias em que ele já aparece
                do_foco = [t for t in MUSCULOS[m][1].split() if t in tipos]
                if do_foco:
                    tipos.insert(min(3, len(tipos)), do_foco[0])
            if p["objetivo"] == "emagrecer" and any(c["tipo"] == "cardio" for c in cat.values()):
                tipos.insert(3, "cardio")
            brutos.append((nome, tipos))

    por_tipo = {}
    for c in sorted(cat.values(), key=lambda c: (c["ordem"], c["nome"])):
        por_tipo.setdefault(c["tipo"], []).append(c["id"])
    treinos = []
    for nome, tipos in brutos:
        vagas, usadas = [], {}
        for k, tipo in enumerate(tipos + _COMPLETAR):
            if len(vagas) >= (total if k < len(tipos) else min(total, 5)):
                break
            # o próprio tipo, ou um parecido, que ainda tenha exercício sobrando neste dia
            for t in [tipo] + _TROCA.get(tipo, []):
                if usadas.get(t, 0) < len(por_tipo.get(t, [])):
                    usadas[t] = usadas.get(t, 0) + 1
                    vagas.append({"tipo": t, "opcoes": por_tipo[t]})
                    break
        if vagas:
            treinos.append({"nome": nome, "vagas": vagas})
    total_de, cont = {}, {}
    for t in treinos:
        total_de[t["nome"]] = total_de.get(t["nome"], 0) + 1
    for i, t in enumerate(treinos):
        base = t["nome"]
        cont[base] = cont.get(base, 0) + 1
        rotulo = f"{base} {cont[base]}" if total_de[base] > 1 else base
        t["nome"] = rotulo if base.startswith("Corpo todo") or len(treinos) == 1 else f"{'ABCDEF'[i]} · {rotulo}"
    return treinos


def _series_reps(p: dict, tipo: str, nome: str, escolha: dict) -> tuple[int, int]:
    lo_s, hi_s = {"iniciante": (2, 3), "intermediario": (3, 4), "avancado": (3, 5)}[p["nivel"]]
    grande = tipo in _GRANDES and normalizar(nome) != "elevacao frontal"
    if normalizar(nome) in SEGUNDOS:
        lo, hi = (20, 40) if p["nivel"] == "iniciante" else (30, 60)
    else:
        lo, hi = REPS[p["objetivo"]][0 if grande else 1]
        if p["nivel"] == "iniciante" and p["objetivo"] == "forca":
            lo, hi = (6, 8) if grande else (10, 12)  # iniciante não começa com carga máxima
    return (_inteiro(escolha.get("series"), lo_s, hi_s, hi_s if grande else lo_s),
            _inteiro(escolha.get("reps"), lo, hi, (lo + hi) // 2))


def _para_trocar(tipo: str, cat: dict[str, dict]) -> list[str]:
    """Opções do botão "Trocar": primeiro as do mesmo tipo, depois as parecidas."""
    tipos = [tipo] + _TROCA.get(tipo, [])
    return [c["id"] for c in sorted((c for c in cat.values() if c["tipo"] in tipos),
                                    key=lambda c: (tipos.index(c["tipo"]), c["ordem"], c["nome"]))]


def preencher(p: dict, vagas: list[dict], cat: dict[str, dict], escolhas=None, evitar=(), semente=None) -> list[dict]:
    """Coloca um exercício em cada vaga. `escolhas[i][j]` é o que a IA pediu ({id, series, reps});
    escolha que falta, repetida ou fora das opções é trocada pela melhor opção das regras."""
    sorte = random.Random(semente)
    na_semana, out = {}, []
    for i, treino in enumerate(vagas):
        no_dia, itens = set(), []
        for j, vaga in enumerate(treino["vagas"]):
            try:
                esc = escolhas[i][j] or {}
            except (TypeError, IndexError, KeyError):
                esc = {}
            ex_id = esc.get("id")
            if ex_id not in vaga["opcoes"] or ex_id in no_dia:
                esc = {}
                livres = [o for o in vaga["opcoes"] if o not in no_dia]
                if not livres:
                    continue
                ex_id = min(livres, key=lambda o: (
                    na_semana.get(o, 0) * 4 + (3 if o in evitar else 0) + cat[o]["ordem"]
                    + (sorte.random() * 2.5 if semente is not None else 0)))
            no_dia.add(ex_id)
            na_semana[ex_id] = na_semana.get(ex_id, 0) + 1
            nome = cat[ex_id]["nome"]
            series, reps = _series_reps(p, vaga["tipo"], nome, esc)
            itens.append({"id": ex_id, "series": series, "reps": reps,
                          "nota": "Segundos parado, não repetições" if normalizar(nome) in SEGUNDOS else "",
                          "opcoes": _para_trocar(vaga["tipo"], cat)})
        if itens:
            out.append({"nome": treino["nome"], "exercicios": itens})
    return out


# ---------------- exercícios que a IA cria ----------------
_TIPO_CRIADO = {**_TIPO_DO_GRUPO, "ombro": "ombro_lat", "perna": "quad_base", "peito": "peito_base", "costas": "costas_hor"}
GRUPOS_CRIADOS = ["Peito", "Costas", "Ombro", "Bíceps", "Tríceps", "Perna", "Glúteo", "Panturrilha", "Abdômen"]
MAX_CRIADOS = 2
_APARELHO = r"\b(maquinas?|polias?|cabos?|crossover|cross|smith|leg press|hack|banco scott|cadeira (?:extensora|flexora|abdutora|adutora))\b"
_PESO = r"\b(halter(?:es)?|barras?|anilhas?|kettlebells?|landmine)\b"
# não contam na comparação: "agachamento com halteres" é o agachamento que o app já tem
_LIGACAO = set("de do da no na em com e a o para ao os as um uma halter halteres barra maquina polia cabo alta banco solo "
               "chao livre simples tradicional peso corpo corporal bracos braco".split())
# outros nomes de exercícios que o app já tem
_APELIDOS = ("gluteo quatro apoios", "extensao quadril quatro apoios", "coice", "elevacao quadril", "elevacao pelvica",
             "ponte gluteos", "hip thrust", "afundo", "avanco", "lunge", "agachamento bulgaro", "agachamento parede",
             "wall sit", "cadeira imaginaria", "mountain climber", "dead bug", "jumping jack", "superman", "pull up",
             "chin up", "push up", "flexao fechada", "flexao apoio", "abdominal reto", "abdominal tradicional",
             "elevacao panturrilha", "extensao triceps", "triceps pulley", "triceps mergulho", "mergulho triceps",
             "step up", "terra", "romeno", "levantamento romeno", "levantamento terra romeno", "voador",
             "levantamento lateral", "pullover", "leg curl", "leg curl sentado", "agachamento isometrico parede", "extensora", "flexora", "adutora", "abdutora", "levantamento frontal", "elevacao pernas", "rosca biceps", "biceps")


def _palavras(nome: str) -> frozenset:
    return frozenset(x.rstrip("s") for x in normalizar(nome).split() if x not in _LIGACAO)


def limpar_criados(p: dict, brutos, existentes: list[str], n_treinos: int) -> list[dict]:
    """Confere o que a IA inventou: nome novo de verdade, possível no local, com passo a passo."""
    if p["dores"] or not isinstance(brutos, list):  # com dor, só exercício que já conferi
        return []
    vistos, out, dias = {_palavras(n) for n in [*existentes, *_APELIDOS]}, [], set()
    for b in brutos:
        if not isinstance(b, dict) or len(out) >= MAX_CRIADOS:
            continue
        nome = re.sub(r"\s+", " ", str(b.get("nome") or "").replace("\x00", "")).strip()[:60]
        passos = limpar_passos(b.get("como_fazer"))
        dia = _inteiro(str(b.get("treino") or "").lstrip("t"), 0, 99, 0)
        texto = normalizar(" ".join([nome, *passos]))
        if (not _palavras(nome) or len(nome) < 5 or _palavras(nome) in vistos or len(passos) < 2
                or b.get("grupo") not in GRUPOS_CRIADOS or not 1 <= dia <= n_treinos or dia in dias):
            continue
        if p["local"] != "academia" and re.search(_APARELHO, texto):
            continue
        if p["local"] == "corpo" and re.search(_PESO, texto):
            continue
        vistos.add(_palavras(nome))
        dias.add(dia)
        out.append({"treino": dia - 1, "nome": nome, "grupo": b["grupo"], "como": passos,
                    "series": b.get("series"), "reps": b.get("reps")})
    return out


def limpar_passos(v) -> list[str]:
    v = v if isinstance(v, list) else []
    return [x for x in (re.sub(r"\s+", " ", str(i).replace("\x00", "")).strip()[:200] for i in v[:5]) if x]


def juntar_criados(p: dict, treinos: list[dict], criados: list[dict], cat: dict[str, dict]) -> dict[str, dict]:
    """Põe cada exercício criado no fim do treino dele. Devolve id provisório -> dados para a tela."""
    novos = {}
    for k, c in enumerate(criados):
        if c["treino"] >= len(treinos):
            continue
        i, tipo = f"novo-{k}", _TIPO_CRIADO[normalizar(c["grupo"])]
        series, reps = _series_reps(p, tipo, c["nome"], c)
        treinos[c["treino"]]["exercicios"].append(
            {"id": i, "series": series, "reps": reps, "nota": "", "opcoes": _para_trocar(tipo, cat)})
        novos[i] = {"nome": c["nome"], "grupo": c["grupo"], "foto": "", "novo": True, "como": c["como"]}
    return novos


def avisos(p: dict, treinos: list[dict]) -> list[str]:
    out = []
    if p["dores"]:
        out.append("Tirei exercícios que costumam forçar: " + ", ".join(DORES[d].lower() for d in p["dores"])
                   + ". Se doer, pare. Um médico ou fisioterapeuta pode dizer o que é seguro para você.")
    if p["novos"] and p["dores"]:
        out.append("Com dor marcada, a IA não cria exercícios: uso só os que já conheço.")
    if p["local"] == "halteres":
        out.append("Sem banco em casa? Supino e crucifixo podem ser feitos deitado no chão. "
                   "Onde a animação mostra barra, use os halteres.")
    if p["local"] == "corpo":
        out.append("Faça sem peso o que aparece com peso na animação. "
                   "Para as costas quase não há exercício sem barra ou peso.")
    if p["local"] == "corpo" and p["divisao"] not in ("auto", "full"):
        out.append("Sem equipamento, o melhor é treinar o corpo todo em cada dia, então montei assim.")
    if len(treinos) < p["quantidade"]:
        out.append(f"Com essas escolhas só deu para montar {len(treinos)} treino(s).")
    return out
