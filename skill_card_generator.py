"""Skill Card Generator - Creates skill cards from parsed API specifications."""
from typing import Dict, List, Any, Optional
from dataclasses import dataclass, asdict
from datetime import datetime
import json

from models import SkillCard, APISpec, ValidationStatus
from database import get_db_session
from config import settings


@dataclass
class SkillCardData:
    """Data structure for a skill card."""
    path: str
    method: str
    operation_id: Optional[str]
    summary: str
    description: str
    parameters: List[Dict[str, Any]]
    request_body: Optional[Dict[str, Any]]
    responses: Dict[str, Any]
    tags: List[str]
    validation_status: ValidationStatus = ValidationStatus.PENDING
    validation_details: Optional[Dict[str, Any]] = None


class SkillCardGenerator:
    """Generate skill cards from parsed API specifications."""

    def __init__(self, api_spec: APISpec, parsed_spec: Dict[str, Any]):
        """Initialize with API spec and parsed representation."""
        self.api_spec = api_spec
        self.parsed_spec = parsed_spec
        self.base_url = parsed_spec.get("base_url") or api_spec.base_url

    def generate_skill_cards(self) -> List[SkillCardData]:
        """Generate skill cards from all operations in the parsed spec."""
        skill_cards = []

        for op in self.parsed_spec.get("operations", []):
            skill_card = self._create_skill_card(op)
            skill_cards.append(skill_card)

        return skill_cards

    def _create_skill_card(self, operation: Dict[str, Any]) -> SkillCardData:
        """Create a skill card from a single operation."""
        # Build description combining summary and description
        desc_parts = []
        if operation.get("summary"):
            desc_parts.append(operation["summary"])
        if operation.get("description"):
            desc_parts.append(operation["description"])

        # Enhance description with parameter info
        param_descriptions = []
        for param in operation.get("parameters", []):
            param_desc = f"{param['name']} ({param['in']}): {param.get('description', 'No description')}"
            if param.get("required"):
                param_desc += " [REQUIRED]"
            if param.get("example"):
                param_desc += f" (example: {param['example']})"
            param_descriptions.append(param_desc)

        if param_descriptions:
            desc_parts.append("\nParameters:\n" + "\n".join(param_descriptions))

        # Add request body info
        if operation.get("request_body"):
            req_body = operation["request_body"]
            if req_body.get("schema"):
                desc_parts.append(f"\nRequest Body: {json.dumps(req_body['schema'], indent=2)}")

        # Add response info
        responses = operation.get("responses", {})
        if responses:
            resp_descriptions = []
            for status, resp in responses.items():
                resp_desc = f"{status}: {resp.get('description', 'No description')}"
                if resp.get("schema"):
                    resp_desc += f" - Schema: {json.dumps(resp['schema'], indent=2)}"
                resp_descriptions.append(resp_desc)
            desc_parts.append("\nResponses:\n" + "\n".join(resp_descriptions))

        full_description = "\n".join(desc_parts)

        return SkillCardData(
            path=operation["path"],
            method=operation["method"],
            operation_id=operation.get("operation_id"),
            summary=operation.get("summary", ""),
            description=full_description,
            parameters=operation.get("parameters", []),
            request_body=operation.get("request_body"),
            responses=responses,
            tags=operation.get("tags", []),
            validation_status=ValidationStatus.PENDING,
            validation_details=None,
        )

    def save_skill_cards(self, skill_cards: List[SkillCardData]) -> List[SkillCard]:
        """Save skill cards to database."""
        saved_cards = []
        db = next(get_db_session())
        try:
            for sc_data in skill_cards:
                skill_card = SkillCard(
                    api_spec_id=self.api_spec.id,
                    path=sc_data.path,
                    method=sc_data.method,
                    operation_id=sc_data.operation_id,
                    summary=sc_data.summary,
                    description=sc_data.description,
                    parameters=sc_data.parameters,
                    request_body=sc_data.request_body,
                    responses=sc_data.responses,
                    tags=sc_data.tags,
                    validation_status=sc_data.validation_status,
                    validation_details=sc_data.validation_details,
                )
                db.add(skill_card)
                saved_cards.append(skill_card)

            db.commit()
            for card in saved_cards:
                db.refresh(card)

            return saved_cards
        finally:
            db.close()

    def get_skill_card_summary(self, skill_cards: List[SkillCardData]) -> str:
        """Generate a human-readable summary of all skill cards."""
        lines = [
            f"Skill Card Summary for API: {self.api_spec.name}",
            f"Base URL: {self.base_url}",
            f"Generated at: {datetime.utcnow().isoformat()}",
            f"Total Endpoints: {len(skill_cards)}",
            "",
        ]

        for i, sc in enumerate(skill_cards, 1):
            lines.append(f"{i}. {sc.method} {sc.path}")
            if sc.operation_id:
                lines.append(f"   Operation ID: {sc.operation_id}")
            if sc.summary:
                lines.append(f"   Summary: {sc.summary}")
            if sc.tags:
                lines.append(f"   Tags: {', '.join(sc.tags)}")
            lines.append("")

        return "\n".join(lines)


def generate_skill_cards_for_api_spec(api_spec_id: int) -> List[SkillCard]:
    """Convenience function to generate skill cards for an API spec by ID."""
    db = next(get_db_session())
    try:
        api_spec = db.query(APISpec).filter(APISpec.id == api_spec_id).first()
        if not api_spec:
            raise ValueError(f"API spec with ID {api_spec_id} not found")

        if not api_spec.parsed_spec:
            raise ValueError(f"API spec {api_spec_id} has no parsed representation")

        generator = SkillCardGenerator(api_spec, api_spec.parsed_spec)
        skill_cards_data = generator.generate_skill_cards()
        saved_cards = generator.save_skill_cards(skill_cards_data)

        return saved_cards
    finally:
        db.close()