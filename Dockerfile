FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app/ app/
COPY templates/ templates/
COPY raw_test/ raw_test/
COPY demo.py .
COPY model_cibil.ubj .
COPY model_synthetic.ubj .
RUN mkdir -p reports
EXPOSE 8080
CMD sh -c "streamlit run demo.py --server.port=${PORT:-8080} --server.address=0.0.0.0 --server.headless=true"