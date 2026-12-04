FROM pytorch/pytorch:2.10.0-cuda13.0-cudnn9-runtime@sha256:1f57418aedd9a4d0d3a59646619e1d4f82cacc33817247cead4f749e1f452d4b
ENV DEBIAN_FRONTEND=noninteractive PYTHONUNBUFFERED=1 STUDIO_PROFILE=nube48 STUDIO_STORAGE=global COMFY_ROOT=/opt/ComfyUI STUDIO_CACHE=/runpod-volume/anime-studio
RUN apt-get update && apt-get install -y --no-install-recommends git ffmpeg libgl1 libglib2.0-0 && rm -rf /var/lib/apt/lists/*
WORKDIR /opt/anime-studio
COPY cloud/setup.py cloud/setup.py
COPY vendor/ vendor/
RUN python cloud/setup.py --comfy /opt/ComfyUI && python -m pip install runpod==1.12.0 boto3==1.40.76
COPY handler.py studio.py loras.py personaje-loras.json modelos.json suite.json ./
COPY serverless/handler.py serverless/schema.json serverless/__init__.py serverless/
# Workflows and character images travel with requests, not inside the container.
CMD ["python", "-u", "handler.py"]
