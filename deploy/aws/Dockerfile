# The pilot's hourly job: the paper accounts, then the executor. Draft: build and test it before relying on it.
FROM python:3.14-slim
WORKDIR /app
COPY pyproject.toml README.md LICENSE NOTICE ./
COPY lab ./lab
COPY agents/rules-guard-v2/tools ./agents/rules-guard-v2/tools
COPY deploy/aws/run.sh ./run.sh
RUN pip install --no-cache-dir . awscli && chmod +x run.sh && mkdir -p paper data
# No keys are baked in: ECS injects them from Secrets Manager as environment variables at run time.
ENTRYPOINT ["./run.sh"]
