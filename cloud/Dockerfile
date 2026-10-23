FROM python:3.12-slim
WORKDIR /service
COPY cloud/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt
COPY cloud ./cloud
ENV PORT=8080
EXPOSE 8080
CMD ["sh", "-c", "exec uvicorn cloud.telegram_relay:create_app --factory --host 0.0.0.0 --port ${PORT}"]
