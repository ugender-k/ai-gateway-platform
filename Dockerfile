FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml ./
RUN python - <<'PY'
import subprocess
import sys
import tomllib
from pathlib import Path

project = tomllib.loads(Path("pyproject.toml").read_text())
Path("constraints.txt").write_text("\n".join(project["tool"]["uv"]["constraint-dependencies"]))
subprocess.run([sys.executable, "-m", "pip", "install", "--no-cache-dir", "-c",
                "constraints.txt", *project["project"]["dependencies"]], check=True)
PY
COPY src/ai_gateway ai_gateway
COPY services services
USER 10001:10001
ENTRYPOINT ["python","-m","uvicorn"]
