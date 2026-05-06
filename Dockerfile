FROM python:3.11-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV PORT=8000

# Install Python dependencies first so Docker layer cache is effective
# (changing source files won't invalidate the dependencies layer)
COPY requirements.txt .

RUN pip install --no-cache-dir --upgrade pip \
		&& pip install --no-cache-dir -r requirements.txt

# Copy application source after installing dependencies
COPY . .

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
	CMD python -c "import os,sys,urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.getenv(\"PORT\",\"8000\")}/', timeout=3); sys.exit(0)"

CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]

# Create a non-root user for running the app in production
RUN useradd -m appuser || true \
	&& chown -R appuser:appuser /app

USER appuser
