# The receipt reader Space (Hugging Face, Docker SDK). Built by Hugging Face from the folder
# publish.py uploads: this file, app.py, requirements.txt, README.md and try_cord_v2.py.
FROM python:3.11-slim

# Hugging Face runs Spaces as user 1000.
RUN useradd -m -u 1000 user
USER user
ENV HOME=/home/user \
    PATH=/home/user/.local/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /home/user/app

# CPU-only torch: the free tier has no GPU, and the CUDA build is gigabytes bigger.
RUN pip install --user torch --index-url https://download.pytorch.org/whl/cpu
COPY --chown=user requirements.txt ./
RUN pip install --user -r requirements.txt

COPY --chown=user app.py try_cord_v2.py ./

EXPOSE 7860
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "7860"]
