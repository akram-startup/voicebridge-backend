"""API Routes for VoiceBridge backend."""
from typing import List, Optional, Dict, Any
from datetime import datetime
from fastapi import FastAPI, HTTPException, Depends, UploadFile, File, Form
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, field_serializer, ConfigDict
from sqlalchemy.orm import Session
import yaml

from config import settings
from database import init_db, get_db_session
from models import APISpec, SkillCard, ValidationReport, AgentTool, APISpecFormat, ValidationStatus
from parsers.openapi_parser import OpenAPIParser
from parsers.soapui_parser import SoapUIParser
from skill_card_generator import SkillCardGenerator, generate_skill_cards_for_api_spec
from cross_validator import validate_api_spec, CrossValidator
from agent_tools import register_validated_tools
from agent import create_agent_for_api_spec, VoiceBridgeAgent


# Pydantic models for API
class APISpecCreate(BaseModel):
    name: str
    format: str  # "openapi_yaml" or "soapui_xml"
    content: str
    base_url: Optional[str] = None


class APISpecResponse(BaseModel):
    id: int
    name: str
    format: str
    base_url: Optional[str]
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class SkillCardResponse(BaseModel):
    id: int
    api_spec_id: int
    path: str
    method: str
    operation_id: Optional[str]
    summary: str
    validation_status: str
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ValidationReportResponse(BaseModel):
    id: int
    api_spec_id: int
    overall_status: str
    success_count: int
    failure_count: int
    warning_count: int
    created_at: datetime
    validated_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


class AgentToolResponse(BaseModel):
    id: int
    skill_card_id: int
    tool_name: str
    tool_description: str
    is_active: int
    created_at: datetime
    last_used_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


class QueryRequest(BaseModel):
    query: str
    api_spec_id: int
    thread_id: Optional[str] = "default"


class QueryResponse(BaseModel):
    response: str
    tools_used: List[str] = []


# Create FastAPI app
app = FastAPI(
    title="VoiceBridge API",
    description="Backend API for VoiceBridge - Natural language interface for APIs",
    version="1.0.0",
)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_url, "http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Initialize database on startup
@app.on_event("startup")
async def startup_event():
    init_db()


# Dependency for database session
def get_db():
    db = next(get_db_session())
    try:
        yield db
    finally:
        db.close()


# API Spec endpoints
@app.post("/api/specs", response_model=APISpecResponse)
async def create_api_spec(spec: APISpecCreate, db: Session = Depends(get_db)):
    """Create a new API specification."""
    # Validate format
    try:
        fmt = APISpecFormat(spec.format)
    except ValueError:
        raise HTTPException(status_code=400, detail=f"Invalid format. Must be one of: {[f.value for f in APISpecFormat]}")

    # Parse the spec to validate
    if fmt == APISpecFormat.OPENAPI_YAML:
        parser = OpenAPIParser(spec.content)
        parsed = parser.to_dict()
    elif fmt == APISpecFormat.SOAPUI_XML:
        parser = SoapUIParser(spec.content)
        parsed = parser.to_dict()
    else:
        raise HTTPException(status_code=400, detail="Unsupported format")

    # Determine base URL
    base_url = spec.base_url or parsed.get("base_url")

    # Create API spec record
    api_spec = APISpec(
        name=spec.name,
        format=fmt,
        content=spec.content,
        parsed_spec=parsed,
        base_url=base_url,
    )

    db.add(api_spec)
    db.commit()
    db.refresh(api_spec)

    return api_spec


@app.post("/api/specs/upload", response_model=APISpecResponse)
async def upload_api_spec(
    file: UploadFile = File(...),
    name: str = Form(...),
    format: str = Form(...),
    base_url: Optional[str] = Form(None),
    db: Session = Depends(get_db),
):
    """Upload an API specification file."""
    content = (await file.read()).decode("utf-8")

    spec_data = APISpecCreate(
        name=name,
        format=format,
        content=content,
        base_url=base_url,
    )

    return await create_api_spec(spec_data, db)


@app.get("/api/specs", response_model=List[APISpecResponse])
async def list_api_specs(db: Session = Depends(get_db)):
    """List all API specifications."""
    specs = db.query(APISpec).all()
    return specs


@app.get("/api/specs/{spec_id}", response_model=APISpecResponse)
async def get_api_spec(spec_id: int, db: Session = Depends(get_db)):
    """Get an API specification by ID."""
    spec = db.query(APISpec).filter(APISpec.id == spec_id).first()
    if not spec:
        raise HTTPException(status_code=404, detail="API spec not found")
    return spec


@app.delete("/api/specs/{spec_id}")
async def delete_api_spec(spec_id: int, db: Session = Depends(get_db)):
    """Delete an API specification."""
    spec = db.query(APISpec).filter(APISpec.id == spec_id).first()
    if not spec:
        raise HTTPException(status_code=404, detail="API spec not found")

    db.delete(spec)
    db.commit()
    return {"message": "API spec deleted"}


# Skill Card endpoints
@app.post("/api/specs/{spec_id}/skill-cards", response_model=List[SkillCardResponse])
async def generate_skill_cards(spec_id: int, db: Session = Depends(get_db)):
    """Generate skill cards for an API specification."""
    spec = db.query(APISpec).filter(APISpec.id == spec_id).first()
    if not spec:
        raise HTTPException(status_code=404, detail="API spec not found")

    if not spec.parsed_spec:
        raise HTTPException(status_code=400, detail="API spec has no parsed representation")

    skill_cards = generate_skill_cards_for_api_spec(spec_id)
    return skill_cards


@app.get("/api/specs/{spec_id}/skill-cards", response_model=List[SkillCardResponse])
async def list_skill_cards(spec_id: int, db: Session = Depends(get_db)):
    """List skill cards for an API specification."""
    spec = db.query(APISpec).filter(APISpec.id == spec_id).first()
    if not spec:
        raise HTTPException(status_code=404, detail="API spec not found")

    skill_cards = db.query(SkillCard).filter(SkillCard.api_spec_id == spec_id).all()
    return skill_cards


@app.get("/api/skill-cards/{card_id}", response_model=SkillCardResponse)
async def get_skill_card(card_id: int, db: Session = Depends(get_db)):
    """Get a skill card by ID."""
    card = db.query(SkillCard).filter(SkillCard.id == card_id).first()
    if not card:
        raise HTTPException(status_code=404, detail="Skill card not found")
    return card


# Validation endpoints
@app.post("/api/specs/{spec_id}/validate", response_model=ValidationReportResponse)
async def validate_spec(spec_id: int, base_url: Optional[str] = None, db: Session = Depends(get_db)):
    """Run cross-validation on an API specification."""
    spec = db.query(APISpec).filter(APISpec.id == spec_id).first()
    if not spec:
        raise HTTPException(status_code=404, detail="API spec not found")

    skill_cards = db.query(SkillCard).filter(SkillCard.api_spec_id == spec_id).all()
    if not skill_cards:
        raise HTTPException(status_code=400, detail="No skill cards found. Generate them first.")

    # Run validation
    report = await validate_api_spec(spec_id, base_url)

    return ValidationReportResponse(
        id=report.id,
        api_spec_id=report.api_spec_id,
        overall_status=report.overall_status.value,
        success_count=len(report.success_points or []),
        failure_count=len(report.failure_points or []),
        warning_count=len(report.warnings or []),
        created_at=report.created_at.isoformat() if report.created_at else "",
    )


@app.get("/api/specs/{spec_id}/validation-reports", response_model=List[ValidationReportResponse])
async def list_validation_reports(spec_id: int, db: Session = Depends(get_db)):
    """List validation reports for an API specification."""
    spec = db.query(APISpec).filter(APISpec.id == spec_id).first()
    if not spec:
        raise HTTPException(status_code=404, detail="API spec not found")

    reports = db.query(ValidationReport).filter(ValidationReport.api_spec_id == spec_id).all()
    return [
        ValidationReportResponse(
            id=r.id,
            api_spec_id=r.api_spec_id,
            overall_status=r.overall_status.value,
            success_count=len(r.success_points or []),
            failure_count=len(r.failure_points or []),
            warning_count=len(r.warnings or []),
            created_at=r.created_at.isoformat() if r.created_at else "",
        )
        for r in reports
    ]


@app.get("/api/validation-reports/{report_id}", response_model=ValidationReportResponse)
async def get_validation_report(report_id: int, db: Session = Depends(get_db)):
    """Get a validation report by ID."""
    report = db.query(ValidationReport).filter(ValidationReport.id == report_id).first()
    if not report:
        raise HTTPException(status_code=404, detail="Validation report not found")

    return ValidationReportResponse(
        id=report.id,
        api_spec_id=report.api_spec_id,
        overall_status=report.overall_status.value,
        success_count=len(report.success_points or []),
        failure_count=len(report.failure_points or []),
        warning_count=len(report.warnings or []),
        created_at=report.created_at.isoformat() if report.created_at else "",
    )


# Agent Tool endpoints
@app.post("/api/specs/{spec_id}/register-tools", response_model=List[AgentToolResponse])
async def register_tools(spec_id: int, base_url: Optional[str] = None, db: Session = Depends(get_db)):
    """Register validated skill cards as agent tools."""
    spec = db.query(APISpec).filter(APISpec.id == spec_id).first()
    if not spec:
        raise HTTPException(status_code=404, detail="API spec not found")

    tools = register_validated_tools(spec_id, base_url)
    return tools


@app.get("/api/specs/{spec_id}/tools", response_model=List[AgentToolResponse])
async def list_tools(spec_id: int, db: Session = Depends(get_db)):
    """List registered agent tools for an API specification."""
    spec = db.query(APISpec).filter(APISpec.id == spec_id).first()
    if not spec:
        raise HTTPException(status_code=404, detail="API spec not found")

    tools = db.query(AgentTool).join(SkillCard).filter(SkillCard.api_spec_id == spec_id).all()
    return tools


# Agent Query endpoint
@app.post("/api/query", response_model=QueryResponse)
async def query_agent(request: QueryRequest, db: Session = Depends(get_db)):
    """Process a natural language query through the agent."""
    spec = db.query(APISpec).filter(APISpec.id == request.api_spec_id).first()
    if not spec:
        raise HTTPException(status_code=404, detail="API spec not found")

    # Create and initialize agent
    agent = await create_agent_for_api_spec(request.api_spec_id, spec.base_url)

    # Process query
    response = await agent.process_query(request.query, request.thread_id)

    return QueryResponse(response=response)


# Health check
@app.get("/health")
async def health_check():
    """Health check endpoint."""
    return {"status": "healthy", "service": "VoiceBridge Backend"}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host=settings.api_host, port=settings.api_port)