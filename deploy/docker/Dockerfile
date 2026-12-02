# 实验性。数据目录请挂载到 /data，不要把密钥写进镜像。
FROM python:3.12-slim
WORKDIR /opt/waimaoban
COPY . .
RUN pip install --no-cache-dir .
ENV WAIMAOBAN_DATA_DIR=/data
EXPOSE 8088
CMD ["waimaoban", "run"]
