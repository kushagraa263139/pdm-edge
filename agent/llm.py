"""
Optional external LLM drafting (opt-in only)
============================================
Used ONLY when EXTERNAL_LLM_ENABLED=true AND LLM_PROVIDER is 'gemini' or 'openai'
AND the matching API key is set. Otherwise `route()` returns None and nothing leaves
the edge. The LLM receives the tool outputs and analysis the agent already gathered and
must return the same JSON structure as the offline composer; its draft then goes
through the same verifier.
"""

from __future__ import annotations

import json
import os
from typing import Dict, Optional

from config.settings import settings

SYSTEM_PROMPT = """You are a reliability-engineering assistant inside an industrial predictive-maintenance system.
You receive (1) the outputs of read-only investigation tools and (2) a deterministic analysis of them.
Write a maintenance recommendation as STRICT JSON with exactly these keys:
{"recommended_priority": one of ADVISORY|LOW|MEDIUM|HIGH|CRITICAL (never below the alarm severity given),
 "summary": string,
 "evidence": [{"statement": string, "source_tool": name of the tool whose output supports it}],
 "hypotheses": [strings, each starting with "HYPOTHESIS (not confirmed):" or "ALTERNATIVE (not excluded):"],
 "suggested_inspection_steps": [strings],
 "uncertainty_and_limitations": string,
 "requires_immediate_shutdown": boolean (advisory only; the system never actuates equipment)}
Rules: only cite numbers that appear in the tool outputs or analysis; separate measured facts (evidence) from
hypotheses; never claim to control or stop machinery; any maintenance work requires engineer authorisation."""


class ExternalLLM:
    def __init__(self):
        self.enabled = settings.EXTERNAL_LLM_ENABLED
        self.provider = settings.LLM_PROVIDER
        self.gemini_key = os.getenv("GEMINI_API_KEY", settings.GEMINI_API_KEY)
        self.openai_key = os.getenv("OPENAI_API_KEY", settings.OPENAI_API_KEY)

    def route(self) -> Optional[str]:
        if not self.enabled:
            return None
        if self.provider == "gemini" and self.gemini_key and len(self.gemini_key.strip()) > 5:
            return "gemini"
        if self.provider == "openai" and self.openai_key and len(self.openai_key.strip()) > 5:
            return "openai"
        return None

    def status(self) -> Dict:
        return {"external_llm_enabled": self.enabled, "provider": self.provider, "active_route": self.route(),
                "gemini_key_configured": bool(self.gemini_key and len(self.gemini_key.strip()) > 5),
                "openai_key_configured": bool(self.openai_key and len(self.openai_key.strip()) > 5)}

    def draft(self, bundle: Dict) -> Dict:
        route = self.route()
        if route is None:
            raise RuntimeError("External LLM is not enabled/configured")
        prompt = json.dumps(bundle, default=str)[:60000]
        if route == "gemini":
            from google import genai
            client = genai.Client(api_key=self.gemini_key)
            resp = client.models.generate_content(model=settings.LLM_MODEL_NAME, contents=[SYSTEM_PROMPT, prompt],
                                                  config={"response_mime_type": "application/json"})
            return json.loads(resp.text)
        from openai import OpenAI
        client = OpenAI(api_key=self.openai_key)
        resp = client.chat.completions.create(model=settings.OPENAI_MODEL_NAME, response_format={"type": "json_object"},
                                              messages=[{"role": "system", "content": SYSTEM_PROMPT},
                                                        {"role": "user", "content": prompt}])
        return json.loads(resp.choices[0].message.content)
