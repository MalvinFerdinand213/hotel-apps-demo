FROM python:3.11-slim
WORKDIR /code
COPY requirements.txt requirements-model.txt ./
RUN pip install --no-cache-dir -r requirements.txt
# Analisis foto sungguhan: docker build --build-arg WITH_PHOTO_MODEL=1 .
ARG WITH_PHOTO_MODEL=0
RUN if [ "$WITH_PHOTO_MODEL" = "1" ]; then pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu && pip install --no-cache-dir open_clip_torch numpy; fi
COPY app ./app
COPY schema ./schema
COPY data ./data
ENV PORT=7860 MODEL_ADAPTER=app.adapters.mal_text_model FALLBACK_ADAPTER=app.adapters.mal_text_model
EXPOSE 7860
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT}"]
