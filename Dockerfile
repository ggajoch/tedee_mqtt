FROM python:3.11-slim

# Set working directory
WORKDIR /app

# Install system dependencies
RUN apt-get update && apt-get install -y \
    gcc netcat-traditional \
    && rm -rf /var/lib/apt/lists/*

# Copy requirements first for better layer caching
COPY requirements.txt .

# Install Python dependencies
RUN pip install --no-cache-dir -r requirements.txt

# Copy the application code
COPY tedee.py .

# Create non-root user for security
RUN useradd --create-home --shell /bin/bash tedee
RUN chown -R tedee:tedee /app
USER tedee

# Default command
CMD ["python", "tedee.py"]
