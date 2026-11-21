"""
Pydantic Schemas for Anomaly Events and Maintenance Recommendations
"""

import uuid
from typing import Dict, List, Any, Optional, Literal
from pydantic import BaseModel, Field
from config.clock import utc_now_iso

Priority = Literal["ADVISORY", "LOW", "MEDIUM", "HIGH", "CRITICAL"]
Decision = Literal["ACCEPT", "REJECT", "REQUEST_REVISION"]
RecommendationStatus = Literal["PENDING", "ACCEPTED", "REJECTED", "REVISION_REQUESTED"]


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


class MaintenanceRecommendation(BaseModel):
    """Structured JSON schema for AI Maintenance Agent recommendations."""
    recommendation_id: str
    event_id: str
    machine_id: str = "PUMP_01"
    source: str = "DETERMINISTIC_FALLBACK"  # AI_AGENT_GEMINI, AI_AGENT_OPENAI, DETERMINISTIC_FALLBACK
    recommended_priority: Priority = "MEDIUM"
    summary: str
    evidence_summary: str
    suggested_inspection_steps: List[str] = Field(min_length=1)
    uncertainty_and_limitations: str
    requires_immediate_shutdown: bool = False
    status: RecommendationStatus = "PENDING"
    created_at: str = Field(default_factory=utc_now_iso)
    alarm_id: Optional[str] = None


class ApprovalDecision(BaseModel):
    """Structured JSON schema for human approval or rejection."""
    approval_id: str = Field(default_factory=lambda: f"appr_{uuid.uuid4().hex}")
    recommendation_id: str
    decision: Decision
    reviewer: str = Field(min_length=1)
    decision_timestamp: str = Field(default_factory=utc_now_iso)
    comments: Optional[str] = None
    revised_priority: Optional[Priority] = None
