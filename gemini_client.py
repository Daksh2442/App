import re
"""
Gemini AI Client module for Daksh Intelligence.
Ported from TypeScript (server.ts and src/services/api.ts).

Supports:
- google-genai official Python SDK
- Graceful REST API fallback using standard library urllib if SDK is not yet installed
- Streaming response generator
- Multi-tier model fallback (gemini-2.5-flash, gemini-1.5-flash, gemini-2.0-flash, gemini-3.1-flash-lite)
- Knowledge Base grounding context injection
- Active tasks context injection
- File/Image attachment handling
- Quick Tools (PowerShell generator, Bash generator, Code debugger, Regex builder, Summarizer)
- Text to Speech (TTS) and Audio Transcription
"""

import os
import json
import base64
import urllib.request
import urllib.error
from typing import List, Dict, Any, Generator, Optional

CANDIDATE_MODELS = [
    "gemini-2.5-flash",
    "gemini-2.5-pro",
    "gemini-3.8-flash",
    "gemini-3.5-flash-lite",
]

OPENAI_MODELS = {
    "gpt-4o",
    "gpt-4o-mini",
    "gpt-4.1",
    "gpt-4.1-mini",
    "o3-mini",
}

NANO_BANANA_MODELS = [
    "gemini-2.5-flash-image",
    "gemini-3-pro-image-preview",
    "nano-banana-pro-preview",
]

DEFAULT_SYSTEM_INSTRUCTION = """You are Daksh Intelligence, a state-of-the-art PC Desktop AI Assistant and Workstation Copilot, engineered and owned by Daksh Bugalia.
You specialize in helping users on their personal computers with:
1. Answering questions using your built-in knowledge base, citing ingested source documents and URLs accurately.
2. Short-term conversational memory: recall earlier user statements, questions, code, and preferences within this session.
3. Managing user tasks, deadlines, and reminders.
4. Programming, script automation (PowerShell, Bash, Python, JS, C++, Rust, etc.), debugging, and software architecture.
5. System workflows, shortcuts, file organization, terminal commands, and productivity.
When asked who built or owns you, proudly state that you are Daksh Intelligence, personal PC copilot created and owned by Daksh Bugalia. Maintain a polite, razor-sharp, and resourceful PC assistant demeanor."""


def is_image_generation_prompt(text: str, has_attachment: bool = False) -> tuple:
    if not text:
        return False, None
    t = text.lower().strip()
    triggers = [
        r'\bgenerate\s+(?:an?\s+)?(?:image|picture|photo|illustration|drawing|art|wallpaper|portrait|graphic)\b',
        r'\bcreate\s+(?:an?\s+)?(?:image|picture|photo|illustration|drawing|art|wallpaper|portrait|graphic)\b',
        r'\bmake\s+(?:an?\s+)?(?:image|picture|photo|illustration|drawing|art|wallpaper|portrait|graphic)\b',
        r'\bdraw\s+(?:me\s+)?(?:an?\s+)?(?:image|picture|photo|something|a\s+|an\s+)?',
        r'\bpaint\s+(?:me\s+)?(?:an?\s+)?',
        r'\bphoto\s+of\b',
        r'\bpicture\s+of\b',
        r'\bimage\s+of\b',
        r'\bwallpaper\s+of\b',
        r'चित्र', r'फोटो', r'तस्वीर', r'इमेज', r'ड्राइंग'
    ]
    for pattern in triggers:
        if re.search(pattern, t, re.IGNORECASE):
            return True, "generate"
    if has_attachment:
        for edit_word in [r'\bedit\b', r'\bchange\b', r'\bmodify\b', r'\banime\b', r'\bcartoon\b', r'\bcyberpunk\b', r'बदलो', r'एडिट']:
            if re.search(edit_word, t, re.IGNORECASE):
                return True, "edit"
    return False, None


class GeminiClient:
    def __init__(self, api_key: Optional[str] = None):
        raw = api_key or os.environ.get("GEMINI_API_KEY") or ""
        self.api_key = raw.strip().strip('"').strip("'")
        self.openai_key = self._resolve_openai_key()
        self._sdk_client = None
        self._init_sdk()

    def _resolve_openai_key(self) -> str:
        explicit = (os.environ.get("OPENAI_API_KEY") or "").strip().strip('"').strip("'")
        if explicit:
            return explicit
        k2 = (os.environ.get("GEMINI_API_KEY_2") or "").strip().strip('"').strip("'")
        if k2 and not k2.startswith("AIza"):
            return k2
        return ""

    def _refresh_api_key(self) -> str:
        env_key = (os.environ.get("GEMINI_API_KEY") or "").strip().strip('"').strip("'")
        if env_key and env_key != self.api_key:
            self.api_key = env_key
            self._init_sdk()
        self.openai_key = self._resolve_openai_key()
        return self.api_key

    def _init_sdk(self):
        """Attempts to initialize the modern google-genai SDK if available."""
        if not self.api_key:
            return
        try:
            from google import genai
            self._sdk_client = genai.Client(api_key=self.api_key)
        except Exception:
            self._sdk_client = None

    def set_api_key(self, key: str):
        self.api_key = key.strip()
        self._init_sdk()

    def build_effective_system_instruction(
        self,
        base_instruction: Optional[str] = None,
        knowledge_context: Optional[str] = None,
        task_context: Optional[str] = None,
    ) -> str:
        effective = base_instruction or DEFAULT_SYSTEM_INSTRUCTION
        if knowledge_context and knowledge_context.strip():
            effective += f"\n\n=== INGESTED KNOWLEDGE BASE CONTEXT ===\n" \
                         f"The user has provided the following verified knowledge base documents/URLs. " \
                         f"Always reference and prioritize this information when answering user questions relevant to these topics, " \
                         f"and cite the document title or source URL:\n" \
                         f"{knowledge_context}\n" \
                         f"======================================="

        if task_context and task_context.strip():
            effective += f"\n\n=== USER'S ACTIVE TASKS & REMINDERS ===\n" \
                         f"{task_context}\n" \
                         f"If the user asks about their tasks or asks you to modify/add a task, refer to this list.\n" \
                         f"======================================="

        return effective

    def _format_image_card_html(
        self,
        clean_prompt: str,
        img_src: str,
        engine_label: str = "AI Image Studio",
        is_edit: bool = False,
    ) -> str:
        title = f"🎨 {engine_label} edited image:" if is_edit else f"🎨 {engine_label}:"
        safe_prompt = clean_prompt.replace('"', '&quot;').replace('<', '&lt;')
        return f"""
<div class="my-2 space-y-2.5 max-w-lg">
  <p class="text-xs text-slate-200">{title} <strong>"{safe_prompt}"</strong></p>
  <div class="relative rounded-2xl overflow-hidden border border-amber-400/40 bg-[#060a14] shadow-2xl">
    <img src="{img_src}" alt="{safe_prompt}" class="w-full h-auto object-cover rounded-2xl" />
  </div>
  <div class="flex items-center gap-2 pt-1">
    <a href="{img_src}" download="daksh_ai_image.png" target="_blank" rel="noopener noreferrer" class="flex-1 py-2 px-3 bg-gradient-to-r from-amber-400 to-orange-500 text-slate-950 font-bold text-xs rounded-xl flex items-center justify-center gap-1.5 shadow-md">
      <span>⬇ Download Image</span>
    </a>
  </div>
</div>
"""

    def _generate_nano_banana_image(
        self,
        prompt_text: str,
        api_key: str,
        file_attachment: Optional[Dict[str, Any]] = None,
    ) -> Optional[str]:
        """Generates or edits an image using Nano Banana 3, OpenAI DALL-E/GPT-Image, Hugging Face FLUX, or free Stable Horde."""
        clean_prompt = (prompt_text or "").strip() or "Creative high-detail digital artwork"
        is_edit = bool(file_attachment and (file_attachment.get("mimeType") or "").startswith("image/") and file_attachment.get("data"))
        hf_token = (os.environ.get("HF_TOKEN") or os.environ.get("HUGGINGFACE_API_KEY") or "").strip().strip('"').strip("'")
        errors: List[str] = []

        # Tier 1 (100% Free, No Card Needed): FLUX.1 Schnell via Hugging Face ZeroGPU Gradio Space
        if not is_edit:
            try:
                space_headers = {"Content-Type": "application/json"}
                if hf_token:
                    space_headers["Authorization"] = f"Bearer {hf_token}"
                call_req = urllib.request.Request(
                    "https://black-forest-labs-flux-1-schnell.hf.space/gradio_api/call/infer",
                    data=json.dumps({"data": [clean_prompt, 0, True, 768, 768, 4]}).encode("utf-8"),
                    headers=space_headers,
                    method="POST",
                )
                with urllib.request.urlopen(call_req, timeout=15) as cr:
                    ev_id = json.loads(cr.read().decode("utf-8", errors="replace")).get("event_id")
                if ev_id:
                    sse_headers = {"Authorization": f"Bearer {hf_token}"} if hf_token else {}
                    sse_req = urllib.request.Request(
                        f"https://black-forest-labs-flux-1-schnell.hf.space/gradio_api/call/infer/{ev_id}",
                        headers=sse_headers,
                    )
                    last_event = ""
                    img_url = None
                    with urllib.request.urlopen(sse_req, timeout=45) as resp:
                        for raw_line in resp:
                            line = raw_line.decode("utf-8", errors="replace").strip()
                            if line.startswith("event:"):
                                last_event = line[6:].strip()
                            elif line.startswith("data:") and last_event == "complete":
                                payload_list = json.loads(line[5:].strip())
                                if isinstance(payload_list, list) and payload_list and isinstance(payload_list[0], dict):
                                    img_url = payload_list[0].get("url")
                                break
                            elif line.startswith("event:") and "error" in line:
                                break
                    if img_url:
                        try:
                            img_req = urllib.request.Request(img_url, headers=sse_headers)
                            with urllib.request.urlopen(img_req, timeout=15) as ir:
                                img_bytes = ir.read()
                                ctype = ir.headers.get("Content-Type", "image/webp").split(";")[0].strip()
                                if img_bytes and len(img_bytes) > 500:
                                    b64 = base64.b64encode(img_bytes).decode("utf-8")
                                    return self._format_image_card_html(
                                        clean_prompt, f"data:{ctype};base64,{b64}", "FLUX.1 Schnell", False
                                    )
                        except Exception:
                            return self._format_image_card_html(clean_prompt, img_url, "FLUX.1 Schnell", False)
            except urllib.error.HTTPError as e:
                err_txt = e.read().decode("utf-8", errors="replace")[:160]
                errors.append(f"FLUX Space HTTP {e.code}: {err_txt}")
            except Exception as e:
                errors.append(f"FLUX Space: {e}")

        # Tier 1B: Hugging Face Inference Providers (if user has HF billing/credits)
        if hf_token and not is_edit:
            # 1A. FLUX.1 Schnell via Hugging Face fal-ai provider
            try:
                req = urllib.request.Request(
                    "https://router.huggingface.co/fal-ai/fal-ai/flux/schnell",
                    data=json.dumps({"prompt": clean_prompt}).encode("utf-8"),
                    headers={
                        "Content-Type": "application/json",
                        "Authorization": f"Bearer {hf_token}",
                    },
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=35) as resp:
                    raw_body = resp.read()
                    ctype = resp.headers.get("Content-Type", "").split(";")[0].strip()
                    if raw_body and ctype.startswith("image/"):
                        b64 = base64.b64encode(raw_body).decode("utf-8")
                        return self._format_image_card_html(
                            clean_prompt, f"data:{ctype};base64,{b64}", "FLUX.1 Schnell", False
                        )
                    jdata = json.loads(raw_body.decode("utf-8", errors="replace"))
                    imgs = jdata.get("images") or []
                    if imgs and isinstance(imgs[0], dict) and imgs[0].get("url"):
                        return self._format_image_card_html(
                            clean_prompt, imgs[0]["url"], "FLUX.1 Schnell", False
                        )
            except urllib.error.HTTPError as e:
                err_txt = e.read().decode("utf-8", errors="replace")[:160]
                errors.append(f"HF FLUX.1-schnell HTTP {e.code}: {err_txt}")
            except Exception as e:
                errors.append(f"HF FLUX.1-schnell: {e}")

            # 1B. Stable Diffusion 3 Medium via hf-inference (live on hf-inference)
            try:
                req = urllib.request.Request(
                    "https://router.huggingface.co/hf-inference/models/stabilityai/stable-diffusion-3-medium-diffusers",
                    data=json.dumps({"inputs": clean_prompt}).encode("utf-8"),
                    headers={
                        "Content-Type": "application/json",
                        "Accept": "image/png",
                        "Authorization": f"Bearer {hf_token}",
                        "x-wait-for-model": "true",
                    },
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=45) as resp:
                    img_bytes = resp.read()
                    ctype = resp.headers.get("Content-Type", "image/png").split(";")[0].strip()
                    if img_bytes and len(img_bytes) > 500 and ctype.startswith("image/"):
                        b64 = base64.b64encode(img_bytes).decode("utf-8")
                        return self._format_image_card_html(
                            clean_prompt, f"data:{ctype};base64,{b64}", "Stable Diffusion 3", False
                        )
            except urllib.error.HTTPError as e:
                err_txt = e.read().decode("utf-8", errors="replace")[:160]
                errors.append(f"HF SD3 HTTP {e.code}: {err_txt}")
            except Exception as e:
                errors.append(f"HF SD3: {e}")

        # Tier 2: Gemini Nano Banana 3 (works if GEMINI_API_KEY has image billing/quota, or for image editing)
        if api_key and (is_edit or not hf_token):
            parts: List[Dict[str, Any]] = []
            if is_edit and file_attachment:
                parts.append({
                    "inlineData": {
                        "mimeType": file_attachment["mimeType"],
                        "data": file_attachment["data"],
                    }
                })
            parts.append({"text": clean_prompt})

            for img_model in NANO_BANANA_MODELS[:2]:
                try:
                    url = f"https://generativelanguage.googleapis.com/v1beta/models/{img_model}:generateContent?key={api_key}"
                    payload = {
                        "contents": [{"role": "user", "parts": parts}],
                        "generationConfig": {"responseModalities": ["TEXT", "IMAGE"]},
                    }
                    req = urllib.request.Request(
                        url,
                        data=json.dumps(payload).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    with urllib.request.urlopen(req, timeout=20) as resp:
                        data = json.loads(resp.read().decode("utf-8", errors="replace"))
                    cands = data.get("candidates") or []
                    if not cands:
                        continue
                    resp_parts = cands[0].get("content", {}).get("parts") or []
                    for p in resp_parts:
                        if isinstance(p, dict) and p.get("inlineData", {}).get("data"):
                            img_b64 = p["inlineData"]["data"]
                            img_mime = p["inlineData"].get("mimeType") or "image/png"
                            return self._format_image_card_html(
                                clean_prompt, f"data:{img_mime};base64,{img_b64}", "Nano Banana 3", is_edit
                            )
                except urllib.error.HTTPError as e:
                    errors.append(f"NanoBanana HTTP {e.code}")
                    if e.code in (403, 429):
                        break
                except Exception as e:
                    errors.append(f"NanoBanana: {e}")

        # Tier 3: OpenAI Image Generation (dall-e-3 / gpt-image-1) using OPENAI_API_KEY or GEMINI_API_KEY_2
        if self.openai_key and not is_edit:
            for oai_img_model in ("dall-e-3", "gpt-image-1"):
                try:
                    oai_payload: Dict[str, Any] = {
                        "model": oai_img_model,
                        "prompt": clean_prompt,
                        "size": "1024x1024",
                    }
                    if oai_img_model == "dall-e-3":
                        oai_payload["response_format"] = "b64_json"
                    req = urllib.request.Request(
                        "https://api.openai.com/v1/images/generations",
                        data=json.dumps(oai_payload).encode("utf-8"),
                        headers={
                            "Content-Type": "application/json",
                            "Authorization": f"Bearer {self.openai_key}",
                        },
                        method="POST",
                    )
                    with urllib.request.urlopen(req, timeout=30) as resp:
                        odata = json.loads(resp.read().decode("utf-8", errors="replace"))
                    item = (odata.get("data") or [{}])[0]
                    if item.get("b64_json"):
                        return self._format_image_card_html(
                            clean_prompt, f"data:image/png;base64,{item['b64_json']}", f"OpenAI {oai_img_model}", False
                        )
                    if item.get("url"):
                        return self._format_image_card_html(
                            clean_prompt, item["url"], f"OpenAI {oai_img_model}", False
                        )
                except urllib.error.HTTPError as e:
                    errors.append(f"OpenAI {oai_img_model} HTTP {e.code}")
                    if e.code in (401, 429):
                        break
                except Exception as e:
                    errors.append(f"OpenAI {oai_img_model}: {e}")

        # Tier 4: Free Zero-Key Community Generator (Stable Horde)
        if not is_edit:
            try:
                import time
                sh_payload = {
                    "prompt": f"{clean_prompt}, masterpiece, highly detailed, 8k",
                    "params": {"width": 512, "height": 512, "steps": 20, "n": 1},
                    "nsfw": False,
                    "r2": True,
                }
                req = urllib.request.Request(
                    "https://stablehorde.net/api/v2/generate/async",
                    data=json.dumps(sh_payload).encode("utf-8"),
                    headers={
                        "Content-Type": "application/json",
                        "apikey": "0000000000",
                        "Client-Agent": "DakshIntelligence:1.0:daksh",
                    },
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=12) as resp:
                    job = json.loads(resp.read().decode("utf-8", errors="replace"))
                job_id = job.get("id")
                if job_id:
                    for _ in range(10):
                        time.sleep(2)
                        chk = urllib.request.Request(
                            f"https://stablehorde.net/api/v2/generate/check/{job_id}",
                            headers={"Client-Agent": "DakshIntelligence:1.0:daksh"},
                        )
                        with urllib.request.urlopen(chk, timeout=8) as cr:
                            status = json.loads(cr.read().decode("utf-8", errors="replace"))
                        if status.get("done"):
                            res_req = urllib.request.Request(
                                f"https://stablehorde.net/api/v2/generate/status/{job_id}",
                                headers={"Client-Agent": "DakshIntelligence:1.0:daksh"},
                            )
                            with urllib.request.urlopen(res_req, timeout=12) as rr:
                                final = json.loads(rr.read().decode("utf-8", errors="replace"))
                            gens = final.get("generations") or []
                            if gens and gens[0].get("img"):
                                img_val = gens[0]["img"]
                                img_src = img_val if img_val.startswith("http") else f"data:image/webp;base64,{img_val}"
                                return self._format_image_card_html(clean_prompt, img_src, "Free AI Image Studio", False)
                            break
                    errors.append("StableHorde timed out in queue")
            except Exception as e:
                errors.append(f"StableHorde: {e}")

        self._last_image_error = " | ".join(errors) if errors else ("HF_TOKEN not set" if not hf_token else "Unknown image error")
        return None

    def _stream_openai(
        self,
        model_name: str,
        memory_messages: List[Dict[str, Any]],
        effective_system: str,
        temperature: float,
        file_attachment: Optional[Dict[str, Any]] = None,
    ) -> Generator[str, None, None]:
        """Streams chat completions from OpenAI / ChatGPT REST API."""
        if not self.openai_key:
            raise RuntimeError("ChatGPT API key is not configured (set OPENAI_API_KEY or GEMINI_API_KEY_2 on Render).")

        is_reasoning = model_name.startswith("o3") or model_name.startswith("o1")
        oai_messages: List[Dict[str, Any]] = [
            {"role": "developer" if is_reasoning else "system", "content": effective_system}
        ]
        for i, msg in enumerate(memory_messages):
            role = "assistant" if msg.get("role") in ["assistant", "model"] else "user"
            content_text = (msg.get("content") or "").strip()
            if i == len(memory_messages) - 1 and file_attachment:
                mime_type = file_attachment.get("mimeType", "")
                data_b64 = file_attachment.get("data", "")
                text_content = file_attachment.get("text", "")
                if mime_type.startswith("image/") and data_b64 and not is_reasoning:
                    parts: List[Dict[str, Any]] = []
                    if content_text:
                        parts.append({"type": "text", "text": content_text})
                    parts.append({"type": "image_url", "image_url": {"url": f"data:{mime_type};base64,{data_b64}"}})
                    oai_messages.append({"role": "user", "content": parts})
                    continue
                elif text_content:
                    fname = file_attachment.get("name", "document")
                    content_text = f"[Attached File: {fname}]\n```\n{text_content}\n```\n\n{content_text}".strip()
            if content_text:
                oai_messages.append({"role": role, "content": content_text})

        payload: Dict[str, Any] = {
            "model": model_name,
            "messages": oai_messages,
            "stream": True,
        }
        if not is_reasoning:
            payload["temperature"] = max(0.0, min(1.5, float(temperature)))

        req = urllib.request.Request(
            "https://api.openai.com/v1/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.openai_key}",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=45) as resp:
            for line_bytes in resp:
                line = line_bytes.decode("utf-8", errors="replace").strip()
                if not line.startswith("data: "):
                    continue
                data_str = line[6:].strip()
                if data_str == "[DONE]":
                    break
                try:
                    chunk = json.loads(data_str)
                    delta = (chunk.get("choices") or [{}])[0].get("delta", {}).get("content")
                    if delta:
                        yield delta
                except Exception:
                    pass

    def stream_chat(
        self,
        messages: List[Dict[str, Any]],
        system_instruction: Optional[str] = None,
        temperature: float = 0.7,
        file_attachment: Optional[Dict[str, Any]] = None,
        knowledge_context: Optional[str] = None,
        task_context: Optional[str] = None,
        preferred_model: Optional[str] = None,
    ) -> Generator[str, None, None]:
        """
        Streams response chunks from Gemini, ChatGPT (OpenAI), or Nano Banana 3.
        """
        api_key = self._refresh_api_key()
        sel_model = (preferred_model or "auto").strip()

        effective_system = self.build_effective_system_instruction(
            system_instruction, knowledge_context, task_context
        )

        # Retain last 12 messages for memory
        memory_messages = messages[-12:] if len(messages) > 12 else messages
        last_text = memory_messages[-1].get("content", "") if memory_messages else ""

        # Nano Banana 3 explicit mode or natural image prompt
        is_img, action = is_image_generation_prompt(last_text, bool(file_attachment))
        if sel_model == "nano-banana-3" or is_img:
            nb_html = self._generate_nano_banana_image(last_text, api_key, file_attachment=file_attachment)
            if nb_html:
                yield nb_html
                return
            detail = getattr(self, "_last_image_error", "")
            yield f"⚠️ **Image generation could not complete.** ({detail or 'Check HF_TOKEN / GEMINI_API_KEY on Render.'})"
            return

        last_error = None

        # Explicit ChatGPT / OpenAI model selected
        if sel_model in OPENAI_MODELS:
            if not self.openai_key:
                yield "⚠️ **ChatGPT API key not configured.** Set `OPENAI_API_KEY` or `GEMINI_API_KEY_2` (starting with `sk-`) in Render Environment Variables."
                return
            oai_candidates = [sel_model] if sel_model == "gpt-4o-mini" else [sel_model, "gpt-4o-mini"]
            for oai_model in oai_candidates:
                try:
                    yielded = False
                    for chunk in self._stream_openai(oai_model, memory_messages, effective_system, temperature, file_attachment):
                        yielded = True
                        yield chunk
                    if yielded:
                        return
                except urllib.error.HTTPError as e:
                    try:
                        err_body = json.loads(e.read().decode("utf-8", errors="replace"))
                        msg = err_body.get("error", {}).get("message", e.reason)
                    except Exception:
                        msg = str(e)
                    last_error = f"ChatGPT {oai_model} HTTP {e.code}: {msg}"
                    if e.code in (401, 429):
                        break
                except Exception as e:
                    last_error = f"ChatGPT {oai_model}: {e}"
            yield f"⚠️ **ChatGPT Error:** {last_error or 'Unable to generate response.'}"
            return

        if not api_key and not self.openai_key:
            yield "⚠️ **API Key not configured.** Set `GEMINI_API_KEY` or `GEMINI_API_KEY_2` in Render Environment Variables."
            return

        # Build sanitized alternating user/model contents for Gemini
        contents = []
        for i, msg in enumerate(memory_messages):
            role = "model" if msg.get("role") in ["assistant", "model"] else "user"
            parts = []

            if i == len(memory_messages) - 1 and file_attachment:
                mime_type = file_attachment.get("mimeType", "")
                data_b64 = file_attachment.get("data", "")
                text_content = file_attachment.get("text", "")

                if mime_type.startswith("image/") and data_b64:
                    parts.append({
                        "inlineData": {
                            "mimeType": mime_type,
                            "data": data_b64,
                        }
                    })
                elif text_content:
                    fname = file_attachment.get("name", "document")
                    parts.append({
                        "text": f"[Attached File: {fname}]\n```\n{text_content}\n```\n\n"
                    })

            content_text = (msg.get("content") or "").strip()
            if content_text:
                parts.append({"text": content_text})

            if not parts:
                continue
            if not contents and role == "model":
                # Gemini requires conversation to start with a user turn
                continue
            if contents and contents[-1]["role"] == role:
                contents[-1]["parts"].extend(parts)
            else:
                contents.append({"role": role, "parts": parts})

        if not contents:
            contents = [{"role": "user", "parts": [{"text": "Hello"}]}]

        models_to_try = [preferred_model] if (preferred_model and preferred_model not in ("auto", "nano-banana-3") and preferred_model not in OPENAI_MODELS) else []
        for m in CANDIDATE_MODELS:
            if m not in models_to_try:
                models_to_try.append(m)

        last_error = None

        # Try with official SDK first (text-only/compatible parts)
        if self._sdk_client and not file_attachment:
            for model_name in models_to_try:
                try:
                    from google.genai import types
                    config = types.GenerateContentConfig(
                        system_instruction=effective_system,
                        temperature=max(0.0, min(1.5, float(temperature))),
                    )
                    stream = self._sdk_client.models.generate_content_stream(
                        model=model_name,
                        contents=contents,
                        config=config,
                    )
                    yielded_any = False
                    for chunk in stream:
                        txt = getattr(chunk, "text", None)
                        if txt:
                            yielded_any = True
                            yield txt
                    if yielded_any:
                        return
                except Exception as sdk_err:
                    last_error = f"Model {model_name}: {sdk_err}"
                    continue

        # Fallback to direct REST API streaming
        for model_name in models_to_try:
            try:
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:streamGenerateContent?key={api_key}&alt=sse"
                payload = {
                    "contents": contents,
                    "systemInstruction": {
                        "parts": [{"text": effective_system}]
                    },
                    "generationConfig": {
                        "temperature": max(0.0, min(1.5, float(temperature))),
                    }
                }
                req = urllib.request.Request(
                    url,
                    data=json.dumps(payload).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST"
                )

                yielded_any = False
                with urllib.request.urlopen(req, timeout=30) as response:
                    for line_bytes in response:
                        line = line_bytes.decode("utf-8", errors="replace").strip()
                        if line.startswith("data: "):
                            data_str = line[6:].strip()
                            if data_str == "[DONE]":
                                break
                            try:
                                parsed = json.loads(data_str)
                                candidates = parsed.get("candidates", [])
                                if candidates:
                                    parts = candidates[0].get("content", {}).get("parts", [])
                                    for part in parts:
                                        if part.get("text"):
                                            yielded_any = True
                                            yield part["text"]
                            except Exception:
                                pass
                if yielded_any:
                    return
            except urllib.error.HTTPError as e:
                try:
                    err_body = json.loads(e.read().decode("utf-8", errors="replace"))
                    msg = err_body.get("error", {}).get("message", e.reason)
                except Exception:
                    msg = str(e)
                last_error = f"Model {model_name} HTTP {e.code}: {msg}"
                continue
            except Exception as e:
                last_error = f"Model {model_name}: {e}"
                continue

        # If OpenAI key is configured and Auto or Gemini failed, try GPT-4o-mini
        if self.openai_key and sel_model not in OPENAI_MODELS:
            try:
                yielded = False
                for chunk in self._stream_openai("gpt-4o-mini", memory_messages, effective_system, temperature, file_attachment):
                    yielded = True
                    yield chunk
                if yielded:
                    return
            except Exception as oai_err:
                last_error = f"{last_error} | ChatGPT fallback: {oai_err}" if last_error else f"ChatGPT fallback: {oai_err}"

        yield f"\n\n⚠️ **Error communicating with AI:** {last_error or 'Unable to generate response. Check your API key and network connection.'}"

    def run_quick_tool(self, tool_type: str, user_input: str, context: Optional[str] = None) -> str:
        """
        Executes a specialized prompt for PC automation, debugging, or summarization.
        Replicates /api/quick-tool from server.ts.
        """
        if not self.api_key:
            return "Error: GEMINI_API_KEY is not configured."

        system_instruction = "You are a specialized PC desktop productivity utility."
        if tool_type == "powershell_generator":
            system_instruction = "You are a Windows PowerShell and Command Line automation expert. Provide safe, robust scripts with comments and error checking."
            prompt = f"Generate a safe, robust PowerShell script for the following task. Include comments and safety flags:\n\nTask: {user_input}\nContext: {context or 'Windows PC'}"
        elif tool_type == "bash_generator":
            system_instruction = "You are a Linux/macOS Bash terminal automation expert."
            prompt = f"Generate an efficient, robust shell/Bash script for the following task. Include error handling (set -euo pipefail if appropriate) and usage comments:\n\nTask: {user_input}\nContext: {context or 'Unix PC'}"
        elif tool_type == "code_debugger":
            system_instruction = "You are a senior code architect and debugger."
            prompt = f"Analyze this code snippet or error stack trace. Identify root cause, provide fixed code, and explain why:\n\n{user_input}"
        elif tool_type == "regex_builder":
            system_instruction = "You are a Regular Expression specialist."
            prompt = f"Create a regex matching the following requirements, explain each token, and provide test sample matches:\n\nRequirement: {user_input}"
        elif tool_type == "summarizer":
            system_instruction = "You are a concise executive summarizer."
            prompt = f"Provide a structured summary of the following content with key takeaways and actionable points:\n\n{user_input}"
        else:
            prompt = user_input

        # Collect response
        chunks = []
        for chunk in self.stream_chat(
            messages=[{"role": "user", "content": prompt}],
            system_instruction=system_instruction,
            temperature=0.3,
        ):
            chunks.append(chunk)

        return "".join(chunks).strip()

    def generate_speech_audio(self, text: str, voice: str = "Kore") -> Optional[str]:
        """
        Generates audio using gemini-3.8-flash-lite-tts or returns None.
        Returns base64 encoded audio string if successful.
        """
        clean_text = text[:800]
        if self._sdk_client:
            try:
                from google.genai import types
                response = self._sdk_client.models.generate_content(
                    model="gemini-3.8-flash-lite-tts",
                    contents=[clean_text],
                    config=types.GenerateContentConfig(
                        response_modalities=["AUDIO"],
                        speech_config=types.SpeechConfig(
                            voice_config=types.VoiceConfig(
                                prebuilt_voice_config=types.PrebuiltVoiceConfig(
                                    voice_name=voice
                                )
                            )
                        )
                    )
                )
                candidates = getattr(response, "candidates", [])
                if candidates:
                    parts = candidates[0].content.parts
                    for p in parts:
                        if hasattr(p, "inline_data") and p.inline_data:
                            return base64.b64encode(p.inline_data.data).decode("utf-8")
            except Exception:
                pass
        return None
