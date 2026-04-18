import os
import json
import re
import requests
import time
import logging
import unicodedata
from typing import Any, Dict, List, Optional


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



def _parse_series_value(value: Any) -> Optional[int]:
    if value in (None, "", False):
        return None
    if isinstance(value, (int, float)):
        try:
            return max(1, int(value))
        except Exception:
            return None
    m = re.search(r"(\d{1,2})", str(value))
    return int(m.group(1)) if m else None


def _clamp_series(series: Any, is_warmup: bool = False) -> int:
    n = _parse_series_value(series) or (2 if is_warmup else 3)
    if is_warmup:
        return max(1, min(n, 4))
    return max(2, min(n, 6))


def _looks_like_warmup(name: str, obs: str) -> bool:
    txt = f"{name or ''} {obs or ''}".lower()
    return any(k in txt for k in ["aquec", "ativ", "mobil", "warm", "prepar"])


def _clean_reps(value: Any, is_warmup: bool = False) -> str:
    s = str(value or "").strip()
    if not s:
        return "12-20" if is_warmup else "8-12"
    if re.fullmatch(r"\d{1,2}", s):
        n = max(1, min(int(s), 30))
        return str(n)
    m = re.fullmatch(r"(\d{1,2})\s*[-a]\s*(\d{1,2})", s.lower())
    if m:
        a, b = int(m.group(1)), int(m.group(2))
        a, b = max(1, min(a, 30)), max(1, min(b, 30))
        if a > b:
            a, b = b, a
        return f"{a}-{b}"
    return "12-20" if is_warmup else "8-12"


def _guess_group(name: str, known: dict[str, str]) -> Optional[str]:
    if not name:
        return None
    low = name.lower()
    if low in known and known[low]:
        return known[low]
    rules = [
        (("supino", "crucifixo", "crossover", "peck", "fly"), "Peito"),
        (("remada", "puxada", "pulldown", "barra fixa", "serrote"), "Costas"),
        (("agach", "leg press", "extensora", "flexora", "stiff", "terra", "panturr", "afundo", "passada", "bulgar"), "Pernas"),
        (("desenvolvimento", "elevacao lateral", "elevacao frontal", "arnold", "ombro"), "Ombros"),
        (("rosca", "biceps"), "Bíceps"),
        (("triceps", "paralela", "frances", "testa", "corda"), "Tríceps"),
        (("prancha", "abdominal", "core", "infra", "supra"), "Core"),
        (("glute", "glúte", "coice", "quadril"), "Glúteos"),
    ]
    for needles, group in rules:
        if any(n in low for n in needles):
            return group
    return None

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
        f"EXERCÍCIOS EXISTENTES (se escolher um existente, use exatamente este nome):\n{allowed_text}\n\n"
        "Gere treinos coerentes, equilibrados e com lógica real de personal.\n"
        "Se quantidade > 1, distribua bem a semana (A/B/C... ou divisão equivalente).\n"
        "Você pode criar exercícios novos se isso deixar o treino melhor. Não fique preso ao catálogo existente.\n"
        "Quando criar exercício novo, também inclua esse exercício em new_exercises.\n"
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
    cleaned = []
    allowed_names = {str(e.get("nome")).strip().lower() for e in allowed_exercises if e.get("nome")}
    allowed_group_map = {str(e.get("nome")).strip().lower(): (e.get("grupo") or None) for e in allowed_exercises if e.get("nome")}

    for i, w in enumerate(workouts, start=1):
        if not isinstance(w, dict):
            continue
        nome = (w.get("nome") or w.get("nome_treino") or f"Treino {i}").strip()
        desc = (w.get("descricao") or "").strip() or None
        exs = w.get("exercicios") or []
        ex_clean = []
        if isinstance(exs, list):
            for ex in exs:
                if not isinstance(ex, dict):
                    continue
                ex_nome = (ex.get("nome") or ex.get("exercicio_nome") or "").strip()
                if not ex_nome:
                    continue                # Se não estiver na lista existente, ainda podemos manter no treino,
                # mas ele deve aparecer também em new_exercises (para ser criado sem GIF).
                observacao = (ex.get("observacao") or ex.get("comentario") or "").strip()
                is_warmup = _looks_like_warmup(ex_nome, observacao)
                ex_clean.append({
                    "nome": ex_nome,
                    "grupo": (ex.get("grupo") or ex.get("muscle_group") or "").strip() or None,
                    "series": _clamp_series(ex.get("series"), is_warmup=is_warmup),
                    "reps": _clean_reps(ex.get("reps") or ex.get("repeticoes"), is_warmup=is_warmup),
                    "observacao": observacao,
                })
        cleaned.append({"nome": nome, "descricao": desc, "exercicios": ex_clean})

    # Pós-processamento: remove duplicações óbvias dentro do mesmo treino e garante grupos mais úteis.
    final_cleaned = []
    for w in cleaned:
        seen = set()
        ex_final = []
        for ex in (w.get("exercicios") or []):
            key = _norm(ex.get("nome") or "")
            if not key or key in seen:
                continue
            seen.add(key)
            ex["grupo"] = ex.get("grupo") or _guess_group(ex.get("nome") or "", allowed_group_map)
            ex_final.append(ex)
        if ex_final:
            w["exercicios"] = ex_final[:10]
            final_cleaned.append(w)
    cleaned = final_cleaned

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

    allowed_norm_names = {_norm(str(e.get("nome") or "")) for e in allowed_exercises if e.get("nome")}

    # 1) itens declarados em new_exercises (preferência)
    if isinstance(new_exs_in, list):
        for ex in new_exs_in:
            if not isinstance(ex, dict):
                continue
            n = (ex.get("nome") or ex.get("name") or "").strip()
            if not n:
                continue
            key = _norm(n)
            if not key or key in allowed_norm_names:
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
            if not key or key in allowed_norm_names or key in new_map:
                continue
            # tenta inferir grupo se o modelo tiver passado no item do treino
            grupo = (ex.get("grupo") or ex.get("muscle_group") or "").strip() or None
            grupo = grupo or _guess_group(n, allowed_group_map)
            base_aliases = []
            parts = re.split(r"[()/-]", n)
            for part in parts:
                part = part.strip()
                if part and part.lower() != n.lower() and len(part) >= 4:
                    base_aliases.append(part)
            new_map[key] = {"nome": n, "grupo": grupo, "instrucoes": None, "aliases": base_aliases[:4]}

    new_exercises = list(new_map.values())

    return {"type": "workouts", "workouts": cleaned, "new_exercises": new_exercises}
