# CV Reader API

PDF CV extraction API (FastAPI + Sentence Transformers on CPU) that extracts summaries, education, work experience, certifications, skills, projects, and contact links.

## VPS Target

- Minimum: 2 vCPU, 4 GB RAM
- Recommended: 2 vCPU, 8 GB RAM
- All services run with Docker Compose: `cv-matcher-api`, `cv-matcher-reference-worker`, `redis`, `postgres`
- PyTorch threads are capped at 2 (`OMP_NUM_THREADS=2`, `TORCH_NUM_THREADS=2`), the model runs on CPU, and the worker runs as a single process
- Container memory limits: API 1.5 GB, worker 256 MB, Redis 128 MB, PostgreSQL 512 MB
- Measured in a 2 vCPU / 4 GB container: API idle ~450 MB, full stack idle ~645 MB, extraction peak ~672 MB, average extraction ~3.7 seconds/CV

## Running on a VPS

```bash
cp .env.example .env  # optional, change the database password
docker compose up -d --build
```

The API is available at `http://<vps-ip>:8001`.

```bash
curl -X POST http://127.0.0.1:8001/match \
  -F "file=@benchmark/cv1.pdf;type=application/pdf" \
  -F "job_description="
```

Database migrations and reference data synchronization run automatically when the worker container starts.

## Endpoints

- `POST /match` — upload a PDF (multipart `file`) and optional `job_description`; max 10 MB (configurable via `MAX_UPLOAD_BYTES`)
- `GET /reference-data/{reference_type}` — read reference data (`institutions`, `job_titles`, `majors`, `locations`, `companies`, `certifications`, `hard_skills`, `soft_skills`, `project_roles`)
- `POST /reference-data` — enqueue new reference data into Redis for the worker to process

## Benchmark

Ground truth files are in `benchmark/cv*_ground_truth.json`, and PDFs are in `benchmark/cv*.pdf`.

```bash
docker compose run --rm cv-matcher-api \
  python benchmark/run_benchmark.py
```

Or without Compose:

```bash
docker run --rm --cpus=2 --memory=4g \
  -e OMP_NUM_THREADS=2 -e MKL_NUM_THREADS=2 -e TOKENIZERS_PARALLELISM=false \
  -v "$PWD:/app" cv-reader:bench \
  python benchmark/run_benchmark.py
```

Benchmark results (average across **7 documents**, 2 vCPU / 4 GB, CPU model):

- Overall score: **0.9425**
- Average per-field scores: linkedin 1.0, summary 0.97, education 0.97, experience 0.96, certifications 1.0, skills 0.75, projects 0.95
- Average extraction time: **3.66 seconds/CV**
- Peak RSS: **672 MB**

## Configuration

Important environment variables:

- `DB_CONNECTION`, `DB_HOST`, `DB_PORT`, `DB_DATABASE`, `DB_USERNAME`, `DB_PASSWORD` — PostgreSQL connection (default host `postgres`, port `5432`, user `postgres`, database `cv_matcher_db`)
- `REDIS_URL` — default `redis://redis:6379/0`
- `MAX_UPLOAD_BYTES` — default 10 MB
- `OMP_NUM_THREADS`, `TORCH_NUM_THREADS` — default 2
