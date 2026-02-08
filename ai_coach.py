import os
import json
import re
from typing import Any, Dict, List, Optional

import requests

OPENAI_API_BASE = "https://api.openai.com/v1"
DEFAULT_MODEL = os.environ.get("OPENAI_MODEL", "gpt-4o-mini")
REQ_TIMEOUT = float(os.environ.get("OPENAI_TIMEOUT_S", "20"))

class AIError(RuntimeError):
    pass

def _clean_text(s: str) -> str:
    s = (s or "").strip()
    s = re.sub(r"^```(?:json)?\s*", "", s)
    s = re.sub(r"\s*```$", "", s)
    return s.strip()

def _extract_json_fallback(text: str) -> Optional[dict]:
    t = _clean_text(text)
    if not t:
        return None
    start = t.find("{")
    if start == -1:
        return None
    depth = 0
    for i in range(start, len(t)):
        if t[i] == "{":
            depth += 1
        elif t[i] == "}":
            depth -= 1
            if depth == 0:
                chunk = t[start:i+1]
                try:
                    return json.loads(chunk)
                except Exception:
                    return None
    return None

def _chat_completions_json_schema(
    *,
    api_key: str,
    messages: List[Dict[str, str]],
    schema: Dict[str, Any],
    model: str = DEFAULT_MODEL,
    max_tokens: int = 2500,
    temperature: float = 0.2,
    user: Optional[str] = None,
) -> Dict[str, Any]:
    url = f"{OPENAI_API_BASE}/chat/completions"
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    payload: Dict[str, Any] = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "response_format": {
            "type": "json_schema",
            "json_schema": {
                "name": "workout_or_message",
                "description": "Either workouts JSON or a non-workout message JSON.",
                "schema": schema,
                "strict": True,
            },
        },
    }
    if user:
        payload["user"] = user

    r = requests.post(url, headers=headers, data=json.dumps(payload), timeout=REQ_TIMEOUT)
    if r.status_code >= 400:
        raise AIError(f"OpenAI error {r.status_code}: {r.text[:500]}")
    data = r.json()
    try:
        content = data["choices"][0]["message"]["content"]
    except Exception:
        raise AIError(f"Unexpected OpenAI response shape: {str(data)[:500]}")
    try:
        return json.loads(_clean_text(content))
    except Exception:
        obj = _extract_json_fallback(content)
        if obj is None:
            raise AIError("Model returned non-JSON output.")
        return obj

def build_personal_ai_schema() -> Dict[str, Any]:
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["type"],
        "properties": {
            "type": {"type": "string", "enum": ["workouts", "non_workout"]},
            "message": {"type": "string"},
            "workouts": {
                "type": "array",
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["nome", "descricao", "exercicios"],
                    "properties": {
                        "nome": {"type": "string"},
                        "descricao": {"type": "string"},
                        "exercicios": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "additionalProperties": False,
                                "required": ["nome", "series", "reps", "descanso_seg", "observacao"],
                                "properties": {
                                    "nome": {"type": "string"},
                                    "series": {"type": "integer", "minimum": 1, "maximum": 10},
                                    "reps": {"type": "string"},
                                    "descanso_seg": {"type": "integer", "minimum": 0, "maximum": 600},
                                    "observacao": {"type": "string"},
                                },
                            },
                        },
                    },
                },
            },
        },
        "allOf": [
            {"if": {"properties": {"type": {"const": "workouts"}}}, "then": {"required": ["workouts"]}},
            {"if": {"properties": {"type": {"const": "non_workout"}}}, "then": {"required": ["message"]}},
        ],
    }

def generate_personal_ai_response(
    *,
    user_id: str,
    free_text: str,
    n_workouts: int,
    profile: Dict[str, Any],
    allowed_exercise_names: List[str],
) -> Dict[str, Any]:
    api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not api_key:
        return {"type": "non_workout", "message": "Configuração pendente: faltou definir OPENAI_API_KEY no servidor."}

    n = max(1, min(int(n_workouts or 1), int(os.environ.get("IA_MAX_TREINOS", "10"))))
    cap = int(os.environ.get("IA_EXERCICIOS_PROMPT_CAP", "180"))
    allowed = allowed_exercise_names[:cap]

    def f(k: str) -> str:
        v = profile.get(k)
        return str(v) if v not in (None, "", []) else "não sei"

    profile_block = "\n".join([
        f"- idade: {f('idade')}",
        f"- altura_cm: {f('altura_cm')}",
        f"- peso_kg: {f('peso_kg')}",
        f"- gordura_percent: {f('gordura_percent')}",
        f"- objetivo: {f('objetivo')}",
        f"- nivel: {f('nivel')}",
        f"- dias_semana: {f('dias_semana')}",
        f"- tempo_min: {f('tempo_min')}",
        f"- local: {f('local_treino')}",
        f"- equipamentos: {f('equipamentos')}",
        f"- restricoes/lesoes: {f('restricoes')}",
        f"- preferencia_divisao: {f('divisao')}",
        f"- foco: {f('foco')}",
    ])

    instructions = (
        "Você é um personal trainer IA.\n"
        "Se o usuário NÃO estiver pedindo treino, responda type='non_workout' e uma mensagem curta.\n"
        "Se estiver pedindo treino, gere exatamente N treinos no array 'workouts'.\n"
        "Regras: use SOMENTE exercícios da lista ALLOWED_EXERCISES; não invente dados do perfil; pt-BR.\n"
    )

    user_prompt = (
        f"Usuário pediu (texto livre): {free_text}\n\n"
        f"N (quantidade de treinos a gerar): {n}\n\n"
        "Perfil do usuário:\n"
        f"{profile_block}\n\n"
        "ALLOWED_EXERCISES (nomes permitidos):\n"
        + "\n".join(f"- {name}" for name in allowed)
        + "\n"
    )

    schema = build_personal_ai_schema()
    messages = [{"role": "system", "content": instructions}, {"role": "user", "content": user_prompt}]

    try:
        result = _chat_completions_json_schema(
            api_key=api_key,
            messages=messages,
            schema=schema,
            max_tokens=int(os.environ.get("IA_MAX_OUTPUT_TOKENS", "2500")),
            temperature=float(os.environ.get("IA_TEMPERATURE", "0.2")),
            user=f"u_{user_id[:12]}",
        )
        if result.get("type") == "workouts":
            result["workouts"] = (result.get("workouts") or [])[:n]
        elif result.get("type") != "non_workout":
            return {"type": "non_workout", "message": "Não consegui entender seu pedido. Quer que eu monte um treino?"}
        return result
    except Exception as e:
        return {"type": "non_workout", "message": f"Falha ao gerar treino pela IA: {str(e)[:160]}"}
