import os
import json
import re
import requests
import time
import logging
import unicodedata
from typing import Any, Dict, List, Optional


_GOAL_ALIASES = {
    "hipertrofia": "hipertrofia",
    "massa": "hipertrofia",
    "ganho de massa": "hipertrofia",
    "forca": "força",
    "força": "força",
    "strength": "força",
    "emagrecimento": "emagrecimento",
    "perda de gordura": "emagrecimento",
    "condicionamento": "condicionamento",
    "misto": "misto",
}


_GROUP_KEYWORDS = {
    "peito": ["supino", "crucifixo", "peck deck", "voador", "cross over", "crossover", "paralela"],
    "costas": ["remada", "puxada", "pulldown", "barra fixa", "serrote", "levantamento terra"],
    "pernas": ["agachamento", "leg press", "extensora", "flexora", "afundo", "stiff", "terra romeno", "panturrilha", "cadeira adutora", "cadeira abdutora"],
    "ombros": ["desenvolvimento", "elevacao lateral", "elevação lateral", "elevacao frontal", "crucifixo invertido", "face pull", "arnold"],
    "bíceps": ["rosca", "curl"],
    "tríceps": ["triceps", "tríceps", "frances", "francês", "coice", "pushdown", "testa"],
    "core": ["prancha", "abdominal", "core", "infra", "obliquo", "oblíquo", "hollow"],
    "glúteos": ["hip thrust", "glute bridge", "glúteo", "coice", "abducao", "abdução", "sumo", "sumô"],
}


def ai_extract_count_from_text(text: str) -> Optional[int]:
    """
    Extrai um número de treinos de um texto (ex: "quero 4 treinos").
    Retorna None se não achar.
    """
    if not text:
        return None
    m = re.search(r"\b(\d{1,2})\b", text)
    if not m:
        return None
    try:
        return int(m.group(1))
    except Exception:
        return None


def _openai_chat(messages: List[Dict[str, str]], model: str) -> str:
    """Chamada HTTP para Chat Completions com retry/backoff.

    - Timeout configurável (OPENAI_TIMEOUT_SECONDS)
    - Retry em falhas transitórias (429/5xx) e erros de rede
    """
    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY não configurada")

    url = "https://api.openai.com/v1/chat/completions"
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": model,
        "messages": messages,
        "temperature": 0.25,
        "max_tokens": 2400,
        "response_format": {"type": "json_object"},
    }

    timeout = float(os.getenv("OPENAI_TIMEOUT_SECONDS", "45"))
    max_retries = int(os.getenv("OPENAI_MAX_RETRIES", "3"))
    backoff_base = float(os.getenv("OPENAI_RETRY_BACKOFF_BASE", "1.2"))

    last_err: Exception | None = None
    for attempt in range(max_retries + 1):
        try:
            r = requests.post(url, headers=headers, json=payload, timeout=timeout)
            if r.status_code in (429, 500, 502, 503, 504) and attempt < max_retries:
                wait = backoff_base ** attempt
                logging.warning("OpenAI transient error %s; retrying in %.1fs (attempt %s/%s)",
                                r.status_code, wait, attempt + 1, max_retries)
                time.sleep(wait)
                continue
            r.raise_for_status()
            data = r.json()
            return data["choices"][0]["message"]["content"]
        except Exception as e:
            last_err = e
            if attempt >= max_retries:
                break
            wait = backoff_base ** attempt
            logging.warning("OpenAI request failed; retrying in %.1fs (attempt %s/%s). Error: %s",
                            wait, attempt + 1, max_retries, type(e).__name__)
            time.sleep(wait)

    raise RuntimeError("Falha ao chamar OpenAI") from last_err


def _safe_json_parse(text: str) -> Dict[str, Any]:
    """
    Tenta parsear JSON direto. Se vier texto com JSON "no meio", extrai o bloco.
    """
    text = (text or "").strip()
    if not text:
        return {"type": "non_workout", "message": "Não recebi conteúdo suficiente. Tente pedir um treino."}

    # tentativa direta
    try:
        return json.loads(text)
    except Exception:
        pass

    # extrair primeiro bloco {...}
    m = re.search(r"\{[\s\S]*\}", text)
    if m:
        try:
            return json.loads(m.group(0))
        except Exception:
            pass

    return {"type": "non_workout", "message": "Não consegui interpretar a resposta. Tente novamente com um pedido de treino."}


def _norm_text(value: str) -> str:
    value = (value or "").strip().lower()
    if not value:
        return ""
    value = unicodedata.normalize("NFKD", value)
    value = "".join(ch for ch in value if not unicodedata.combining(ch))
    value = re.sub(r"[^a-z0-9]+", " ", value)
    value = re.sub(r"\s+", " ", value).strip()
    return value


def _parse_int(value: Any) -> Optional[int]:
    try:
        if value in (None, "", "Não sei", "nao sei", "nao_sei"):
            return None
        return int(float(str(value).replace(",", ".")))
    except Exception:
        return None


def _normalize_goal(goal: str | None) -> str:
    g = _norm_text(goal or "")
    if not g:
        return "misto"
    for k, v in _GOAL_ALIASES.items():
        if k in g:
            return v
    return "misto"


def _is_beginner(level: str | None) -> bool:
    n = _norm_text(level or "")
    return any(x in n for x in ["iniciante", "beginner"])


def _is_advanced(level: str | None) -> bool:
    n = _norm_text(level or "")
    return any(x in n for x in ["avancado", "avançado", "advanced"])


def _target_exercise_count(perfil: Dict[str, Any], quantidade: int) -> int:
    tempo = _parse_int(perfil.get("tempo_min")) or 50
    dias = _parse_int(perfil.get("dias_semana")) or quantidade or 1
    beginner = _is_beginner(perfil.get("nivel"))

    if tempo <= 30:
        base = 5
    elif tempo <= 45:
        base = 6
    elif tempo <= 60:
        base = 7
    elif tempo <= 75:
        base = 8
    else:
        base = 9

    if beginner:
        base = min(base, 7)
    if dias <= 2:
        base = max(base, 7)
    if dias >= 5 and tempo <= 60:
        base = min(base, 7)
    return max(5, min(base, 9))


def _allowed_series_range(perfil: Dict[str, Any], kind: str) -> tuple[int, int]:
    goal = _normalize_goal(perfil.get("objetivo"))
    if kind == "warmup":
        return (2, 4)
    if goal == "força":
        return (3, 5)
    if goal == "hipertrofia":
        return (3, 4)
    if goal == "emagrecimento":
        return (2, 4)
    return (2, 4)


def _default_reps(perfil: Dict[str, Any], kind: str, ex_name: str = "") -> str:
    goal = _normalize_goal(perfil.get("objetivo"))
    name = _norm_text(ex_name)
    is_compound = any(k in name for k in ["agach", "supino", "remada", "puxada", "terra", "leg press", "desenvolvimento"])
    if kind == "warmup":
        return "15-20"
    if goal == "força":
        return "4-6" if is_compound else "6-10"
    if goal == "hipertrofia":
        return "6-10" if is_compound else "10-15"
    if goal == "emagrecimento":
        return "10-15"
    if goal == "condicionamento":
        return "12-20"
    return "8-12" if is_compound else "10-15"


def _infer_group(name: str, allowed_group_map: Dict[str, str]) -> Optional[str]:
    nn = _norm_text(name)
    if nn in allowed_group_map and allowed_group_map[nn]:
        return allowed_group_map[nn]
    for group, kws in _GROUP_KEYWORDS.items():
        for kw in kws:
            if _norm_text(kw) in nn:
                return group.title() if group != "core" else "Core"
    return None


def _coerce_series(value: Any, perfil: Dict[str, Any], kind: str) -> int:
    min_s, max_s = _allowed_series_range(perfil, kind)
    parsed = _parse_int(value)
    if parsed is None:
        return min_s if kind == "warmup" else max(min_s, 3)
    return max(min_s, min(parsed, max_s))


def _coerce_reps(value: Any, perfil: Dict[str, Any], kind: str, ex_name: str) -> str:
    if value in (None, "", "Não sei", "nao sei", "nao_sei"):
        return _default_reps(perfil, kind, ex_name)
    txt = str(value).strip()
    txt = txt.replace("até", "-")
    txt = re.sub(r"\s+a\s+", "-", txt, flags=re.I)
    txt = re.sub(r"\s*\-\s*", "-", txt)
    txt = re.sub(r"[^0-9\-]+", "", txt) or txt
    m = re.match(r"^(\d{1,2})(?:-(\d{1,2}))?$", txt)
    if not m:
        return _default_reps(perfil, kind, ex_name)
    a = int(m.group(1))
    b = int(m.group(2) or a)
    if a > b:
        a, b = b, a
    # evita absurdos
    a = max(1, min(a, 30))
    b = max(a, min(b, 35))
    if kind == "warmup":
        a = max(a, 12)
        b = max(b, 15)
    if a == b:
        return str(a)
    return f"{a}-{b}"


def _clean_observation(obs: Any, kind: str) -> str:
    text = re.sub(r"\s+", " ", str(obs or "")).strip(" |-")
    if kind == "warmup":
        base = "Aquecimento com carga leve e foco na técnica."
        if not text:
            return base
        if "aquec" not in _norm_text(text):
            return f"{base} {text}".strip()
    return text[:220]


def _looks_like_warmup(ex: Dict[str, Any], idx: int) -> bool:
    tipo = _norm_text(str(ex.get("tipo") or ex.get("kind") or ""))
    obs = _norm_text(str(ex.get("observacao") or ex.get("comentario") or ""))
    name = _norm_text(str(ex.get("nome") or ex.get("exercicio_nome") or ""))
    if tipo in ("warmup", "aquecimento", "ativacao", "ativação"):
        return True
    if idx <= 1 and ("aquec" in obs or "ativ" in obs):
        return True
    if idx == 0 and any(k in name for k in ["extensora", "mesa flexora", "cadeira flexora", "bicicleta", "esteira", "mobilidade", "prancha"]):
        return True
    return False


def _match_allowed_name(name: str, allowed_norm_map: Dict[str, str]) -> str:
    nn = _norm_text(name)
    return allowed_norm_map.get(nn) or name.strip()


def _post_process_workouts(
    data: Dict[str, Any],
    perfil: Dict[str, Any],
    allowed_exercises: List[Dict[str, Any]],
    quantidade: int,
) -> Dict[str, Any]:
    workouts_in = data.get("workouts") or []
    if not isinstance(workouts_in, list):
        return {"type": "non_workout", "message": "Não consegui gerar treinos. Tente novamente com mais detalhes."}

    allowed_norm_map: Dict[str, str] = {}
    allowed_group_map: Dict[str, str] = {}
    allowed_names_lower: set[str] = set()
    for ex in allowed_exercises:
        nome = str(ex.get("nome") or "").strip()
        if not nome:
            continue
        nn = _norm_text(nome)
        allowed_norm_map[nn] = nome
        allowed_names_lower.add(nome.lower())
        grupo = (ex.get("grupo") or "").strip()
        if grupo:
            allowed_group_map[nn] = grupo

    target_count = _target_exercise_count(perfil, quantidade)
    beginner = _is_beginner(perfil.get("nivel"))
    advanced = _is_advanced(perfil.get("nivel"))

    cleaned_workouts: list[dict[str, Any]] = []
    new_map: Dict[str, Dict[str, Any]] = {}
    new_exs_in = data.get("new_exercises") or data.get("novos_exercicios") or []

    if isinstance(new_exs_in, list):
        for ex in new_exs_in:
            if not isinstance(ex, dict):
                continue
            nome = (ex.get("nome") or ex.get("name") or "").strip()
            if not nome:
                continue
            nn = _norm_text(nome)
            if not nn or nn in allowed_norm_map:
                continue
            aliases = ex.get("aliases") if isinstance(ex.get("aliases"), list) else []
            aliases = [str(a).strip() for a in aliases if str(a).strip()][:8]
            new_map[nn] = {
                "nome": nome,
                "grupo": (ex.get("grupo") or ex.get("muscle_group") or ex.get("grupo_muscular") or "").strip() or _infer_group(nome, allowed_group_map),
                "instrucoes": (ex.get("instrucoes") or ex.get("instructions") or "").strip() or None,
                "aliases": aliases,
            }

    for wi, w in enumerate(workouts_in[:quantidade], start=1):
        if not isinstance(w, dict):
            continue
        nome = (w.get("nome") or w.get("nome_treino") or f"Treino {wi}").strip()
        descricao = (w.get("descricao") or "").strip() or None
        raw_exs = w.get("exercicios") or []
        if not isinstance(raw_exs, list):
            raw_exs = []

        unique_exs: list[dict[str, Any]] = []
        seen: set[str] = set()
        warmup_count = 0
        hard_count = 0

        for idx, ex in enumerate(raw_exs):
            if not isinstance(ex, dict):
                continue
            ex_nome_raw = (ex.get("nome") or ex.get("exercicio_nome") or "").strip()
            if not ex_nome_raw:
                continue
            ex_nome = _match_allowed_name(ex_nome_raw, allowed_norm_map)
            nn = _norm_text(ex_nome)
            if not nn or nn in seen:
                continue
            seen.add(nn)

            kind = "warmup" if _looks_like_warmup(ex, idx) and warmup_count < (2 if advanced else 1) else "main"
            series = _coerce_series(ex.get("series"), perfil, kind)
            reps = _coerce_reps(ex.get("reps") or ex.get("repeticoes"), perfil, kind, ex_nome)
            obs = _clean_observation(ex.get("observacao") or ex.get("comentario"), kind)

            if kind == "warmup":
                warmup_count += 1
                if series > 4:
                    series = 4
                # evita aquecimento absurdo tipo 10 séries
                if beginner:
                    series = min(series, 3)
            else:
                hard_count += 1

            unique_exs.append({
                "nome": ex_nome,
                "series": series,
                "reps": reps,
                "observacao": obs,
            })

            if nn not in allowed_norm_map and nn not in new_map:
                new_map[nn] = {
                    "nome": ex_nome,
                    "grupo": _infer_group(ex_nome, allowed_group_map),
                    "instrucoes": None,
                    "aliases": [],
                }

        # garante tamanho útil do treino
        min_needed = max(4 if beginner else 5, min(target_count, 6))
        max_allowed = max(target_count, min_needed)
        if len(unique_exs) < min_needed:
            # se a IA devolveu pouco, pelo menos mantém o que veio sem quebrar; não inventa do nada.
            pass
        if len(unique_exs) > max_allowed:
            unique_exs = unique_exs[:max_allowed]

        # evita treinos sem nenhum exercício real
        if not unique_exs:
            continue

        # descrição padrão útil quando vier vazia
        if not descricao:
            goal = _normalize_goal(perfil.get("objetivo"))
            goal_text = {
                "hipertrofia": "Foco em hipertrofia com execução controlada e progressão gradual.",
                "força": "Foco em força com técnica firme e descanso adequado.",
                "emagrecimento": "Foco em gasto energético e consistência, sem perder qualidade de execução.",
                "condicionamento": "Foco em condicionamento com boa fluidez e controle.",
                "misto": "Treino equilibrado para evoluir com segurança e constância.",
            }.get(goal, "Treino equilibrado para evoluir com segurança e constância.")
            descricao = goal_text

        cleaned_workouts.append({
            "nome": nome,
            "descricao": descricao,
            "exercicios": unique_exs,
        })

    if not cleaned_workouts:
        return {"type": "non_workout", "message": "Não consegui montar um treino válido. Tente novamente com mais detalhes."}

    # Enriquecer aliases mínimos para exercícios novos
    for nn, ex in list(new_map.items()):
        aliases = ex.get("aliases") if isinstance(ex.get("aliases"), list) else []
        aliases = [str(a).strip() for a in aliases if str(a).strip()]
        nome = ex.get("nome") or ""
        base_aliases = [nome]
        if "halter" not in _norm_text(nome):
            base_aliases.append(f"{nome} halter")
        if ex.get("grupo"):
            base_aliases.append(f"{nome} {ex.get('grupo')}")
        merged = []
        seen_alias = set()
        for item in aliases + base_aliases:
            nitem = _norm_text(item)
            if nitem and nitem not in seen_alias:
                seen_alias.add(nitem)
                merged.append(item)
        ex["aliases"] = merged[:6]
        if not ex.get("instrucoes"):
            ex["instrucoes"] = "Executar com técnica controlada e amplitude segura."

    return {"type": "workouts", "workouts": cleaned_workouts, "new_exercises": list(new_map.values())}


def ai_generate_workouts(
    pedido: str,
    perfil: Dict[str, Any],
    allowed_exercises: List[Dict[str, Any]],
    quantidade: int = 1,
) -> Dict[str, Any]:
    """
    Gera 1..N treinos usando OpenAI (gpt-4o-mini por padrão).
    - Se o usuário não estiver pedindo treino, retorna type=non_workout.
    - Pode usar exercícios existentes (allowed_exercises) OU propor novos em new_exercises (sem GIF).
    - Faz pós-processamento para impedir treinos ruins/sem lógica.
    """
    model = os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip() or "gpt-4o-mini"
    quantidade = max(1, min(int(quantidade or 1), 10))

    allowed_lines = []
    for e in allowed_exercises[:400]:
        nome = str(e.get("nome") or "").strip()
        if not nome:
            continue
        grupo = (e.get("grupo") or "")
        if grupo:
            allowed_lines.append(f"- {nome} (grupo: {grupo})")
        else:
            allowed_lines.append(f"- {nome}")
    allowed_text = "\n".join(allowed_lines)

    perfil_clean = {k: v for k, v in (perfil or {}).items() if v not in (None, "", "Não sei", "nao_sei", "não sei")}
    target_count = _target_exercise_count(perfil_clean, quantidade)

    system = (
        "Você é um personal trainer brasileiro muito bom, conservador, técnico e prático.\n"
        "Sua missão é montar treinos que pareçam ter sido feitos por um coach competente, não por uma IA genérica.\n"
        "REGRAS DE QUALIDADE:\n"
        "1) Use PRIORITARIAMENTE exercícios da lista EXERCÍCIOS EXISTENTES e use o nome EXATO da lista.\n"
        "2) Só proponha exercício novo quando realmente faltar uma opção importante. Não invente variações cosméticas.\n"
        "3) Para iniciante, simplifique: menos volume, menos complexidade, menos redundância.\n"
        "4) O treino precisa ter ordem lógica: aquecimento/ativação breve quando fizer sentido, exercício principal, acessórios, isoladores/finalização.\n"
        "5) AQUECIMENTO não pode ser exagerado. Regra geral: 1 exercício de aquecimento/ativação, 2 a 4 séries, leve. Só use 2 aquecimentos se fizer muito sentido. Nunca invente 8 ou 10 séries de aquecimento por padrão.\n"
        "6) Não repita o mesmo exercício no mesmo treino. Evite dois exercícios quase iguais seguidos sem motivo.\n"
        "7) Ajuste o volume ao tempo disponível. Não lote o treino. Prefira poucos exercícios bons.\n"
        f"8) Mire cerca de {target_count} exercícios por treino, podendo variar um pouco para cima ou para baixo conforme o caso.\n"
        "9) Reps e séries devem ser plausíveis. Séries reais geralmente entre 2 e 5. Use faixas de reps quando fizer sentido.\n"
        "10) Em observação, seja curto e útil: técnica, aquecimento, cadência, descanso, dor/limitação.\n"
        "11) Se houver restrições/lesões, adapte o treino e evite recomendar movimentos que tendem a piorar a dor.\n"
        "12) Responda SOMENTE em JSON válido. Nenhum texto fora do JSON.\n"
        "13) Se a mensagem do usuário não for pedido de treino, responda: {\"type\":\"non_workout\",\"message\":\"...\"}\n"
        "FORMATO DE SAÍDA:\n"
        "{\n"
        "  \"type\": \"workouts\",\n"
        "  \"workouts\": [\n"
        "    {\n"
        "      \"nome\": \"Treino A - ...\",\n"
        "      \"descricao\": \"resumo curto do foco\",\n"
        "      \"exercicios\": [\n"
        "        {\"nome\": \"...\", \"tipo\": \"warmup|main\", \"series\": 3, \"reps\": \"8-12\", \"observacao\": \"...\"}\n"
        "      ]\n"
        "    }\n"
        "  ],\n"
        "  \"new_exercises\": [\n"
        "    {\"nome\": \"...\", \"grupo\": \"...\", \"instrucoes\": \"...\", \"aliases\": [\"...\",\"...\",\"...\"]}\n"
        "  ]\n"
        "}\n"
    )

    user = (
        f"MENSAGEM DO USUÁRIO:\n{pedido}\n\n"
        f"QUANTIDADE DE TREINOS A GERAR: {quantidade}\n\n"
        f"PERFIL (pode estar incompleto):\n{json.dumps(perfil_clean, ensure_ascii=False)}\n\n"
        f"EXERCÍCIOS EXISTENTES (use exatamente os nomes quando escolher um existente):\n{allowed_text}\n\n"
        "Monte uma divisão coerente para a semana inteira.\n"
        "Use português do Brasil e pense como um personal de verdade.\n"
    )

    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]

    content = _openai_chat(messages, model=model)
    data = _safe_json_parse(content)

    if not isinstance(data, dict) or "type" not in data:
        return {"type": "non_workout", "message": "Não consegui gerar treinos. Tente novamente."}

    if data.get("type") != "workouts":
        msg = data.get("message") or "Posso te ajudar com treinos. Descreva objetivo, dias e equipamentos."
        return {"type": "non_workout", "message": msg}

    return _post_process_workouts(data, perfil_clean, allowed_exercises, quantidade)
