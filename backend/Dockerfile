FROM python:3.11-slim
WORKDIR /app
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/ ./backend
COPY models/ ./models
ENV PYTHONPATH=/app

# 🔌 Dynamically invoke via shell execution step to resolve the ENV variable interpolation
CMD ["sh", "-c", "uvicorn backend.main:app --host 0.0.0.0 --port $PORT"]
