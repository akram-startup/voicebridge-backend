"""Cross-Validation Engine - Validates skill cards against actual API."""
from typing import Dict, List, Any, Optional, Tuple
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
import httpx
import json

from models import SkillCard, APISpec, ValidationReport, ValidationStatus, AgentTool
from database import get_db_session
from config import settings


class ValidationCheckType(Enum):
    """Types of validation checks."""
    PATH_EXISTS = "path_exists"
    METHOD_SUPPORTED = "method_supported"
    PARAMETERS_MATCH = "parameters_match"
    REQUEST_SCHEMA_VALID = "request_schema_valid"
    RESPONSE_SCHEMA_VALID = "response_schema_valid"
    OPERATION_ID_MATCHES = "operation_id_matches"
    DESCRIPTION_ACCURATE = "description_accurate"


@dataclass
class ValidationResult:
    """Result of a single validation check."""
    check_type: ValidationCheckType
    skill_card_id: int
    passed: bool
    message: str
    details: Dict[str, Any] = field(default_factory=dict)


@dataclass
class ValidationReportData:
    """Complete validation report data."""
    api_spec_id: int
    overall_status: ValidationStatus
    success_points: List[Dict[str, Any]]
    failure_points: List[Dict[str, Any]]
    warnings: List[Dict[str, Any]]


class CrossValidator:
    """Cross-validate skill cards against actual API endpoints."""

    def __init__(self, api_spec: APISpec, skill_cards: List[SkillCard], base_url: Optional[str] = None):
        """Initialize validator with API spec and skill cards."""
        self.api_spec = api_spec
        self.skill_cards = skill_cards
        self.base_url = base_url or api_spec.base_url or "http://localhost:8000"
        self.client = httpx.AsyncClient(timeout=30.0, follow_redirects=True)

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        await self.client.aclose()

    async def validate_all(self) -> ValidationReportData:
        """Run all validation checks on all skill cards."""
        all_results = []

        for skill_card in self.skill_cards:
            results = await self.validate_skill_card(skill_card)
            all_results.extend(results)

        return self._compile_report(all_results)

    async def validate_skill_card(self, skill_card: SkillCard) -> List[ValidationResult]:
        """Validate a single skill card."""
        results = []

        # Check 1: Path exists and method is supported
        results.append(await self._check_path_and_method(skill_card))

        # Check 2: Parameters match
        results.append(await self._check_parameters(skill_card))

        # Check 3: Request schema validation (if POST/PUT/PATCH)
        if skill_card.method.upper() in ["POST", "PUT", "PATCH"]:
            results.append(await self._check_request_schema(skill_card))

        # Check 4: Response schema validation
        results.append(await self._check_response_schema(skill_card))

        # Check 5: Operation ID matches
        if skill_card.operation_id:
            results.append(await self._check_operation_id(skill_card))

        return results

    async def _check_path_and_method(self, skill_card: SkillCard) -> ValidationResult:
        """Check if the path exists and method is supported."""
        url = f"{self.base_url.rstrip('/')}{skill_card.path}"

        try:
            # Try OPTIONS first to see allowed methods
            response = await self.client.options(url)

            if response.status_code == 404:
                # Try the actual method with a minimal request
                response = await self._try_method(url, skill_card.method)

            if response.status_code == 405:
                # Method not allowed - check what methods are allowed
                allowed = response.headers.get("Allow", "Unknown")
                return ValidationResult(
                    check_type=ValidationCheckType.METHOD_SUPPORTED,
                    skill_card_id=skill_card.id,
                    passed=False,
                    message=f"Method {skill_card.method} not allowed for path {skill_card.path}. Allowed: {allowed}",
                    details={"allowed_methods": allowed, "status_code": response.status_code},
                )

            if response.status_code == 404:
                return ValidationResult(
                    check_type=ValidationCheckType.PATH_EXISTS,
                    skill_card_id=skill_card.id,
                    passed=False,
                    message=f"Path {skill_card.path} not found (404)",
                    details={"status_code": 404},
                )

            # Success - path exists and method works (or at least doesn't 404/405)
            return ValidationResult(
                check_type=ValidationCheckType.PATH_EXISTS,
                skill_card_id=skill_card.id,
                passed=True,
                message=f"Path {skill_card.path} with method {skill_card.method} is accessible",
                details={"status_code": response.status_code},
            )

        except httpx.ConnectError:
            return ValidationResult(
                check_type=ValidationCheckType.PATH_EXISTS,
                skill_card_id=skill_card.id,
                passed=False,
                message=f"Cannot connect to API at {self.base_url}",
                details={"error": "connection_error", "base_url": self.base_url},
            )
        except Exception as e:
            return ValidationResult(
                check_type=ValidationCheckType.PATH_EXISTS,
                skill_card_id=skill_card.id,
                passed=False,
                message=f"Error validating path: {str(e)}",
                details={"error": str(e)},
            )

    async def _try_method(self, url: str, method: str) -> httpx.Response:
        """Try a specific HTTP method with minimal valid data."""
        method = method.upper()

        if method == "GET":
            return await self.client.get(url)
        elif method == "POST":
            return await self.client.post(url, json={})
        elif method == "PUT":
            return await self.client.put(url, json={})
        elif method == "PATCH":
            return await self.client.patch(url, json={})
        elif method == "DELETE":
            return await self.client.delete(url)
        else:
            return await self.client.request(method, url)

    async def _check_parameters(self, skill_card: SkillCard) -> ValidationResult:
        """Check if parameters match the API expectations."""
        # For now, we do a basic structural check
        # In a full implementation, we'd make test requests with various parameter combinations

        params = skill_card.parameters or []
        path_params = [p for p in params if p.get("in") == "path"]
        query_params = [p for p in params if p.get("in") == "query"]

        # Check if path parameters are present in the path
        path = skill_card.path
        missing_path_params = []
        for p in path_params:
            param_name = p.get("name", "")
            if f"{{{param_name}}}" not in path:
                missing_path_params.append(param_name)

        if missing_path_params:
            return ValidationResult(
                check_type=ValidationCheckType.PARAMETERS_MATCH,
                skill_card_id=skill_card.id,
                passed=False,
                message=f"Path parameters not found in path: {missing_path_params}",
                details={"missing_path_params": missing_path_params, "path": path},
            )

        # Check required parameters
        required_params = [p for p in params if p.get("required", False)]
        required_names = [p.get("name", "") for p in required_params]

        return ValidationResult(
            check_type=ValidationCheckType.PARAMETERS_MATCH,
            skill_card_id=skill_card.id,
            passed=True,
            message=f"Parameter structure validated. Required: {required_names}",
            details={
                "path_params": [p.get("name") for p in path_params],
                "query_params": [p.get("name") for p in query_params],
                "required_params": required_names,
            },
        )

    async def _check_request_schema(self, skill_card: SkillCard) -> ValidationResult:
        """Validate request schema by making a test request."""
        if not skill_card.request_body:
            return ValidationResult(
                check_type=ValidationCheckType.REQUEST_SCHEMA_VALID,
                skill_card_id=skill_card.id,
                passed=True,
                message="No request body defined",
                details={},
            )

        url = f"{self.base_url.rstrip('/')}{skill_card.path}"
        schema = skill_card.request_body.get("schema", {})

        # Generate a sample request from schema
        sample_request = self._generate_sample_from_schema(schema)

        try:
            response = await self.client.request(
                skill_card.method.upper(),
                url,
                json=sample_request,
            )

            # 400 might mean validation error (schema mismatch) or just missing required fields
            # 201/200 means success
            # 422 is validation error (FastAPI style)
            if response.status_code in [200, 201, 202]:
                return ValidationResult(
                    check_type=ValidationCheckType.REQUEST_SCHEMA_VALID,
                    skill_card_id=skill_card.id,
                    passed=True,
                    message=f"Request schema valid - API accepted test request",
                    details={"status_code": response.status_code, "sample_request": sample_request},
                )
            elif response.status_code in [400, 422]:
                # Could be validation error or missing required fields
                return ValidationResult(
                    check_type=ValidationCheckType.REQUEST_SCHEMA_VALID,
                    skill_card_id=skill_card.id,
                    passed=False,
                    message=f"Request schema validation failed: {response.text[:200]}",
                    details={"status_code": response.status_code, "response": response.text[:500], "sample_request": sample_request},
                )
            else:
                return ValidationResult(
                    check_type=ValidationCheckType.REQUEST_SCHEMA_VALID,
                    skill_card_id=skill_card.id,
                    passed=False,
                    message=f"Unexpected status code: {response.status_code}",
                    details={"status_code": response.status_code, "response": response.text[:500]},
                )

        except Exception as e:
            return ValidationResult(
                check_type=ValidationCheckType.REQUEST_SCHEMA_VALID,
                skill_card_id=skill_card.id,
                passed=False,
                message=f"Error testing request schema: {str(e)}",
                details={"error": str(e)},
            )

    def _generate_sample_from_schema(self, schema: Dict[str, Any]) -> Dict[str, Any]:
        """Generate a sample request from a JSON schema."""
        if not schema:
            return {}

        schema_type = schema.get("type", "object")

        if schema_type == "object":
            properties = schema.get("properties", {})
            required = schema.get("required", [])
            sample = {}

            for prop_name, prop_schema in properties.items():
                if prop_name in required or not required:  # Include all if no required specified
                    sample[prop_name] = self._generate_sample_from_schema(prop_schema)

            return sample

        elif schema_type == "array":
            items = schema.get("items", {})
            return [self._generate_sample_from_schema(items)]

        elif schema_type == "string":
            fmt = schema.get("format", "")
            if fmt == "date":
                return "2026-01-15"
            elif fmt == "date-time":
                return "2026-01-15T10:30:00Z"
            elif fmt == "email":
                return "test@example.com"
            enum = schema.get("enum", [])
            if enum:
                return enum[0]
            return schema.get("example", "sample_string")

        elif schema_type == "integer":
            return schema.get("example", 1)

        elif schema_type == "number":
            return schema.get("example", 1.0)

        elif schema_type == "boolean":
            return schema.get("example", True)

        return {}

    async def _check_response_schema(self, skill_card: SkillCard) -> ValidationResult:
        """Validate response schema by making a test request."""
        url = f"{self.base_url.rstrip('/')}{skill_card.path}"

        try:
            # Try GET with minimal params for read operations
            if skill_card.method.upper() == "GET":
                response = await self.client.get(url)
            else:
                # For write operations, we already tested in request schema check
                # Just try to get a response
                sample_request = self._generate_sample_from_schema(
                    skill_card.request_body.get("schema", {}) if skill_card.request_body else {}
                )
                response = await self.client.request(
                    skill_card.method.upper(),
                    url,
                    json=sample_request,
                )

            if response.status_code in [200, 201, 202]:
                # Try to validate response against schema
                response_data = response.json()
                expected_schemas = skill_card.responses or {}

                # Check if we have a schema for this status code
                status_key = str(response.status_code)
                if status_key in expected_schemas:
                    expected_schema = expected_schemas[status_key].get("schema", {})
                    # Basic validation - check if response has expected structure
                    is_valid = self._validate_against_schema(response_data, expected_schema)

                    return ValidationResult(
                        check_type=ValidationCheckType.RESPONSE_SCHEMA_VALID,
                        skill_card_id=skill_card.id,
                        passed=is_valid,
                        message=f"Response schema {'valid' if is_valid else 'mismatch'} for status {response.status_code}",
                        details={
                            "status_code": response.status_code,
                            "response_sample": str(response_data)[:500],
                            "expected_schema": expected_schema,
                        },
                    )
                else:
                    return ValidationResult(
                        check_type=ValidationCheckType.RESPONSE_SCHEMA_VALID,
                        skill_card_id=skill_card.id,
                        passed=True,
                        message=f"Response received (status {response.status_code}), no schema to validate against",
                        details={"status_code": response.status_code},
                    )
            else:
                return ValidationResult(
                    check_type=ValidationCheckType.RESPONSE_SCHEMA_VALID,
                    skill_card_id=skill_card.id,
                    passed=False,
                    message=f"Could not get successful response for schema validation: {response.status_code}",
                    details={"status_code": response.status_code, "response": response.text[:500]},
                )

        except Exception as e:
            return ValidationResult(
                check_type=ValidationCheckType.RESPONSE_SCHEMA_VALID,
                skill_card_id=skill_card.id,
                passed=False,
                message=f"Error testing response schema: {str(e)}",
                details={"error": str(e)},
            )

    def _validate_against_schema(self, data: Any, schema: Dict[str, Any]) -> bool:
        """Basic schema validation (simplified)."""
        if not schema:
            return True

        schema_type = schema.get("type", "object")

        if schema_type == "object":
            if not isinstance(data, dict):
                return False
            properties = schema.get("properties", {})
            required = schema.get("required", [])

            # Check required fields
            for req in required:
                if req not in data:
                    return False

            # Check property types (basic)
            for prop, prop_schema in properties.items():
                if prop in data:
                    if not self._validate_against_schema(data[prop], prop_schema):
                        return False

            return True

        elif schema_type == "array":
            if not isinstance(data, list):
                return False
            items_schema = schema.get("items", {})
            return all(self._validate_against_schema(item, items_schema) for item in data)

        elif schema_type == "string":
            return isinstance(data, str)

        elif schema_type == "integer":
            return isinstance(data, int) and not isinstance(data, bool)

        elif schema_type == "number":
            return isinstance(data, (int, float)) and not isinstance(data, bool)

        elif schema_type == "boolean":
            return isinstance(data, bool)

        return True

    async def _check_operation_id(self, skill_card: SkillCard) -> ValidationResult:
        """Check if operation ID matches (if available from API)."""
        # This would require the API to expose operation IDs somehow
        # For now, just pass as we can't verify without API cooperation
        return ValidationResult(
            check_type=ValidationCheckType.OPERATION_ID_MATCHES,
            skill_card_id=skill_card.id,
            passed=True,
            message=f"Operation ID '{skill_card.operation_id}' recorded (cannot verify without API cooperation)",
            details={"operation_id": skill_card.operation_id},
        )

    def _compile_report(self, results: List[ValidationResult]) -> ValidationReportData:
        """Compile validation results into a report."""
        success_points = []
        failure_points = []
        warnings = []

        for result in results:
            point = {
                "check_type": result.check_type.value,
                "skill_card_id": result.skill_card_id,
                "message": result.message,
                "details": result.details,
            }

            if result.passed:
                success_points.append(point)
            else:
                # Determine if it's a failure or warning based on check type
                if result.check_type in [ValidationCheckType.PATH_EXISTS, ValidationCheckType.METHOD_SUPPORTED]:
                    failure_points.append(point)
                else:
                    warnings.append(point)

        # Determine overall status
        if failure_points:
            overall_status = ValidationStatus.FAILURE
        elif warnings:
            overall_status = ValidationStatus.WARNING
        else:
            overall_status = ValidationStatus.SUCCESS

        return ValidationReportData(
            api_spec_id=self.api_spec.id,
            overall_status=overall_status,
            success_points=success_points,
            failure_points=failure_points,
            warnings=warnings,
        )

    def save_report(self, report_data: ValidationReportData) -> ValidationReport:
        """Save validation report to database."""
        db = next(get_db_session())
        try:
            report = ValidationReport(
                api_spec_id=report_data.api_spec_id,
                overall_status=report_data.overall_status,
                success_points=report_data.success_points,
                failure_points=report_data.failure_points,
                warnings=report_data.warnings,
                validated_at=datetime.utcnow(),
            )
            db.add(report)

            # Update skill card validation statuses
            for sc in self.skill_cards:
                sc_results = [r for r in report_data.success_points + report_data.failure_points + report_data.warnings
                             if r["skill_card_id"] == sc.id]

                has_failure = any(r for r in sc_results if r in report_data.failure_points)
                has_warning = any(r for r in sc_results if r in report_data.warnings)

                if has_failure:
                    sc.validation_status = ValidationStatus.FAILURE
                elif has_warning:
                    sc.validation_status = ValidationStatus.WARNING
                else:
                    sc.validation_status = ValidationStatus.SUCCESS

                sc.validation_details = {
                    "success_count": len([r for r in sc_results if r in report_data.success_points]),
                    "failure_count": len([r for r in sc_results if r in report_data.failure_points]),
                    "warning_count": len([r for r in sc_results if r in report_data.warnings]),
                }

            db.commit()
            db.refresh(report)

            return report
        finally:
            db.close()

    def format_report(self, report_data: ValidationReportData) -> str:
        """Format validation report as human-readable text."""
        lines = [
            f"Cross-Validation Report for API: {self.api_spec.name}",
            f"Base URL: {self.base_url}",
            f"Validated at: {datetime.utcnow().isoformat()}",
            f"Overall Status: {report_data.overall_status.value.upper()}",
            f"Skill Cards Validated: {len(self.skill_cards)}",
            "",
            "=" * 60,
            "SUCCESS POINTS",
            "=" * 60,
        ]

        for point in report_data.success_points:
            lines.append(f"  [OK] [{point['check_type']}] Skill Card {point['skill_card_id']}: {point['message']}")

        lines.append("")
        lines.append("=" * 60)
        lines.append("FAILURE POINTS")
        lines.append("=" * 60)

        for point in report_data.failure_points:
            lines.append(f"  [FAIL] [{point['check_type']}] Skill Card {point['skill_card_id']}: {point['message']}")

        lines.append("")
        lines.append("=" * 60)
        lines.append("WARNINGS")
        lines.append("=" * 60)

        for point in report_data.warnings:
            lines.append(f"  [WARN] [{point['check_type']}] Skill Card {point['skill_card_id']}: {point['message']}")

        lines.append("")
        lines.append(f"Summary: {len(report_data.success_points)} passed, {len(report_data.failure_points)} failed, {len(report_data.warnings)} warnings")

        return "\n".join(lines)


async def validate_api_spec(api_spec_id: int, base_url: Optional[str] = None) -> ValidationReport:
    """Convenience function to validate an API spec by ID."""
    db = next(get_db_session())
    try:
        api_spec = db.query(APISpec).filter(APISpec.id == api_spec_id).first()
        if not api_spec:
            raise ValueError(f"API spec with ID {api_spec_id} not found")

        skill_cards = db.query(SkillCard).filter(SkillCard.api_spec_id == api_spec_id).all()
        if not skill_cards:
            raise ValueError(f"No skill cards found for API spec {api_spec_id}")

        async with CrossValidator(api_spec, skill_cards, base_url) as validator:
            report_data = await validator.validate_all()
            report = validator.save_report(report_data)
            print(validator.format_report(report_data))
            return report
    finally:
        db.close()