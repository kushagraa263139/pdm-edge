"""
Pydantic Schemas for Anomaly Events and Maintenance Recommendations
"""

import uuid
from typing import Dict, List, Any, Optional, Literal
from pydantic import BaseModel, Field
from config.clock import utc_now_iso

Priority = Literal["ADVISORY", "LOW", "MEDIUM", "HIGH", "CRITICAL"]
Decision = Literal["ACCEPT", "REJECT", "REQUEST_REVISION"]
RecommendationStatus = Literal["PENDING", "ACCEPTED", "REJECTED", "REVISION_REQUESTED", "SUPERSEDED", "COMPLETED"]
Confidence = Literal["HIGH", "MEDIUM", "LOW"]


class AnomalyEvent(BaseModel):
    """Structured JSON schema for bearing anomaly events."""
    event_id: str
    machine_id: str = "PUMP_01"
    asset_id: str = "ROLLING_ELEMENT_BEARING"
    recording_id: str
    original_timestamp: str
    processing_timestamp: str = Field(default_factory=utc_now_iso)
    rpm: float
    model_name: str = "IsolationForest"
    model_version: str = "1.0.0"
    feature_contract_version: str = "1.0.0"
    anomaly_score: float
    threshold: float = 0.0
    prediction: str = "ANOMALY"
    extracted_features: Dict[str, float]
    data_quality_status: str = "GOOD"
    severity: Priority = "MEDIUM"
    evidence: Dict[str, Any] = Field(default_factory=dict)
    alarm_id: Optional[str] = None
    transition: Optional[str] = None   # OPENED | ESCALATED | REOPENED


class EvidenceItem(BaseModel):
    """One measured fact, with the tool that produced it (for traceability)."""
    statement: str
    source_tool: str


class MaintenanceRecommendation(BaseModel):
    """Structured recommendation. Identical schema for the offline engine and external LLMs."""
    recommendation_id: str
    event_id: str
    machine_id: str = "PUMP_01"
    source: str = "OFFLINE_AGENT"          # OFFLINE_AGENT | AI_AGENT_GEMINI | AI_AGENT_OPENAI
    recommended_priority: Priority = "MEDIUM"
    summary: str
    evidence_summary: str
    evidence: List[EvidenceItem] = Field(default_factory=list)
    hypotheses: List[str] = Field(default_factory=list)
    suggested_inspection_steps: List[str] = Field(min_length=1)
    uncertainty_and_limitations: str
    confidence: Confidence = "MEDIUM"
    requires_engineer_review: bool = False
    escalation_reason: Optional[str] = None
    requires_immediate_shutdown: bool = False   # advisory flag only; the system never actuates equipment
    status: RecommendationStatus = "PENDING"
    created_at: str = Field(default_factory=utc_now_iso)
    alarm_id: Optional[str] = None
    version: int = 1
    parent_id: Optional[str] = None
    agent_run_id: Optional[str] = None
    reviewer_feedback: Optional[str] = None


class ApprovalDecision(BaseModel):
    """Structured JSON schema for human approval or rejection."""
    approval_id: str = Field(default_factory=lambda: f"appr_{uuid.uuid4().hex}")
    recommendation_id: str
    decision: Decision
    reviewer: str = Field(min_length=1)
    decision_timestamp: str = Field(default_factory=utc_now_iso)
    comments: Optional[str] = None
    revised_priority: Optional[Priority] = None
