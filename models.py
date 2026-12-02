"""Database models for VoiceBridge."""
import json
from datetime import datetime
from enum import Enum as PyEnum
from typing import Optional, List, Dict, Any

from sqlalchemy import (
    Column, Integer, String, Text, DateTime, ForeignKey, Enum, JSON, Index
)
from sqlalchemy.orm import relationship

from database import Base


class APISpecFormat(PyEnum):
    """Supported API specification formats."""
    OPENAPI_YAML = "openapi_yaml"
    SOAPUI_XML = "soapui_xml"


class ValidationStatus(PyEnum):
    """Validation status for skill cards."""
    PENDING = "pending"
    SUCCESS = "success"
    FAILURE = "failure"
    WARNING = "warning"


class APISpec(Base):
    """Store API specifications (OpenAPI, SoapUI, etc.)."""
    __tablename__ = "api_specs"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(255), nullable=False, index=True)
    format = Column(Enum(APISpecFormat), nullable=False)
    content = Column(Text, nullable=False)  # Raw YAML/XML content
    parsed_spec = Column(JSON, nullable=True)  # Parsed JSON representation
    base_url = Column(String(500), nullable=True)  # Server URL from spec
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationships
    skill_cards = relationship("SkillCard", back_populates="api_spec", cascade="all, delete-orphan")
    validation_reports = relationship("ValidationReport", back_populates="api_spec", cascade="all, delete-orphan")

    __table_args__ = (
        Index("ix_api_specs_name_format", "name", "format"),
    )


class SkillCard(Base):
    """Skill card representing an API endpoint capability (like agent card)."""
    __tablename__ = "skill_cards"

    id = Column(Integer, primary_key=True, index=True)
    api_spec_id = Column(Integer, ForeignKey("api_specs.id"), nullable=False, index=True)

    # Endpoint identification
    path = Column(String(500), nullable=False)
    method = Column(String(10), nullable=False)  # GET, POST, PUT, DELETE, etc.
    operation_id = Column(String(255), nullable=True, index=True)

    # Capability description
    summary = Column(String(500), nullable=True)
    description = Column(Text, nullable=True)

    # Parameters and schemas
    parameters = Column(JSON, nullable=True)  # Query, path, header parameters
    request_body = Column(JSON, nullable=True)  # Request schema
    responses = Column(JSON, nullable=True)  # Response schemas

    # Tags for categorization
    tags = Column(JSON, nullable=True)  # List of tags from spec

    # Validation status
    validation_status = Column(Enum(ValidationStatus), default=ValidationStatus.PENDING)
    validation_details = Column(JSON, nullable=True)

    # Metadata
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationships
    api_spec = relationship("APISpec", back_populates="skill_cards")

    __table_args__ = (
        Index("ix_skill_cards_path_method", "path", "method"),
        Index("ix_skill_cards_operation_id", "operation_id"),
    )


class ValidationReport(Base):
    """Cross-validation report for API spec vs actual API."""
    __tablename__ = "validation_reports"

    id = Column(Integer, primary_key=True, index=True)
    api_spec_id = Column(Integer, ForeignKey("api_specs.id"), nullable=False, index=True)

    # Overall status
    overall_status = Column(Enum(ValidationStatus), default=ValidationStatus.PENDING)

    # Detailed results
    success_points = Column(JSON, nullable=True)  # List of successful validations
    failure_points = Column(JSON, nullable=True)  # List of failed validations
    warnings = Column(JSON, nullable=True)  # List of warnings

    # Metadata
    created_at = Column(DateTime, default=datetime.utcnow)
    validated_at = Column(DateTime, nullable=True)

    # Relationships
    api_spec = relationship("APISpec", back_populates="validation_reports")


class AgentTool(Base):
    """Registered tools in agent's arsenal (validated skill cards)."""
    __tablename__ = "agent_tools"

    id = Column(Integer, primary_key=True, index=True)
    skill_card_id = Column(Integer, ForeignKey("skill_cards.id"), nullable=False, index=True)

    # Tool identification
    tool_name = Column(String(255), nullable=False, unique=True, index=True)
    tool_description = Column(Text, nullable=False)

    # Execution config
    endpoint_path = Column(String(500), nullable=False)
    http_method = Column(String(10), nullable=False)
    base_url = Column(String(500), nullable=False)
    parameters_schema = Column(JSON, nullable=True)
    request_schema = Column(JSON, nullable=True)
    response_schema = Column(JSON, nullable=True)

    # Metadata
    is_active = Column(Integer, default=1)  # SQLite doesn't have boolean
    created_at = Column(DateTime, default=datetime.utcnow)
    last_used_at = Column(DateTime, nullable=True)
    usage_count = Column(Integer, default=0)