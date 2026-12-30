FROM python:3.11-slim
WORKDIR /code
COPY requirements.txt requirements-model.txt ./
RUN pip install --no-cache-dir -r requirements.txt
# Analisis foto sungguhan (bawaan: aktif). Mati: docker build --build-arg WITH_PHOTO_MODEL=0 .
ARG WITH_PHOTO_MODEL=1
# Hugging Face Spaces menjalankan container sebagai user biasa: cache bobot ditaruh di folder yang bisa ditulis
ENV HF_HOME=/code/hf_cache
RUN if [ "$WITH_PHOTO_MODEL" = "1" ]; then \
      pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu && \
      pip install --no-cache-dir open_clip_torch numpy && \
      python -c "import open_clip; open_clip.create_model_and_transforms('ViT-B-32', pretrained='laion2b_s34b_b79k')" ; \
    fi && mkdir -p /code/hf_cache && chmod -R a+rwX /code/hf_cache
COPY app ./app
COPY schema ./schema
COPY data ./data
COPY static ./static
ENV PORT=7860 PHOTOS_ENABLED=1 MODEL_ADAPTER=app.adapters.mal_text_model FALLBACK_ADAPTER=app.adapters.mal_text_model
EXPOSE 7860
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT}"]
