FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# GeoDjango only needs the GDAL, GEOS and PROJ shared libraries (it loads them with ctypes),
# so install just the runtime package gdal-bin, which pulls them all in.
# No compilers, no -dev headers and no GDAL Python bindings: a much smaller image and a faster build.
RUN apt-get update \
    && apt-get install --yes --no-install-recommends binutils gdal-bin \
    && rm -rf /var/lib/apt/lists/*

# Install Python dependencies first so this layer is cached when only the code changes
COPY requirements.txt .
RUN pip install -r requirements.txt

# Copy project files
COPY . .

# Collect static files into /app/staticfiles at build time.
# Dummy values only satisfy settings.py; collectstatic doesn't touch the database.
RUN SECRET_KEY=build-only DATABASE_NAME=x DATABASE_USER=x DATABASE_PASSWORD=x \
    DATABASE_HOST=x DATABASE_PORT=5432 python manage.py collectstatic --noinput

# Run as a normal user instead of root (if the app is ever compromised, the attacker isn't root)
RUN useradd --create-home appuser
USER appuser

EXPOSE 8000

# Production server: gunicorn with 3 worker processes (runserver is dev-only)
CMD ["gunicorn", "gym_finder.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "3"]