FROM python:3.11-slim-bookworm

# ── System deps: Chrome + fonts ──────────────────────────────────────────────
RUN apt-get update && apt-get install -y --no-install-recommends \
    wget gnupg ca-certificates \
    fonts-liberation libappindicator3-1 libasound2 libatk-bridge2.0-0 \
    libatk1.0-0 libcups2 libdbus-1-3 libgdk-pixbuf2.0-0 libgtk-3-0 \
    libnspr4 libnss3 libx11-xcb1 libxcomposite1 libxdamage1 libxrandr2 \
    xdg-utils libgbm1 libxss1 \
    && wget -q -O /tmp/chrome.deb \
       "https://dl.google.com/linux/direct/google-chrome-stable_current_amd64.deb" \
    && apt-get install -y /tmp/chrome.deb \
    && rm /tmp/chrome.deb \
    && apt-get clean && rm -rf /var/lib/apt/lists/*

# ── App ───────────────────────────────────────────────────────────────────────
WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Pre-install ChromeDriver; redirect UC driver cache to /tmp so it's always writable
RUN seleniumbase install chromedriver && \
    chmod -R 777 /usr/local/lib/python3.11/site-packages/seleniumbase/drivers/

COPY . .

# Cache and reports are stored in a volume-mounted directory
RUN mkdir -p /data

ENV CACHE_FILE=/data/rentcast_cache.json
ENV OUTPUT_DIR=/tmp/reports
ENV PORT=8765
ENV UC_DRIVER_DIR=/tmp/sb_drivers
ENV ROLL_YEAR=2025

EXPOSE 8765

RUN mkdir -p /data /tmp/reports

CMD ["python", "app.py"]
