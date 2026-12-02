# VoiceBridge Backend

FastAPI + Python backend for VoiceBridge - an enterprise zero-code API ingestion platform that dynamically absorbs customer APIs into an AI agent's tool arsenal.

## Tech Stack
- Python 3.11+
- FastAPI
- LangChain / LangGraph
- Groq LLM (openai/gpt-oss-120b)
- SQLite / SQLAlchemy
- Alembic (migrations)
- Pydantic 2

## Development

### Prerequisites
- Python 3.11+
- pip

### Setup
`ash
# Create virtual environment
python -m venv venv
source venv/bin/activate  # Windows: venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Copy environment file
cp .env.example .env
# Edit .env and add your GROQ_API_KEY

# Run database migrations
alembic upgrade head

# Start development server
uvicorn api_routes:app --host 0.0.0.0 --port 8000 --reload
`

### API Documentation
- Swagger UI: http://localhost:8000/docs
- ReDoc: http://localhost:8000/redoc

### Testing
`ash
pytest
`

### Linting & Formatting
`ash
ruff check .
black --check .
# Fix:
ruff check --fix .
black .
`

## Docker
`ash
# Development
docker build -f Dockerfile.dev -t voicebridge-backend .

# Production
docker build -t voicebridge-backend .
`

## Environment Variables
See .env.example for all available options.

Key variables:
- API_KEY - Groq API key (required)
- DATABASE_URL - Database connection string
- LLM_MODEL - LLM model to use
- JWT_SECRET - JWT signing secret

## Project Structure
`
â”œâ”€â”€ api_routes.py           # FastAPI routes
â”œâ”€â”€ agent.py                # LangGraph agent
â”œâ”€â”€ agent_core.py           # Agent core logic
â”œâ”€â”€ agent_tools.py          # Agent tools
â”œâ”€â”€ api_discovery.py        # API discovery
â”œâ”€â”€ cross_validator.py      # Cross validation
â”œâ”€â”€ ingestion_hub.py        # API ingestion hub
â”œâ”€â”€ mock_api.py             # Mock enterprise API
â”œâ”€â”€ models.py               # SQLAlchemy models
â”œâ”€â”€ database.py             # Database setup
â”œâ”€â”€ config.py               # Configuration
â”œâ”€â”€ requirements.txt        # Python dependencies
â”œâ”€â”€ alembic.ini             # Alembic config
â”œâ”€â”€ migrations/             # Database migrations
â”œâ”€â”€ parsers/                # API parsers
â””â”€â”€ tests/                  # Test files
`

## Related Repositories
- [voicebridge-frontend](https://github.com/akram-startup/voicebridge-frontend)
- [voicebridge-shared](https://github.com/akram-startup/voicebridge-shared)
