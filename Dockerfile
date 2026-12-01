FROM python:3.11-slim

# ffmpeg: لفحص الصوت بصيغ غير WAV (MP3, M4A, ...)
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# قاعدة البيانات والشعارات والأصوات تُحفظ تحت هذا المسار (قرص دائم في الإنتاج)
ENV RAQEEB_DB=/var/data/raqeeb.db
RUN mkdir -p /var/data

EXPOSE 8000
CMD ["sh", "-c", "python -m uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
