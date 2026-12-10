FROM python:3.12-slim

WORKDIR /app

# Requirements first: Docker caches this layer, so library installs only
# re-run when the shopping list itself changes.
COPY requirements.txt .

RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Production server (step 10). gunicorn reads the port from the PORT env
# var that Render sets. The same image serves the API and the cron job
# (the cron runs `python -m scripts.run_due_splits` instead).
CMD ["sh", "-c", "gunicorn 'app:create_app()' --bind 0.0.0.0:${PORT:-5000} --workers 2"]
