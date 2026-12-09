# Local embedder service (Addendum 64) — see app.py for the contract.
# The model itself is NOT baked into the image: it downloads from
# Hugging Face on first start into the embedder-models volume
# (HF_HOME=/models-cache), so image rebuilds don't re-download it.
FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py .
ENV HF_HOME=/models-cache \
    EMBED_MODEL=BAAI/bge-m3 \
    TOKENIZERS_PARALLELISM=false
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
