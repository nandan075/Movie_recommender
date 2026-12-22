"""Report service status without treating pending model validation as a process failure."""

import os
import urllib.request
from urllib.error import HTTPError

from dotenv import load_dotenv

load_dotenv()
api = os.getenv("VITE_API_BASE_URL", "http://localhost:3000/api/v1")
ml = os.getenv("ML_SERVICE_URL", "http://localhost:8000")
for url in [
    api + "/health/live",
    api + "/health/ready",
    ml + "/health/live",
    ml + "/health/ready",
    ml + "/model/info",
]:
    try:
        with urllib.request.urlopen(url, timeout=6) as r:
            print(url, r.status, r.read().decode())
    except HTTPError as exc:
        if exc.code != 503 or url != ml + "/health/ready":
            raise
        print(url, exc.code, exc.read().decode())
