FROM python:3.11-slim
WORKDIR /app

# Install dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY app/ app/
COPY templates/ templates/
COPY raw_test/ raw_test/

# Copy both model files — both are required at runtime
COPY model_cibil.ubj .
COPY model_synthetic.ubj .

# Create reports directory for PDF generation at runtime
RUN mkdir -p reports

# Cloud Run requires port 8080
EXPOSE 8080

# Run FastAPI with uvicorn on port 8080
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080"]