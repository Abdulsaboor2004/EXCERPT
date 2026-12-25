FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && mkdir /app/data && chown 10001:10001 /app/data
COPY excerpt /app/excerpt
COPY examples /app/examples
COPY LICENSE /app/
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
USER 10001:10001
ENTRYPOINT ["python", "-m", "excerpt"]
CMD ["watch"]
