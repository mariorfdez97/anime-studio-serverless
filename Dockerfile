FROM pytorch/pytorch:2.10.0-cuda13.0-cudnn9-runtime@sha256:1f57418aedd9a4d0d3a59646619e1d4f82cacc33817247cead4f749e1f452d4b
ENV DEBIAN_FRONTEND=noninteractive PYTHONUNBUFFERED=1 STUDIO_PROFILE=nube48 STUDIO_STORAGE=cached STUDIO_MODEL=klein COMFY_ROOT=/opt/ComfyUI STUDIO_CACHE=/tmp/anime-studio HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
RUN apt-get update && apt-get install -y --no-install-recommends git ffmpeg libgl1 libglib2.0-0 && rm -rf /var/lib/apt/lists/*
WORKDIR /opt/anime-studio
COPY cloud/setup.py cloud/setup.py
RUN python cloud/setup.py --comfy /opt/ComfyUI --images-only && python -m pip install runpod==1.12.0 boto3==1.40.76
COPY serverless/character-models.json serverless/character-models.json
COPY cloud/bake_aux.py cloud/bake_aux.py
# Build downloads only public auxiliaries; GPU runtime does not download weights.
RUN python cloud/bake_aux.py --model klein
COPY handler.py studio.py loras.py personaje-loras.json modelos.json suite.json ./
COPY serverless/handler.py serverless/cached_models.py serverless/schema.json serverless/__init__.py serverless/
CMD ["python", "-u", "handler.py"]
