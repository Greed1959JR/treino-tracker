import os
import json
import re
import requests
import time
import logging
import unicodedata
from typing import Any, Dict, List, Optional, Tuple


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
        "temperature": 0.4,
        "max_tokens": 1800,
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




def _normalize_text(s: str) -> str:
    s = (s or '').strip().lower()
    if not s:
        return ''
    s = unicodedata.normalize('NFKD', s)
    s = ''.join(ch for ch in s if not unicodedata.combining(ch))
    s = re.sub(r'[^a-z0-9]+', ' ', s)
    return re.sub(r'\s+', ' ', s).strip()


def _parse_int(value: Any) -> Optional[int]:
    if value is None:
        return None
    if isinstance(value, int):
        return value
    s = str(value).strip()
    if not s:
        return None
    m = re.search(r'\d+', s)
    if not m:
        return None
    try:
        return int(m.group(0))
    except Exception:
        return None


def _parse_rep_range(value: Any) -> Tuple[Optional[int], Optional[int], Optional[str]]:
    if value is None:
        return None, None, None
    s = str(value).strip()
    if not s:
        return None, None, None
    m = re.search(r'(\d{1,2})\s*[-a–]\s*(\d{1,2})', s)
    if m:
        a, b = int(m.group(1)), int(m.group(2))
        lo, hi = sorted((a, b))
        return lo, hi, f'{lo}-{hi}'
    n = _parse_int(s)
    if n is None:
        return None, None, None
    return n, n, str(n)


def _infer_profile_rules(perfil: Dict[str, Any]) -> Dict[str, Any]:
    nivel = _normalize_text(str((perfil or {}).get('nivel') or ''))
    objetivo = _normalize_text(str((perfil or {}).get('objetivo') or ''))
    dias = _parse_int((perfil or {}).get('dias_semana')) or 1
    tempo = _parse_int((perfil or {}).get('tempo_min')) or 60

    beginner = any(x in nivel for x in ('iniciante', 'beginner'))
    advanced = any(x in nivel for x in ('avancado', 'advanced'))

    if beginner:
        max_ex = 7 if tempo <= 45 else 8
        max_series = 4
        min_series = 2
    elif advanced:
        max_ex = 9 if tempo >= 50 else 8
        max_series = 5
        min_series = 3
    else:
        max_ex = 8 if tempo <= 45 else 9
        max_series = 5
        min_series = 2

    allow_warmup = True
    if 'emagrec' in objetivo or 'condicion' in objetivo:
        max_ex = min(max_ex, 8)

    return {
        'dias': max(1, min(dias, 7)),
        'tempo': max(20, min(tempo, 180)),
        'beginner': beginner,
        'advanced': advanced,
        'max_exercises': max(4, max_ex),
        'min_exercises': 4 if tempo < 35 else 5,
        'min_series': min_series,
        'max_series': max_series,
        'allow_warmup': allow_warmup,
    }


def _looks_like_warmup(name: str, obs: str) -> bool:
    t = _normalize_text(f'{name} {obs}')
    warm_terms = ('aquec', 'ativac', 'mobilidade', 'warm up', 'warmup', 'pre ativ')
    return any(term in t for term in warm_terms)


def _clean_exercise_item(ex: Dict[str, Any], rules: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    ex_nome = (ex.get('nome') or ex.get('exercicio_nome') or '').strip()
    if not ex_nome:
        return None
    observacao = str(ex.get('observacao') or ex.get('comentario') or '').strip()

    series_raw = ex.get('series')
    series = _parse_int(series_raw)
    reps_lo, reps_hi, reps_norm = _parse_rep_range(ex.get('reps') or ex.get('repeticoes'))

    is_warmup = _looks_like_warmup(ex_nome, observacao)

    if series is None:
        series = 2 if is_warmup else (3 if rules.get('beginner') else 4)
    if is_warmup:
        series = max(1, min(series, 4))
        if reps_norm is None:
            reps_norm = '12-20'
    else:
        series = max(rules['min_series'], min(series, rules['max_series']))
        if reps_norm is None:
            reps_norm = '8-12' if not rules.get('advanced') else '6-12'

    # trava volume absurdo de aquecimento, ex.: 10 series de extensora sem contexto
    if is_warmup and series > 4:
        series = 4
        observacao = (observacao + ' | Aquecimento ajustado automaticamente').strip(' |')

    # reps extremas viram faixa segura
    if reps_lo is not None and reps_hi is not None:
        if reps_hi > 30 or reps_lo <= 0:
            reps_norm = '8-12' if not is_warmup else '12-20'
        elif reps_lo == reps_hi:
            reps_norm = str(max(1, min(reps_lo, 25)))
        else:
            lo = max(1, min(reps_lo, 25))
            hi = max(lo, min(reps_hi, 30))
            reps_norm = f'{lo}-{hi}'

    return {
        'nome': ex_nome,
        'series': series,
        'reps': reps_norm,
        'observacao': observacao,
        '_is_warmup': is_warmup,
    }


def _post_process_workouts(workouts: List[Dict[str, Any]], perfil: Dict[str, Any], allowed_exercises: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    rules = _infer_profile_rules(perfil or {})
    allowed_norm = {_normalize_text(str(e.get('nome') or '')): str(e.get('nome') or '').strip() for e in (allowed_exercises or []) if e.get('nome')}
    cleaned_workouts: List[Dict[str, Any]] = []

    for i, w in enumerate(workouts, start=1):
        if not isinstance(w, dict):
            continue
        nome = (w.get('nome') or w.get('nome_treino') or f'Treino {i}').strip()
        desc = (w.get('descricao') or '').strip() or None
        raw_items = w.get('exercicios') or []
        if not isinstance(raw_items, list):
            raw_items = []

        seen = set()
        warmups, mains = [], []
        for ex in raw_items:
            if not isinstance(ex, dict):
                continue
            item = _clean_exercise_item(ex, rules)
            if not item:
                continue
            nn = _normalize_text(item['nome'])
            if nn in allowed_norm:
                item['nome'] = allowed_norm[nn]
                nn = _normalize_text(item['nome'])
            if nn in seen:
                continue
            seen.add(nn)
            if item.pop('_is_warmup', False):
                warmups.append(item)
            else:
                mains.append(item)

        # limita aquecimento e total
        if warmups:
            warmups = warmups[:2]
        items = warmups + mains
        items = items[:rules['max_exercises']]
        if len(items) < rules['min_exercises'] and mains:
            items = (warmups + mains)[:max(len(items), min(len(warmups + mains), rules['min_exercises']))]

        if not items:
            continue
        cleaned_workouts.append({'nome': nome, 'descricao': desc, 'exercicios': items})

    return cleaned_workouts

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
    """
    model = os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip() or "gpt-4o-mini"
    quantidade = max(1, min(int(quantidade or 1), 10))

    # Para reduzir tokens: enviamos só os nomes (e grupo se existir) limitados
    allowed_lines = []
    for e in allowed_exercises[:350]:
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

    system = (
        "Você é um personal trainer especialista. Sua tarefa é gerar treinos com segurança e foco em resultados.\n"
        "REGRAS IMPORTANTES:\n"
        "1) Você deve PRIORITARIAMENTE usar exercícios da lista 'EXERCÍCIOS EXISTENTES'.\n"
        "2) Se precisar de um exercício que NÃO esteja na lista, você PODE criar um NOVO exercício (sem GIF), mas:\n"
        "   - Só crie se for realmente necessário para o objetivo/limitação/equipamento.\n"
        "   - Não crie variações cosméticas com nomes diferentes para o mesmo movimento.\n"
        "   - Evite sinônimos/nomes duplicados: preferir nomes comuns no Brasil.\n"
        "3) Você deve responder SOMENTE com JSON válido (sem texto fora do JSON).\n"
        "4) Se a mensagem do usuário NÃO for sobre pedir/gerar treinos, responda:\n"
        '   {"type":"non_workout","message":"..."}\n'
        "5) Se for sobre treinos, responda no formato:\n"
        '   {"type":"workouts","workouts":[...],"new_exercises":[...]}\n'
        "6) Cada treino deve ter 6 a 10 exercícios (ajuste pelo tempo/dias/equipamentos).\n"
        "7) Campos por exercício no treino: nome, series (2-5), reps (pode ser faixa tipo \"8-12\"), observacao.\n"
        "8) new_exercises deve conter APENAS exercícios que NÃO existam na lista.\n"
        "   Campos por item em new_exercises: nome, grupo (ex: Peito/Costas/Pernas/Ombros/Bíceps/Tríceps/Core), instrucoes (curtas), aliases (lista OBRIGATÓRIA com 3-6 sinônimos/variações comuns, incluindo inglês se aplicável).\n"
        "9) Não faça recomendações médicas. Se houver lesões/restrições, adapte exercícios e inclua observação.\n"
    )

    user = (
        f"MENSAGEM DO USUÁRIO:\n{pedido}\n\n"
        f"QUANTIDADE DE TREINOS A GERAR: {quantidade}\n\n"
        f"PERFIL (pode estar incompleto):\n{json.dumps(perfil_clean, ensure_ascii=False)}\n\n"
        f"EXERCÍCIOS EXISTENTES (use exatamente os nomes quando escolher um existente):\n{allowed_text}\n\n"
        "Gere treinos coerentes (divisão A/B/C... se quantidade > 1), equilibrados e progressivos.\n"
        "Use português do Brasil.\n"
    )

    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]

    content = _openai_chat(messages, model=model)
    data = _safe_json_parse(content)

    # normaliza saída básica
    if not isinstance(data, dict) or "type" not in data:
        return {"type": "non_workout", "message": "Não consegui gerar treinos. Tente novamente."}

    if data.get("type") != "workouts":
        msg = data.get("message") or "Posso te ajudar com treinos. Descreva objetivo, dias e equipamentos."
        return {"type": "non_workout", "message": msg}

    workouts = data.get("workouts") or []
    if not isinstance(workouts, list) or not workouts:
        return {"type": "non_workout", "message": "Não consegui gerar treinos. Tente novamente com mais detalhes."}

    # limita e assegura formato
    workouts = workouts[:quantidade]
    cleaned = _post_process_workouts(workouts, perfil=perfil_clean, allowed_exercises=allowed_exercises)

    if not cleaned:
        return {"type": "non_workout", "message": "Não consegui montar um treino válido. Tente novamente com mais detalhes."}

    # new_exercises: valida/normaliza lista vinda do modelo (se existir) e completa com exercícios
    # que apareceram nos treinos mas não existem em allowed_exercises.
    new_exs_in = data.get("new_exercises") or data.get("novos_exercicios") or []
    new_map: Dict[str, Dict[str, Any]] = {}

    def _norm(n: str) -> str:
        n = (n or "").strip().lower()
        if not n:
            return ""
        n2 = unicodedata.normalize("NFKD", n)
        n2 = "".join(ch for ch in n2 if not unicodedata.combining(ch))
        n2 = re.sub(r"[^a-z0-9]+", " ", n2)
        n2 = re.sub(r"\s+", " ", n2).strip()
        return n2

    # 1) itens declarados em new_exercises (preferência)
    if isinstance(new_exs_in, list):
        for ex in new_exs_in:
            if not isinstance(ex, dict):
                continue
            n = (ex.get("nome") or ex.get("name") or "").strip()
            if not n:
                continue
            key = _norm(n)
            if not key or key in allowed_names:
                continue
            grupo = (ex.get("grupo") or ex.get("muscle_group") or ex.get("grupo_muscular") or "").strip() or None
            instrucoes = (ex.get("instrucoes") or ex.get("instructions") or "").strip() or None
            aliases = ex.get("aliases") if isinstance(ex.get("aliases"), list) else []
            aliases = [str(a).strip() for a in aliases if str(a).strip()][:8]
            new_map[key] = {"nome": n, "grupo": grupo, "instrucoes": instrucoes, "aliases": aliases}

    # 2) completa com exercícios presentes nos treinos mas fora da lista existente
    for w in cleaned:
        for ex in (w.get("exercicios") or []):
            n = (ex.get("nome") or "").strip()
            if not n:
                continue
            if n.lower() in allowed_names:
                continue
            key = _norm(n)
            if not key or key in allowed_names or key in new_map:
                continue
            # tenta inferir grupo se o modelo tiver passado no item do treino
            grupo = (ex.get("grupo") or ex.get("muscle_group") or "").strip() or None
            new_map[key] = {"nome": n, "grupo": grupo, "instrucoes": None, "aliases": []}

    new_exercises = list(new_map.values())

    return {"type": "workouts", "workouts": cleaned, "new_exercises": new_exercises}
