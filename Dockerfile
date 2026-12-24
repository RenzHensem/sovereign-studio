FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    SOVEREIGN_STUDIO_HOST=0.0.0.0

WORKDIR /app
COPY requirements.txt .
RUN apt-get update \
    && apt-get install -y --no-install-recommends blender ffmpeg fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir -r requirements.txt
RUN blender -b -noaudio --python-expr "import bpy; s=bpy.context.scene; s.render.engine='CYCLES'; s.cycles.device='CPU'; s.cycles.samples=1; s.render.resolution_x=32; s.render.resolution_y=32; s.render.filepath='/tmp/sovereign-blender-smoke.png'; bpy.ops.render.render(write_still=True)" \
    && test -s /tmp/sovereign-blender-smoke.png \
    && rm /tmp/sovereign-blender-smoke.png
COPY . .

EXPOSE 10000
CMD ["python", "server.py"]
