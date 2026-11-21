"""
AI Maintenance Agent Service
============================
Generates structured maintenance recommendations using LLM APIs (Gemini / OpenAI)
with automatic fallback to the deterministic engineering engine.
"""

import os
import json
import logging
from config.clock import utc_now_iso
from typing import Optional, Dict, Any
from datetime import datetime
import uuid
from config.settings import settings
from agent.schemas import AnomalyEvent, MaintenanceRecommendation
from agent.fallback_engine import DeterministicFallbackEngine

logger = logging.getLogger(__name__)

PRIORITY_RANK = {"ADVISORY": 0, "LOW": 1, "MEDIUM": 2, "HIGH": 3, "CRITICAL": 4}


SYSTEM_PROMPT = """You are an Industrial Predictive Maintenance and Reliability Engineering Assistant for an industrial pump rolling-element bearing.

You will receive an AnomalyEvent containing:
- Machine ID and Asset ID
- Continuous Anomaly Score (threshold = 0.0, higher means more anomalous)
- Time-domain vibration features: RMS, Pearson Kurtosis (Gaussian baseline ~3.0), Crest Factor, Peak-to-Peak amplitude
- Operating rotational speed (RPM)
- Available context: The unsupervised model detects deviations from a healthy post-replacement baseline.

Your duties:
1. Explain why this specific anomaly score and feature pattern warrants attention.
2. Summarize the concrete vibration evidence (distinguish measured facts from hypotheses).
3. Recommend an appropriate maintenance priority (choose strictly from: "LOW", "MEDIUM", "HIGH", "CRITICAL", "ADVISORY").
4. Provide a numbered list of realistic, non-intrusive physical inspection steps.
5. Clearly document uncertainty and limitations (e.g. unsupervised models flag statistical anomalies, not specific kinematic failure modes like inner raceway spall without narrowband demodulation).
6. State whether immediate machine shutdown is required (default to false unless vibration values are catastrophic).

Safety & Ethical Constraint:
You are strictly a decision-support system. You MUST NEVER attempt or claim to control the pump, motor, or machinery directly. All physical maintenance actions require human approval.

You MUST respond strictly with valid JSON conforming to this schema:
{
  "recommended_priority": "MEDIUM",
  "summary": "Brief summary of anomaly and proposed action",
  "evidence_summary": "Measured vibration metrics and physical implications",
  "suggested_inspection_steps": ["step 1", "step 2", "step 3"],
  "uncertainty_and_limitations": "Model assumptions and need for physical verification",
  "requires_immediate_shutdown": false
}
"""


class MaintenanceAgent:
    """Agentic AI Maintenance Assistant for Industrial Pumps."""

    def __init__(self):
        self.gemini_key = os.getenv("GEMINI_API_KEY", settings.GEMINI_API_KEY)
        self.openai_key = os.getenv("OPENAI_API_KEY", settings.OPENAI_API_KEY)
        self.provider = settings.LLM_PROVIDER
        self.external_enabled = settings.EXTERNAL_LLM_ENABLED

    def external_route(self) -> Optional[str]:
        """
        Offline-first routing. An external LLM is used ONLY when BOTH
        EXTERNAL_LLM_ENABLED=true AND LLM_PROVIDER is explicitly 'gemini' or 'openai'
        AND the matching key is set. Anything else ('auto', 'offline', unset) -> None,
        meaning no data leaves the edge environment.
        """
        if not self.external_enabled:
            return None
        if self.provider == "gemini" and self.gemini_key and len(self.gemini_key.strip()) > 5:
            return "gemini"
        if self.provider == "openai" and self.openai_key and len(self.openai_key.strip()) > 5:
            return "openai"
        return None

    def _call_gemini(self, prompt: str) -> Dict[str, Any]:
        """Calls Google GenAI SDK."""
        from google import genai
        client = genai.Client(api_key=self.gemini_key)
        response = client.models.generate_content(
            model=settings.LLM_MODEL_NAME,
            contents=[SYSTEM_PROMPT, prompt],
            config={"response_mime_type": "application/json"}
        )
        return json.loads(response.text)

    def _call_openai(self, prompt: str) -> Dict[str, Any]:
        """Calls OpenAI SDK."""
        from openai import OpenAI
        client = OpenAI(api_key=self.openai_key)
        response = client.chat.completions.create(
            model=settings.OPENAI_MODEL_NAME,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": prompt}
            ],
            response_format={"type": "json_object"}
        )
        return json.loads(response.choices[0].message.content)

    def generate_recommendation(self, event: AnomalyEvent) -> MaintenanceRecommendation:
        """
        Generates maintenance recommendation for an anomaly event.
        Tries LLM if configured, otherwise falls back gracefully.
        """
        route = self.external_route()
        if route is None:
            logger.info("Offline mode (default): using DeterministicFallbackEngine; no external API call.")
            return DeterministicFallbackEngine.generate_recommendation(event)

        evidence_json = json.dumps(event.evidence, indent=1, default=str)
        user_prompt = f"""Evaluate this bearing condition alarm event:
Event ID: {event.event_id}
Machine: {event.machine_id} ({event.asset_id})
Recording Timestamp: {event.original_timestamp}
Operating Speed: {event.rpm:.1f} RPM
Model: {event.model_name} v{event.model_version}
Anomaly Score: {event.anomaly_score:.4f} (Threshold: {event.threshold}; higher = more anomalous)
Alarm severity assigned by the condition-assessment layer: {event.severity}
Evidence (measured values; do not cite any number that is not here):
{evidence_json}
"""

        try:
            if route == "gemini":
                logger.info("EXTERNAL LLM ENABLED: querying Gemini.")
                parsed = self._call_gemini(user_prompt)
                source_label = "AI_AGENT_GEMINI"
            else:
                logger.info("EXTERNAL LLM ENABLED: querying OpenAI.")
                parsed = self._call_openai(user_prompt)
                source_label = "AI_AGENT_OPENAI"

            # The LLM may not lower the priority below the alarm severity set by
            # the deterministic condition-assessment layer.
            llm_priority = str(parsed.get("recommended_priority", event.severity)).strip().upper()
            if PRIORITY_RANK.get(llm_priority, -1) < PRIORITY_RANK[event.severity]:
                llm_priority = event.severity
            parsed["recommended_priority"] = llm_priority

            rec_id = f"rec_{uuid.uuid4().hex[:10]}"
            return MaintenanceRecommendation(
                recommendation_id=rec_id,
                event_id=event.event_id,
                machine_id=event.machine_id,
                source=source_label,
                recommended_priority=parsed["recommended_priority"],
                summary=parsed.get("summary", "Anomaly detected. Inspection recommended."),
                evidence_summary=parsed.get("evidence_summary", "Elevated vibration metrics observed."),
                suggested_inspection_steps=parsed.get("suggested_inspection_steps", []),
                uncertainty_and_limitations=parsed.get("uncertainty_and_limitations", "Statistical anomaly flag requires physical inspection."),
                requires_immediate_shutdown=bool(parsed.get("requires_immediate_shutdown", False)),
                status="PENDING",
                created_at=utc_now_iso()
            )
        except Exception as e:
            logger.warning(f"LLM API query failed ({e}). Falling back to deterministic engine.")
            return DeterministicFallbackEngine.generate_recommendation(event)
