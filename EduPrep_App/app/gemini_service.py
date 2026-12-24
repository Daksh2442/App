import os
from typing import Any
import httpx

CANDIDATE_MODELS = [
    "gemini-3.5-flash-lite",
    "gemini-3.8-flash",
    "gemini-2.5-flash",
    "gemini-2.5-flash-lite",
]

TUTOR_MODES = {
    "general": {
        "id": "general",
        "displayName": "Daksh AI Mentor",
        "modelName": os.getenv("GEMINI_MODEL_GENERAL", "gemini-3.5-flash-lite"),
        "tag": "Balanced",
        "description": "Comprehensive step-by-step explanations & board exam guidance",
        "temperature": 0.7,
    },
    "fast": {
        "id": "fast",
        "displayName": "Quick Doubts",
        "modelName": os.getenv("GEMINI_MODEL_FAST", "gemini-3.5-flash-lite"),
        "tag": "Fast",
        "description": "Instant definitions, quick facts & speedy doubt resolutions",
        "temperature": 0.6,
    },
    "complex": {
        "id": "complex",
        "displayName": "Deep Analysis",
        "modelName": os.getenv("GEMINI_MODEL_COMPLEX", "gemini-3.8-flash"),
        "tag": "Deep Reasoning",
        "description": "Complex derivations, tough numericals & advanced conceptual synthesis",
        "temperature": 0.4,
    },
}

CLASS_LABELS = {
    "class_10": ("Class 10", "Secondary Board"),
    "class_11": ("Class 11", "Senior Secondary"),
    "class_12": ("Class 12", "Senior Board & Entrances"),
}


def _sanitize_contents(history: list[dict[str, str]], user_message: str) -> list[dict[str, Any]]:
    contents: list[dict[str, Any]] = []
    for msg in history[-10:]:
        text = (msg.get("text") or "").strip()
        if not text:
            continue
        role = "user" if msg.get("sender") == "user" else "model"
        if not contents and role == "model":
            continue
        if contents and contents[-1]["role"] == role:
            contents[-1]["parts"].append({"text": text})
        else:
            contents.append({"role": role, "parts": [{"text": text}]})

    clean_user = (user_message or "").strip() or "Hello"
    if contents and contents[-1]["role"] == "user":
        contents[-1]["parts"].append({"text": clean_user})
    else:
        contents.append({"role": "user", "parts": [{"text": clean_user}]})
    return contents


async def ask_daksh_tutor(
    user_message: str,
    history: list[dict[str, str]],
    class_id: str = "class_10",
    tutor_mode: str = "general",
) -> dict[str, Any]:
    """Send a multi-turn tutoring request to Gemini REST API with model auto-discovery and fallback."""
    api_key = os.getenv("GEMINI_API_KEY", "").strip().strip('"').strip("'")
    mode_cfg = TUTOR_MODES.get(tutor_mode, TUTOR_MODES["general"])
    class_name, level_tag = CLASS_LABELS.get(class_id, ("Class 10", "Secondary Board"))

    system_instruction = (
        f"You are Daksh, an expert, enthusiastic and patient academic tutor and exam preparation mentor "
        f"for students in {class_name} ({level_tag}).\n"
        "The student is actively preparing for school and board examinations in core subjects including "
        "Physics, Chemistry, Mathematics, Biology, Social Science, English, and Computer Science.\n\n"
        "Your guidelines:\n"
        f"1. Always tailor your explanations to the {class_name} syllabus level (e.g. NCERT / CBSE curriculum).\n"
        "2. Structure your responses with clear headings, bullet points, and numbered steps.\n"
        "3. When explaining numerical problems or derivations, clearly show:\n"
        "   - Given variables and values\n"
        "   - Applicable formulas and physical laws\n"
        "   - Step-by-step algebraic substitution\n"
        "   - Final answer with proper SI units\n"
        "4. For subjective questions, highlight key keywords that examiners award marks for.\n"
        "5. Highlight common student pitfalls and board exam tips where relevant.\n"
        "6. Maintain an encouraging, motivating tone. Be concise, mathematically accurate, and avoid unnecessary fluff."
    )

    contents = _sanitize_contents(history, user_message)
    last_error = ""

    async with httpx.AsyncClient(timeout=45.0) as client:
        if api_key and api_key != "MY_GEMINI_API_KEY":
            models_to_try = [mode_cfg["modelName"]]
            for m in CANDIDATE_MODELS:
                if m not in models_to_try:
                    models_to_try.append(m)

            # Auto-discover active generateContent models on this key
            try:
                lr = await client.get(f"https://generativelanguage.googleapis.com/v1beta/models?key={api_key}", timeout=8.0)
                if lr.status_code == 200:
                    for mod in lr.json().get("models", []):
                        mname = (mod.get("name") or "").replace("models/", "")
                        methods = mod.get("supportedGenerationMethods") or []
                        if (
                            mname.startswith("gemini-")
                            and "generateContent" in methods
                            and "tts" not in mname
                            and "image" not in mname
                            and "embedding" not in mname
                            and mname not in models_to_try
                        ):
                            models_to_try.append(mname)
            except Exception:
                pass

            payload = {
                "systemInstruction": {"parts": [{"text": system_instruction}]},
                "contents": contents,
                "generationConfig": {
                    "temperature": mode_cfg["temperature"],
                    "topP": 0.95,
                },
            }

            for model_name in models_to_try:
                try:
                    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent?key={api_key}"
                    resp = await client.post(url, json=payload)
                    if resp.status_code != 200:
                        try:
                            err_msg = resp.json().get("error", {}).get("message", f"HTTP {resp.status_code}")
                        except Exception:
                            err_msg = f"HTTP {resp.status_code}"
                        last_error = f"{model_name}: {err_msg}"
                        continue

                    data = resp.json()
                    candidates = data.get("candidates") or []
                    if not candidates:
                        continue
                    parts = candidates[0].get("content", {}).get("parts") or []
                    reply_text = "".join(p.get("text", "") for p in parts if isinstance(p, dict)).strip()
                    if reply_text:
                        return {
                            "configured": True,
                            "modelUsed": model_name,
                            "reply": reply_text,
                        }
                except Exception as exc:
                    last_error = f"{model_name}: {exc}"
                    continue

        # Fallback to Pollinations AI so Daksh AI Tutor never leaves the student stuck
        try:
            fb_messages = [{"role": "system", "content": system_instruction}]
            for msg in history[-10:]:
                txt = (msg.get("text") or "").strip()
                if txt:
                    fb_messages.append({
                        "role": "user" if msg.get("sender") == "user" else "assistant",
                        "content": txt,
                    })
            fb_messages.append({"role": "user", "content": (user_message or "").strip() or "Hello"})
            fb_resp = await client.post(
                "https://text.pollinations.ai/",
                json={"messages": fb_messages, "model": "openai"},
                headers={"Content-Type": "application/json", "User-Agent": "Mozilla/5.0"},
                timeout=30.0,
            )
            if fb_resp.status_code == 200 and fb_resp.text.strip():
                return {
                    "configured": True,
                    "modelUsed": "daksh-ai-fallback",
                    "reply": fb_resp.text.strip(),
                }
        except Exception:
            pass

    if not api_key or api_key == "MY_GEMINI_API_KEY":
        return {
            "configured": False,
            "modelUsed": "none",
            "reply": (
                "Daksh AI Tutor is not configured yet on this server. "
                "Set the `GEMINI_API_KEY` environment variable to enable live Gemini responses."
            ),
        }

    raise RuntimeError(f"Gemini API Error: {last_error or 'Unable to reach AI service.'}")
