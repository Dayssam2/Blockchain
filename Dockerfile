FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
ENV BIND_HOST=0.0.0.0 PYTHONUNBUFFERED=1
# NODE=medecin|patient1|patient2|admin|directeur  (variable d'environnement)
CMD ["python", "node.py"]
