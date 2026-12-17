"""Conteúdo do app: instruções dos exercícios e programas prontos.

Instruções: casadas pelo NOME do exercício (sem acento, minúsculo). A regra mais específica ganha
(ex.: "supino inclinado halter" antes de "supino").
Programas: usam nomes que existem na biblioteca global; se algum não existir, é pulado.
"""
import re
import unicodedata


def _norm(s):
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9 ]+", " ", s).strip()


# (palavras que precisam aparecer no nome, músculos, passos, dicas)
_INSTRUCOES = [
    (("panturrilha",), "Panturrilha",
     ["Apoie só a ponta dos pés no degrau ou plataforma.",
      "Desça o calcanhar até alongar bem.",
      "Suba o mais alto que conseguir e segure 1 segundo."],
     ["Amplitude completa vale mais que muito peso.", "Faça devagar: a panturrilha adora embalo."]),
    (("supino", "inclinado"), "Peito (parte de cima), ombro da frente e tríceps",
     ["Banco inclinado entre 30° e 45°; pés firmes no chão.",
      "Desça o peso devagar até a parte de cima do peito.",
      "Empurre para cima e um pouco para trás, sem travar os cotovelos."],
     ["Inclinação alta demais vira exercício de ombro.", "Mantenha as escápulas juntas e o peito aberto."]),
    (("supino", "declinado"), "Peito (parte de baixo) e tríceps",
     ["Prenda bem as pernas no apoio do banco declinado.",
      "Desça a barra até a parte de baixo do peito.",
      "Empurre até quase estender os braços."],
     ["Use alguém para ajudar a tirar e guardar a barra.", "Movimento controlado: nada de quicar no peito."]),
    (("supino",), "Peito, ombro da frente e tríceps",
     ["Deite com os olhos embaixo da barra (ou halteres na linha do peito); pés firmes.",
      "Junte as escápulas, desça o peso controlando até encostar de leve no meio do peito.",
      "Empurre para cima soltando o ar, sem tirar o quadril do banco."],
     ["Cotovelos a uns 45° do corpo protegem o ombro.", "Com carga alta, peça para alguém acompanhar."]),
    (("crucifixo", "invertido"), "Parte de trás do ombro e meio das costas",
     ["Tronco inclinado à frente (ou peito apoiado no banco).",
      "Abra os braços para os lados com cotovelos levemente dobrados.",
      "Volte devagar sem deixar os pesos baterem."],
     ["Use pouco peso: é um músculo pequeno.", "Pense em abrir o peito, não em subir os ombros."]),
    (("crucifixo",), "Peito",
     ["Deite no banco com os halteres acima do peito e cotovelos levemente dobrados.",
      "Abra os braços em arco até sentir alongar o peito.",
      "Feche como se fosse abraçar uma árvore."],
     ["Não desça além da linha do ombro.", "O cotovelo fica no mesmo ângulo do começo ao fim."]),
    (("crossover",), "Peito",
     ["Polias no alto; um passo à frente e tronco levemente inclinado.",
      "Traga as mãos para a frente e para baixo, cruzando na frente do quadril.",
      "Volte devagar até sentir alongar o peito."],
     ["Aperte o peito 1 segundo no final.", "Não deixe os ombros subirem."]),
    (("agachamento", "sumo"), "Glúteos, parte interna da coxa e quadríceps",
     ["Pés bem afastados e pontas viradas para fora.",
      "Desça levando o quadril para trás e os joelhos na direção dos pés.",
      "Suba empurrando o chão e apertando os glúteos."],
     ["Joelhos não podem cair para dentro.", "Tronco mais em pé que no agachamento comum."]),
    (("agachamento",), "Quadríceps, glúteos e posteriores",
     ["Pés na largura dos ombros; barra apoiada no trapézio (não no pescoço).",
      "Desça como se fosse sentar numa cadeira, joelhos seguindo a ponta dos pés.",
      "Suba empurrando o chão, mantendo o peito aberto."],
     ["Calcanhar sempre no chão.", "Desça até onde mantém a coluna reta."]),
    (("bulgaro",), "Quadríceps e glúteos (uma perna por vez)",
     ["Peito do pé de trás apoiado num banco; o da frente a um passo grande.",
      "Desça o joelho de trás em direção ao chão.",
      "Suba empurrando com o calcanhar da perna da frente."],
     ["Tronco levemente inclinado trabalha mais o glúteo.", "Comece sem peso até pegar o equilíbrio."]),
    (("passada",), "Quadríceps e glúteos",
     ["Dê um passo à frente mantendo o tronco reto.",
      "Desça até os dois joelhos ficarem perto de 90°.",
      "Volte empurrando com a perna da frente."],
     ["Joelho da frente não passa muito da ponta do pé.", "Passos curtos demais forçam o joelho."]),
    (("leg", "press"), "Quadríceps e glúteos",
     ["Costas e quadril bem encostados no banco; pés na largura dos ombros.",
      "Destrave e desça até os joelhos ficarem perto de 90°.",
      "Empurre com o pé inteiro, sem travar os joelhos no fim."],
     ["Se o quadril sair do banco, você desceu demais.", "Pés mais altos trabalham mais glúteo."]),
    (("extensora",), "Quadríceps (frente da coxa)",
     ["Ajuste o encosto para o joelho ficar alinhado ao eixo da máquina.",
      "Estenda as pernas até quase travar.",
      "Desça devagar, em uns 2 segundos."],
     ["Segure 1 segundo lá em cima.", "Não jogue o peso com o embalo."]),
    (("flexora",), "Posteriores da coxa",
     ["Deite com o rolo logo acima do calcanhar e joelho fora do banco.",
      "Dobre as pernas trazendo o calcanhar perto do glúteo.",
      "Volte devagar sem deixar o peso bater."],
     ["Quadril colado no banco.", "Pés em ponta (flexionados) ajudam a contrair."]),
    (("stiff",), "Posteriores da coxa e glúteos",
     ["Em pé, barra ou halteres na frente das coxas, joelhos levemente dobrados.",
      "Leve o quadril para trás descendo o peso rente às pernas.",
      "Suba apertando os glúteos, coluna sempre reta."],
     ["Desça até sentir alongar atrás da coxa, não até o chão.", "Coluna arredondada = peso demais."]),
    (("abdutora",), "Glúteo médio (lateral do quadril)",
     ["Sente com as costas apoiadas e as pernas encostadas nas almofadas.",
      "Abra as pernas para fora.",
      "Volte devagar controlando."],
     ["Tronco levemente à frente pega mais glúteo.", "Movimento curto e controlado vale mais que carga."]),
    (("abducao",), "Glúteo médio (lateral do quadril)",
     ["Prenda a tornozeleira no cabo, de lado para a polia.",
      "Leve a perna para o lado, sem girar o quadril.",
      "Volte devagar."],
     ["Segure em algo para ter equilíbrio.", "Ponta do pé para frente, não para cima."]),
    (("elevacao", "quadril"), "Glúteos",
     ["Costas apoiadas num banco, pés no chão e barra sobre o quadril (com proteção).",
      "Suba o quadril até o corpo ficar reto dos ombros aos joelhos.",
      "Aperte o glúteo 1 segundo e desça."],
     ["Queixo para baixo evita arquear a lombar.", "Canelas na vertical no topo do movimento."]),
    (("gluteo", "maquina"), "Glúteos",
     ["Apoie o tronco e encaixe o pé na plataforma.",
      "Empurre a perna para trás e para cima.",
      "Volte devagar."],
     ["Não arqueie a lombar para subir mais.", "Pense em empurrar com o calcanhar."]),
    (("puxada",), "Costas (dorsais) e bíceps",
     ["Sente com as coxas presas e pegue a barra um pouco além da largura dos ombros.",
      "Puxe a barra até a parte de cima do peito, levando os cotovelos para baixo.",
      "Volte devagar até esticar os braços."],
     ["Peito para cima, sem jogar o corpo para trás.", "Puxada na nuca exige bom ombro: prefira pela frente."]),
    (("remada",), "Costas (meio e dorsais) e bíceps",
     ["Coluna reta e abdômen firme (sentado, curvado ou apoiado no banco).",
      "Puxe o peso em direção ao umbigo, cotovelos perto do corpo.",
      "Junte as escápulas no fim e volte devagar."],
     ["Não use o tronco para dar embalo.", "Pense em puxar com o cotovelo, não com a mão."]),
    (("pull", "over"), "Dorsais e peito",
     ["Deite no banco segurando um halter com as duas mãos acima do peito.",
      "Leve o peso para trás da cabeça com cotovelos levemente dobrados.",
      "Volte até acima do peito."],
     ["Desça só até onde o ombro fica confortável.", "Quadril firme, sem arquear."]),
    (("encolhimento",), "Trapézio",
     ["Em pé, halteres ou barra ao lado do corpo.",
      "Suba os ombros em direção às orelhas.",
      "Segure 1 segundo e desça devagar."],
     ["Não gire os ombros: só sobe e desce.", "Braços relaxados, só o ombro trabalha."]),
    (("elevacao", "lateral"), "Ombro (parte do meio)",
     ["Em pé, halteres ao lado do corpo e cotovelos levemente dobrados.",
      "Suba os braços para os lados até a altura dos ombros.",
      "Desça devagar."],
     ["Use pouco peso e capriche na forma.", "Imagine que está derramando água de uma jarra."]),
    (("elevacao", "frontal"), "Ombro (parte da frente)",
     ["Em pé, halteres na frente das coxas.",
      "Suba um braço (ou os dois) à frente até a altura dos ombros.",
      "Desça devagar."],
     ["Sem balançar o tronco.", "O supino já trabalha essa parte: não precisa de muito volume."]),
    (("elevacao", "pernas"), "Abdômen (parte de baixo)",
     ["Deitado (ou pendurado), pernas estendidas e lombar encostada.",
      "Suba as pernas até perto de 90°.",
      "Desça devagar sem encostar os pés no chão."],
     ["Lombar saindo do chão = dobre um pouco os joelhos.", "Solte o ar ao subir."]),
    (("ombro", "maquina"), "Ombros e tríceps",
     ["Ajuste o banco para as pegadas ficarem na altura dos ombros.",
      "Empurre para cima sem travar os cotovelos.",
      "Desça devagar até a altura do queixo."],
     ["Costas apoiadas o tempo todo.", "Não deixe os ombros subirem junto."]),
    (("rosca", "martelo"), "Bíceps e antebraço",
     ["Em pé, halteres ao lado do corpo com as palmas viradas uma para a outra.",
      "Dobre os cotovelos subindo os halteres.",
      "Desça devagar."],
     ["Cotovelos colados no corpo.", "Sem balançar o tronco."]),
    (("rosca",), "Bíceps",
     ["Em pé (ou apoiado), cotovelos colados ao corpo.",
      "Suba o peso dobrando só o cotovelo.",
      "Desça devagar até quase esticar o braço."],
     ["Se precisa balançar o corpo, o peso está alto.", "A descida lenta é metade do exercício."]),
    (("triceps", "testa"), "Tríceps",
     ["Deitado, barra (ou halteres) acima do peito com braços esticados.",
      "Dobre só os cotovelos levando o peso em direção à testa.",
      "Estenda de volta."],
     ["Cotovelos apontando para cima, sem abrir.", "Barra W poupa os punhos."]),
    (("triceps", "banco"), "Tríceps",
     ["Mãos apoiadas na beira do banco, pernas à frente.",
      "Desça o corpo dobrando os cotovelos até perto de 90°.",
      "Empurre de volta."],
     ["Costas perto do banco.", "Se o ombro incomodar, desça menos."]),
    (("triceps",), "Tríceps",
     ["Em pé de frente para a polia, cotovelos colados ao corpo.",
      "Estenda os braços para baixo até esticar.",
      "Volte devagar sem os cotovelos saírem do lugar."],
     ["Só o antebraço se mexe.", "Com corda, abra as mãos no final."]),
    (("tripecs",), "Tríceps",
     ["De frente para a polia, um braço por vez, cotovelo colado ao corpo.",
      "Estenda o braço para baixo.",
      "Volte devagar."],
     ["Só o antebraço se mexe.", "Faça o mesmo número de reps nos dois lados."]),
    (("prancha",), "Abdômen e core",
     ["Antebraços no chão, cotovelos embaixo dos ombros.",
      "Corpo reto da cabeça aos pés, abdômen e glúteos contraídos.",
      "Segure o tempo combinado respirando normalmente."],
     ["Quadril nem caído nem empinado.", "Melhor 20 s perfeitos que 1 min torto."]),
    (("abdominal",), "Abdômen",
     ["Deitado, joelhos dobrados e pés no chão.",
      "Suba o tronco tirando as escápulas do chão, soltando o ar.",
      "Desça devagar."],
     ["Não puxe o pescoço com as mãos.", "O movimento é curto: enrole a coluna."]),
]


def instrucao_para(nome):
    n = _norm(nome)
    if not n:
        return None
    for chaves, musculos, passos, dicas in _INSTRUCOES:
        if all(c in n for c in chaves):
            return {"musculos": musculos, "passos": passos, "dicas": dicas}
    return None


# ---------------- programas prontos ----------------
# cada exercício: (nome exato na biblioteca, séries, repetições)
PROGRAMAS = [
    {
        "slug": "iniciante-full-body",
        "nome": "Iniciante: corpo todo 3x",
        "nivel": "Iniciante",
        "dias": 3,
        "resumo": "Dois treinos de corpo inteiro (A e B), alternando: seg A, qua B, sex A… Ideal para os 2–3 primeiros meses.",
        "treinos": [
            {"nome": "Full Body A", "exercicios": [
                ("Agachamento maquina", 3, 12), ("Supino Reto Halter", 3, 12), ("Puxada Frontal", 3, 12),
                ("Elevação Lateral", 2, 15), ("Mesa Flexora", 2, 12), ("Prancha", 3, 30)]},
            {"nome": "Full Body B", "exercicios": [
                ("Leg Press", 3, 12), ("Remada Baixa", 3, 12), ("Supino Inclinado Halter", 3, 12),
                ("Rosca Direta", 2, 12), ("Tríceps Corda", 2, 12), ("Panturrilha em Pé", 3, 15)]},
        ],
    },
    {
        "slug": "abc-push-pull-legs",
        "nome": "ABC: empurrar, puxar, pernas",
        "nivel": "Intermediário",
        "dias": 3,
        "resumo": "Clássico A (peito, ombro, tríceps), B (costas e bíceps), C (pernas). Faça 3x ou repita o ciclo 6x por semana.",
        "treinos": [
            {"nome": "A · Peito, ombro e tríceps", "exercicios": [
                ("Supino Reto", 4, 8), ("Supino Inclinado Halter", 3, 10), ("Crossover", 3, 12),
                ("Ombro maquina", 3, 10), ("Elevação Lateral", 3, 15), ("Tríceps Corda", 3, 12)]},
            {"nome": "B · Costas e bíceps", "exercicios": [
                ("Puxada Frontal", 4, 10), ("Remada Curvada", 4, 8), ("Remada Unilateral", 3, 10),
                ("Crucifixo Invertido", 3, 15), ("Rosca Direta", 3, 10), ("Rosca Martelo", 3, 12)]},
            {"nome": "C · Pernas", "exercicios": [
                ("Agachamento", 4, 8), ("Leg Press", 3, 12), ("Stiff", 3, 10),
                ("Cadeira Extensora", 3, 12), ("Mesa Flexora", 3, 12), ("Panturrilha em Pé", 4, 15)]},
        ],
    },
    {
        "slug": "superior-inferior-4x",
        "nome": "Superior / Inferior 4x",
        "nivel": "Intermediário",
        "dias": 4,
        "resumo": "4 treinos na semana: seg superior, ter inferior, qui superior, sex inferior. Cada músculo 2x por semana.",
        "treinos": [
            {"nome": "Superior 1", "exercicios": [
                ("Supino Reto", 4, 6), ("Remada Curvada", 4, 8), ("Ombro maquina", 3, 10),
                ("Puxada Frontal", 3, 10), ("Rosca Direta", 2, 12), ("Tríceps Testa", 2, 12)]},
            {"nome": "Inferior 1", "exercicios": [
                ("Agachamento", 4, 6), ("Stiff", 3, 8), ("Leg Press", 3, 12),
                ("Mesa Flexora", 3, 12), ("Panturrilha em Pé", 4, 12), ("Abdominal Supra", 3, 15)]},
            {"nome": "Superior 2", "exercicios": [
                ("Supino Inclinado Halter", 4, 10), ("Remada Baixa", 4, 10), ("Elevação Lateral", 3, 15),
                ("Crossover", 3, 12), ("Rosca Martelo", 3, 12), ("Tríceps Corda", 3, 12)]},
            {"nome": "Inferior 2", "exercicios": [
                ("Leg Press", 4, 10), ("Búlgaro", 3, 10), ("Elevação Quadril", 3, 10),
                ("Cadeira Extensora", 3, 15), ("Cadeira Abdutora", 3, 15), ("Prancha", 3, 40)]},
        ],
    },
]


def programa(slug):
    return next((p for p in PROGRAMAS if p["slug"] == slug), None)
