FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY twin ./twin
COPY replayer ./replayer
COPY tests ./tests
COPY data/sets_clean.csv data/sessions.csv data/validacion.json data/prep_data.py ./data/
ENV PYTHONUNBUFFERED=1
CMD ["python","twin/twin.py"]
