FROM python:3.11-slim

WORKDIR /app

# Install system dependencies needed for compiled serial libraries if any
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc python3-dev \
    && rm -rf /var/lib/apt/lists/*

# Copy requirements and install
COPY ./usb-worker/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Set the Python path so local relative imports of 'models' work flawlessly
ENV PYTHONPATH=/app

CMD ["python", "usb-worker/worker.py"]
