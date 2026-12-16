# 개발용 이미지: 이 안에서만 의존성을 관리합니다.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# 의존성만 먼저 복사해서, 코드가 바뀌어도 패키지 설치 레이어는 캐시를 씁니다.
COPY requirements.txt .
RUN pip install -r requirements.txt

# .env는 .dockerignore로 제외됩니다. 비밀값은 실행할 때 compose가 넣어줍니다.
COPY . .

EXPOSE 5000

# 컨테이너 밖(브라우저)에서 접속하려면 0.0.0.0으로 띄워야 합니다.
CMD ["flask", "--app", "run:app", "run", "--host", "0.0.0.0", "--port", "5000", "--debug"]
