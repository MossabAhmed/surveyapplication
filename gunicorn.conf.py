"""Read automatically by gunicorn. Suits small servers (512 MB)."""
import os

bind = f"0.0.0.0:{os.environ.get('PORT', '8000')}"
workers = int(os.environ.get("WEB_CONCURRENCY", "2"))
threads = 4
timeout = 60
max_requests = 1000
max_requests_jitter = 100
accesslog = "-"
