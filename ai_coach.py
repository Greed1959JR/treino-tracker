import os
import json
import re
import requests
import time
import logging
import unicodedata
from typing import Any, Dict, List, Optional


def ai_extract_count_from_text(text: str) -> Optional[int]:
    if not text:
        return None
    m = re.search(r"\b(\d{1,2})\b", text)
    if not m:
        return None
    try:
        return int(m.group(1))
    except Exception:
        return None


def _norm(n: str) -> str:
    n = (n or "").strip().lower()
    if not n:
        return ""
    n2 = unicodedata.normalize("NFKD", n)
    n2 = "".join(ch for ch in n2 if not unicodedata.combining(ch))
    n2 = re.sub(r"[^a-z0-9]+", " ", n2)
    return re.sub(r"\s+", " ", n2).strip()


def _openai_chat(messages: List[Dict[str, str]], model: str, temperature: float = 0.7) -> str:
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
        "temperature": max(0.0, min(float(temperature), 1.2)),
        "max_tokens": 2200,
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
                logging.warning(
                    "OpenAI transient error %s; retrying in %.1fs (attempt %s/%s)",
                    r.status_code,
                    wait,
                    attempt + 1,
                    max_retries,
                )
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
            logging.warning(
                "OpenAI request failed; retrying in %.1fs (attempt %s/%s). Error: %s",
                wait,
                attempt + 1,
                max_retries,
                type(e).__name__,
            )
            time.sleep(wait)

    raise RuntimeError("Falha ao chamar OpenAI") from last_err


def _safe_json_parse(text: str) -> Dict[str, Any]:
    text = (text or "").strip()
    if not text:
        return {"type": "non_workout", "message": "Não recebi conteúdo suficiente. Tente pedir um treino."}
    try:
        return json.loads(text)
    except Exception:
        pass

    m = re.search(r"\{[\s\S]*\}", text)
    if m:
        try:
            return json.loads(m.group(0))
        except Exception:
            pass

    return {"type": "non_workout", "message": "Não consegui interpretar a resposta. Tente novamente com um pedido de treino."}


def _clean_series(v: Any, default: int = 3) -> int:
    try:
        n = int(v)
    except Exception:
        return default
    return max(1, min(n, 6))


def _clean_reps(v: Any) -> str:
    if v is None:
        return "8-12"
    s = str(v).strip()
    if not s:
        return "8-12"
    if re.fullmatch(r"\d{1,2}", s):
        return str(max(1, min(int(s), 30)))
    if re.fullmatch(r"\d{1,2}\s*[-a]\s*\d{1,2}", s.lower()):
        parts = re.split(r"\s*[-a]\s*", s.lower())
        a, b = sorted([max(1, min(int(parts[0]), 30)), max(1, min(int(parts[1]), 30))])
        return f"{a}-{b}"
    return s[:24]


def _perfil_has_training_signal(perfil: Dict[str, Any]) -> bool:
    if not isinstance(perfil, dict):
        return False
    signal_keys = [
        "objetivo", "nivel", "dias_semana", "tempo_min", "local",
        "equipamentos", "restricoes", "divisao", "foco",
    ]
    for key in signal_keys:
        v = str(perfil.get(key) or "").strip().lower()
        if v and v not in ("nao sei", "não sei"):
            return True
    return False


def _is_non_workout_request(pedido: str, perfil: Optional[Dict[str, Any]] = None) -> bool:
    t = _norm(pedido)
    workout_tokens = [
        "treino", "treinar", "monta", "montar", "ficha", "hipertrofia",
        "emagrecer", "musculacao", "musculação", "academia", "series", "séries",
        "reps", "divisao", "divisão", "forca", "força", "condicionamento",
    ]
    if t and any(tok in t for tok in workout_tokens):
        return False
    if _perfil_has_training_signal(perfil or {}):
        return False
    return True


def _summarize_history(recent_workouts: List[Dict[str, Any]]) -> Dict[str, Any]:
    names: List[str] = []
    exercise_freq: Dict[str, int] = {}
    workout_summaries = []
    for w in recent_workouts or []:
        wname = str(w.get("nome") or "").strip()
        exs = [str(x).strip() for x in (w.get("exercicios") or []) if str(x).strip()]
        if wname:
            names.append(wname)
        for ex in exs:
            key = _norm(ex)
            if key:
                exercise_freq[key] = exercise_freq.get(key, 0) + 1
        if wname or exs:
            workout_summaries.append({"nome": wname, "exercicios": exs[:12]})
    top = sorted(exercise_freq.items(), key=lambda kv: (-kv[1], kv[0]))[:18]
    return {
        "nomes_treinos": names[:10],
        "workouts": workout_summaries[:8],
        "top_exercicios": [k for k, _ in top],
    }


def _workout_overlap_ratio(workout: Dict[str, Any], recent_workouts: List[Dict[str, Any]]) -> float:
    cur = {_norm(ex.get("nome") or "") for ex in (workout.get("exercicios") or []) if (ex.get("nome") or "").strip()}
    cur.discard("")
    if not cur or not recent_workouts:
        return 0.0
    best = 0.0
    for old in recent_workouts:
        oldset = {_norm(x) for x in (old.get("exercicios") or []) if str(x).strip()}
        oldset.discard("")
        if not oldset:
            continue
        inter = len(cur & oldset)
        denom = max(len(cur), len(oldset), 1)
        best = max(best, inter / denom)
    return best


def _post_process_result(
    data: Dict[str, Any],
    quantidade: int,
    allowed_exercises: List[Dict[str, Any]],
    recent_workouts: List[Dict[str, Any]],
) -> Dict[str, Any]:
    if not isinstance(data, dict) or data.get("type") != "workouts":
        return data

    allowed_norms = {_norm(str(e.get("nome") or "")) for e in allowed_exercises if e.get("nome")}
    allowed_norms.discard("")

    workouts = data.get("workouts") or []
    if not isinstance(workouts, list) or not workouts:
        return {"type": "non_workout", "message": "Não consegui gerar treinos. Tente novamente com mais detalhes."}

    cleaned = []
    seen_workout_signatures = set()
    declared_new = data.get("new_exercises") or data.get("novos_exercicios") or []
    new_map: Dict[str, Dict[str, Any]] = {}

    if isinstance(declared_new, list):
        for ex in declared_new:
            if not isinstance(ex, dict):
                continue
            nome = (ex.get("nome") or ex.get("name") or "").strip()
            key = _norm(nome)
            if not key or key in allowed_norms:
                continue
            aliases = ex.get("aliases") if isinstance(ex.get("aliases"), list) else []
            aliases = [str(a).strip() for a in aliases if str(a).strip()][:8]
            new_map[key] = {
                "nome": nome,
                "grupo": (ex.get("grupo") or ex.get("grupo_muscular") or ex.get("muscle_group") or "").strip() or None,
                "instrucoes": (ex.get("instrucoes") or ex.get("instructions") or "").strip() or None,
                "aliases": aliases,
            }

    for i, w in enumerate(workouts[:quantidade], start=1):
        if not isinstance(w, dict):
            continue
        nome = (w.get("nome") or w.get("nome_treino") or f"Treino {i}").strip()
        desc = (w.get("descricao") or "").strip() or None
        itens = w.get("exercicios") or []
        ex_clean = []
        used_here = set()
        for ex in itens:
            if not isinstance(ex, dict):
                continue
            ex_nome = (ex.get("nome") or ex.get("exercicio_nome") or "").strip()
            key = _norm(ex_nome)
            if not key or key in used_here:
                continue
            used_here.add(key)
            ex_clean.append({
                "nome": ex_nome,
                "series": _clean_series(ex.get("series"), 3),
                "reps": _clean_reps(ex.get("reps") or ex.get("repeticoes")),
                "observacao": str(ex.get("observacao") or ex.get("comentario") or "").strip()[:180],
            })
            if key not in allowed_norms and key not in new_map:
                new_map[key] = {
                    "nome": ex_nome,
                    "grupo": (ex.get("grupo") or ex.get("muscle_group") or "").strip() or None,
                    "instrucoes": None,
                    "aliases": [],
                }
        if len(ex_clean) < 4:
            continue
        sig = tuple(sorted(_norm(x["nome"]) for x in ex_clean))
        if sig in seen_workout_signatures:
            continue
        seen_workout_signatures.add(sig)
        cleaned.append({"nome": nome, "descricao": desc, "exercicios": ex_clean})

    if not cleaned:
        return {"type": "non_workout", "message": "Não consegui montar um treino válido. Tente novamente."}

    max_overlap = max((_workout_overlap_ratio(w, recent_workouts) for w in cleaned), default=0.0)
    result = {"type": "workouts", "workouts": cleaned, "new_exercises": list(new_map.values())}
    if max_overlap >= 0.70:
        result["_needs_regen"] = True
    return result


def ai_generate_workouts(
    pedido: str,
    perfil: Dict[str, Any],
    allowed_exercises: List[Dict[str, Any]],
    quantidade: int = 1,
    recent_workouts: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    model = os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip() or "gpt-4o-mini"
    quantidade = max(1, min(int(quantidade or 1), 10))
    recent_workouts = recent_workouts or []

    pedido = (pedido or "").strip()
    if not pedido and isinstance(perfil, dict):
        parts = []
        for label, key in [("objetivo", "objetivo"), ("nível", "nivel"), ("dias/semana", "dias_semana"), ("tempo", "tempo_min"), ("local", "local"), ("foco", "foco"), ("equipamentos", "equipamentos"), ("restrições", "restricoes"), ("divisão", "divisao")]:
            val = str(perfil.get(key) or "").strip()
            if val and val.lower() not in ("nao sei", "não sei"):
                parts.append(f"{label}: {val}")
        if parts:
            pedido = "Monte um treino com base nestes dados: " + "; ".join(parts)

    if _is_non_workout_request(pedido, perfil):
        return {"type": "non_workout", "message": "Posso te ajudar a montar treinos. Me diga objetivo, dias por semana, nível e equipamentos."}

    allowed_lines = []
    for e in allowed_exercises[:400]:
        nome = str(e.get("nome") or "").strip()
        if not nome:
            continue
        grupo = (e.get("grupo") or "")
        allowed_lines.append(f"- {nome}" + (f" (grupo: {grupo})" if grupo else ""))
    allowed_text = "\n".join(allowed_lines)

    perfil_clean = {k: v for k, v in (perfil or {}).items() if v not in (None, "", "Não sei", "nao_sei", "não sei")}
    history = _summarize_history(recent_workouts)
    history_text = json.dumps(history, ensure_ascii=False)

    system = """Você é um personal trainer excelente, criativo e prático. Monte treinos realmente bons, não genéricos.
OBJETIVO CENTRAL:
- Entregar treinos coerentes, seguros e com cara de personal experiente.
- Evitar repetir automaticamente os mesmos exercícios e a mesma estrutura dos treinos já existentes.
- Você PODE criar exercícios novos quando isso melhorar o treino.
REGRAS:
1) Use exercícios existentes quando fizer sentido, mas NÃO fique preso a eles.
2) Se o histórico recente já usou muito os mesmos exercícios, varie a seleção, a ordem, o implemento e o estímulo.
3) Só repita exatamente um exercício já muito usado quando ele for realmente a melhor escolha.
4) Se precisar de exercício novo, crie um nome bom em PT-BR e inclua esse exercício em new_exercises.
5) Não invente nomes cosméticos bobos. Se criar algo novo, que seja uma variação útil e plausível.
6) Para iniciante: simplicidade, menos volume e menos redundância.
7) Para intermediário/avançado: mais estratégia, mas sem exagero.
8) Aquecimento só quando fizer sentido; não exagere em séries de aquecimento por padrão.
9) Responda SOMENTE JSON válido.
10) Se a mensagem não for pedido de treino, devolva {"type":"non_workout","message":"..."}.
11) Para treino, devolva JSON com {"type":"workouts","workouts":[...],"new_exercises":[...]}.
12) Cada treino deve ter normalmente entre 5 e 9 exercícios, adaptando ao contexto.
13) Cada exercício do treino deve ter: nome, series, reps, observacao.
14) Cada item de new_exercises deve ter: nome, grupo, instrucoes, aliases.
15) IMPORTANTE: se gerar mais de um treino, eles devem ser claramente diferentes entre si e diferentes do histórico.
"""

    user = f"""PEDIDO DO USUÁRIO:
{pedido}

QUANTIDADE DE TREINOS: {quantidade}

PERFIL:
{json.dumps(perfil_clean, ensure_ascii=False)}

HISTÓRICO RECENTE DE TREINOS E EXERCÍCIOS (use para EVITAR REPETIÇÃO BURRA):
{history_text}

EXERCÍCIOS EXISTENTES NO APP:
{allowed_text}

Monte uma resposta variada, de boa qualidade, com lógica de personal.
Sempre pense: se eu já usei muito isso recentemente, que alternativa boa posso usar agora?
"""

    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]
    data = _safe_json_parse(_openai_chat(messages, model=model, temperature=0.85))
    result = _post_process_result(data, quantidade, allowed_exercises, recent_workouts)

    if result.get("type") == "workouts" and result.pop("_needs_regen", False):
        regen_user = user + (
            "\nREGENERE AGORA com mais diversidade. Evite repetir os exercícios dominantes do histórico. "
            "Se necessário, crie 1 a 3 exercícios novos realmente úteis e inclua em new_exercises."
        )
        regen_messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": regen_user},
        ]
        data2 = _safe_json_parse(_openai_chat(regen_messages, model=model, temperature=1.0))
        result2 = _post_process_result(data2, quantidade, allowed_exercises, recent_workouts)
        if result2.get("type") == "workouts":
            return result2
    return result
