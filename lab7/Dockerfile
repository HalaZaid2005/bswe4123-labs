FROM python:3.12-slim
WORKDIR /app

# 1. Install dependencies first (cached layer)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 2. Non-root user for security
RUN useradd -u 1000 appuser && chown -R appuser /app
USER appuser

# 3. Copy application code
COPY . .

CMD ["python", "-c", "print('choose a command in compose.yaml')"]