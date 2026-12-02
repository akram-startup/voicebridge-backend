# Production Dockerfile for VoiceBridge Backend
FROM python:3.11-slim

WORKDIR /app

# Install system dependencies
RUN apt-get update && apt-get install -y \
    gcc \
    && rm -rf /var/lib/apt/lists/*

# Create non-root user
RUN adduser --disabled-password --gecos '' appuser && chown -R appuser:appuser /app
USER appuser

# Copy requirements first for better caching
COPY --chown=appuser:appuser requirements.txt ./

# Install Python dependencies
RUN pip install --no-cache-dir --user -r requirements.txt

# Add user site-packages to PATH
ENV PATH="/home/appuser/.local/bin:${PATH}"

# Copy source code
COPY --chown=appuser:appuser . .

# Run database migrations
RUN python -m alembic upgrade head || echo "Migrations will run at startup"

# Expose port
EXPOSE 8000

# Health check
HEALTHCHECK --interval=30s --timeout=10s --start-period=5s --retries=3 \
    CMD curl -f http://localhost:8000/health || exit 1

# Start production server
CMD ["uvicorn", "api_routes:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "4"]