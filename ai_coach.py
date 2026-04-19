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
    cleaned = []
    allowed_names = {str(e.get("nome")).strip().lower() for e in allowed_exercises if e.get("nome")}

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
                    continue
                ex_source = (ex.get("source") or "").strip().lower()
                if ex_source not in ("existing", "new"):
                    ex_source = "existing" if ex_nome.lower() in allowed_names else "new"
                ex_clean.append({
                    "nome": ex_nome,
                    "series": ex.get("series"),
                    "reps": ex.get("reps"),
                    "observacao": ex.get("observacao") or ex.get("comentario") or "",
                    "source": ex_source,
                })
        cleaned.append({"nome": nome, "descricao": desc, "exercicios": ex_clean})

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
            if not key or n.lower() in allowed_names:
                continue
            grupo = (ex.get("grupo") or ex.get("muscle_group") or ex.get("grupo_muscular") or "").strip() or None
            instrucoes = (ex.get("instrucoes") or ex.get("instructions") or "").strip() or None
            aliases = ex.get("aliases") if isinstance(ex.get("aliases"), list) else []
            aliases = [str(a).strip() for a in aliases if str(a).strip()][:8]
            new_map[key] = {"nome": n, "grupo": grupo, "instrucoes": instrucoes, "aliases": aliases, "source": "new"}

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
            new_map[key] = {"nome": n, "grupo": grupo, "instrucoes": None, "aliases": [], "source": "new"}

    new_exercises = list(new_map.values())

    return {"type": "workouts", "workouts": cleaned, "new_exercises": new_exercises}
