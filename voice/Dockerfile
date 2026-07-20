FROM python:3.12-slim

WORKDIR /app

# System deps needed by some pipecat audio extras
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Port 8001 — the healthcare portal owns 8000 (and the frontend 3000).
EXPOSE 8001

# --ws-ping-interval / --ws-ping-timeout keep the Exotel WebSocket leg alive
# during conversational pauses and detect a half-open peer within ~30s. Without
# these, Starlette sends no server-initiated pings and NAT / tunnel / carrier
# proxies idle-close the socket during dead-air — the "silent then dropped"
# signature the StopAwareExotelSerializer already documents. Kept in sync with
# the Makefile voice-local target.
CMD ["uvicorn", "server:app", "--host", "0.0.0.0", "--port", "8001", \
     "--ws-ping-interval", "20", "--ws-ping-timeout", "10"]
