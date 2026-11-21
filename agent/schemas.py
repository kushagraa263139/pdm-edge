"""
Pydantic Schemas for Anomaly Events and Maintenance Recommendations
"""

from typing import Dict, List, Any, Optional
from datetime import datetime
from pydantic import BaseModel, Field


class AnomalyEvent(BaseModel):
    """Structured JSON schema for bearing anomaly events."""
    event_id: str
    machine_id: str = "PUMP_01"
    asset_id: str = "ROLLING_ELEMENT_BEARING"
    recording_id: str
    original_timestamp: str
    processing_timestamp: str = Field(default_factory=lambda: datetime.utcnow().isoformat())
    rpm: float
    model_name: str = "IsolationForest"
    model_version: str = "1.0.0"
    feature_contract_version: str = "1.0.0"
    anomaly_score: float
    threshold: float = 0.0
    prediction: str = "ANOMALY"
    extracted_features: Dict[str, float]
    data_quality_status: str = "GOOD"
    severity: str = "MEDIUM"  # LOW, MEDIUM, HIGH, CRITICAL
    evidence: Dict[str, Any] = Field(default_factory=dict)


class MaintenanceRecommendation(BaseModel):
    """Structured JSON schema for AI Maintenance Agent recommendations."""
    recommendation_id: str
    event_id: str
    machine_id: str = "PUMP_01"
    source: str = "DETERMINISTIC_FALLBACK"  # AI_AGENT_GEMINI, AI_AGENT_OPENAI, DETERMINISTIC_FALLBACK
    recommended_priority: str = "MEDIUM"   # ADVISORY, LOW, MEDIUM, HIGH, CRITICAL
    summary: str
    evidence_summary: str
    suggested_inspection_steps: List[str]
    uncertainty_and_limitations: str
    requires_immediate_shutdown: bool = False
    status: str = "PENDING"  # PENDING, ACCEPTED, REJECTED, REVISION_REQUESTED
    created_at: str = Field(default_factory=lambda: datetime.utcnow().isoformat())


class ApprovalDecision(BaseModel):
    """Structured JSON schema for human approval or rejection."""
    approval_id: str
    recommendation_id: str
    decision: str  # ACCEPT, REJECT, REQUEST_REVISION
    reviewer: str
    decision_timestamp: str = Field(default_factory=lambda: datetime.utcnow().isoformat())
    comments: Optional[str] = None
    revised_priority: Optional[str] = None
