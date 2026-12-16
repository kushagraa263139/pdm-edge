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
{"recommended_priority": one of ADVISORY|LOW|MEDIUM|HIGH|CRITICAL (never below the alarm severity given in analysis.severity),
 "summary": string (concise, actionable diagnosis and recommended action),
 "evidence": [{"statement": string, "source_tool": exact tool name from tools}],
 "hypotheses": [strings, each starting with "HYPOTHESIS (not confirmed):" or "ALTERNATIVE (not excluded):"],
 "suggested_inspection_steps": [strings, concrete physical inspection/maintenance steps],
 "uncertainty_and_limitations": string,
 "requires_immediate_shutdown": boolean (advisory only; MUST be false unless analysis.severity is HIGH or CRITICAL)}
Strict verification rules:
- Every evidence.source_tool MUST be an exact key present in the `tools` object (e.g. get_alarm_context, get_alarm_recordings, get_envelope_evidence, compare_models, get_score_trend, get_time_domain_trend, get_data_quality, get_alarm_history, get_maintenance_history, get_baseline_status, get_recommendation_history, search_knowledge).
- Every number in evidence[].statement (except 0, 1, 2, 3) MUST appear verbatim in the `tools` or `analysis` JSON.
- Never use the word "confirmed" in hypotheses except inside "not confirmed".
- Never claim to control or stop machinery; any maintenance work requires engineer authorisation."""


class ExternalLLM:
    def __init__(self):
        self.enabled = settings.EXTERNAL_LLM_ENABLED
        self.provider = settings.LLM_PROVIDER
        self.gemini_key = os.getenv("GEMINI_API_KEY", settings.GEMINI_API_KEY)
        self.openai_key = os.getenv("OPENAI_API_KEY", settings.OPENAI_API_KEY)

    def _has_key(self, key: str) -> bool:
        return bool(key and len(key.strip()) > 5)

    def route(self) -> Optional[str]:
        if not self.enabled:
            return None
        if self.provider == "gemini" and self._has_key(self.gemini_key):
            return "gemini"
        if self.provider == "openai" and self._has_key(self.openai_key):
            return "openai"
        if self.provider == "auto":
            if self._has_key(self.gemini_key):
                return "gemini"
            if self._has_key(self.openai_key):
                return "openai"
        return None

    def status(self) -> Dict:
        return {"external_llm_enabled": self.enabled, "provider": self.provider, "active_route": self.route(),
                "model": settings.OPENAI_MODEL_NAME if self.route() == "openai" else settings.LLM_MODEL_NAME,
                "gemini_key_configured": self._has_key(self.gemini_key),
                "openai_key_configured": self._has_key(self.openai_key)}

    def _call_json(self, route: str, system_prompt: str, payload: str) -> Dict:
        if route == "gemini":
            from google import genai
            client = genai.Client(api_key=self.gemini_key)
            resp = client.models.generate_content(
                model=settings.LLM_MODEL_NAME,
                contents=[system_prompt, payload],
                config={"response_mime_type": "application/json"},
            )
            return json.loads(resp.text)
        from openai import OpenAI
        client = OpenAI(api_key=self.openai_key)
        resp = client.chat.completions.create(
            model=settings.OPENAI_MODEL_NAME,
            response_format={"type": "json_object"},
            messages=[{"role": "system", "content": system_prompt}, {"role": "user", "content": payload}],
        )
        return json.loads(resp.choices[0].message.content)

    def draft(self, bundle: Dict) -> Dict:
        route = self.route()
        if route is None:
            raise RuntimeError("External LLM is not enabled/configured")
        prompt = json.dumps(bundle, default=str)[:60000]
        return self._call_json(route, SYSTEM_PROMPT, prompt)

    def summarize_resolution(self, context: Dict) -> str:
        route = self.route()
        if route is None:
            raise RuntimeError("External LLM is not enabled/configured")
        sys_p = (
            "You are a reliability-engineering assistant. An alarm condition has cleared back to normal. "
            "Write STRICT JSON: {\"note\": string} with a concise 1-2 sentence resolution summary citing only "
            "facts from the provided context, noting that engineer closure is still required."
        )
        res = self._call_json(route, sys_p, json.dumps(context, default=str)[:20000])
        return str(res.get("note", "")).strip()
