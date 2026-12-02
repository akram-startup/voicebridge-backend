"""Main entry point for VoiceBridge backend."""
import uvicorn
from config import settings

if __name__ == "__main__":
    uvicorn.run(
        "api_routes:app",
        host=settings.api_host,
        port=settings.api_port,
        reload=True,
        log_level=settings.log_level.lower(),
    )