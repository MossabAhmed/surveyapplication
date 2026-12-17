FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN SECRET_KEY=build python manage.py collectstatic --no-input && useradd -r app && chown -R app /app
USER app
EXPOSE 8000
# Migrations run at start, then the server.
CMD ["sh", "-c", "python manage.py migrate --no-input && python manage.py bootstrap_deployment && exec gunicorn project.wsgi"]
