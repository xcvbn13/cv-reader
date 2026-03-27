FROM python:3.11-slim

WORKDIR /app

# system dependency (untuk pdfplumber)
RUN apt-get update && apt-get install -y \
    build-essential \
    poppler-utils \
    && rm -rf /var/lib/apt/lists/*

# copy requirements dulu (agar docker cache efektif)
COPY requirements.txt .

# install dependency lain
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir \
    --extra-index-url https://download.pytorch.org/whl/cpu \
    -r requirements.txt

# copy project
COPY . .

# expose port
EXPOSE 8000

# run fastapi
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]