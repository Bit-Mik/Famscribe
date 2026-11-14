FROM node:24-alpine AS assets
WORKDIR /build
COPY package.json package-lock.json tailwind.config.js ./
COPY frontend ./frontend
COPY apps ./apps
RUN npm ci --ignore-scripts && npm run build

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
COPY --from=assets /build/apps/common/static ./apps/common/static
RUN SECRET_KEY=static-build-only python manage.py collectstatic --noinput --settings=famscribe_project.settings_assets \
    && useradd --create-home appuser && mkdir -p private_media media && chown -R appuser:appuser /app
USER appuser
EXPOSE 8080
CMD ["gunicorn", "famscribe_project.wsgi:application", "--bind", "0.0.0.0:8080", "--workers", "3", "--timeout", "90"]
