# bike-balance-data-pipeline

## 프로젝트 목적

서울시 따릉이 데이터를 수집, 변환, 적재하는 데이터 파이프라인 프로젝트입니다.
최종적으로는 PostgreSQL 기반 Raw / Staging / Mart / Prediction 구조를 만들고, 백엔드와 분석에서 사용할 수 있는 데이터를 제공하는 것을 목표로 합니다.

## 현재 단계

현재는 5단계 DB 스키마 SQL 작성 단계입니다.

아직 DB 연결, Docker Compose, Airflow DAG는 구현하지 않았습니다.
이번 단계에서는 PostgreSQL에 만들 스키마와 raw 테이블 DDL을 `sql/`에 작성했습니다.

Java의 `application.properties` 또는 `application.yml`처럼, Python에서는 `.env` 파일에 환경별 설정값을 두고 `python-dotenv`로 읽을 수 있습니다.

## Python 버전

이 프로젝트는 Python 3.11 기준으로 개발합니다.

가상환경을 만들 때도 Python 3.11을 사용하는 것을 권장합니다.

```powershell
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
```

## 실행 확인

아래 명령으로 최소 실행 코드가 동작하는지 확인할 수 있습니다.

```powershell
python -m src.main
```

정상 실행 시 다음과 비슷한 문장이 출력됩니다.

```text
Bike Balance data pipeline initialized.
Collected rows: 1000
Transformed rows: 1000
```

## 환경변수 설정

실제 실행용 `.env` 파일은 Git에 올리지 않습니다.
처음 실행할 때는 예시 파일을 복사해서 사용합니다.

```powershell
Copy-Item .env.example .env
```

`.env` 파일의 `SEOUL_BIKE_API_KEY`에는 실제 서울시 Open API 인증키를 넣습니다.
실제 API KEY, DB 계정, DB 비밀번호는 코드에 직접 작성하지 않습니다.

## SQL 파일

현재 SQL 파일은 PostgreSQL 기준입니다.

```text
sql/001_create_schema.sql
sql/002_create_raw_tables.sql
```

`001_create_schema.sql`은 `raw`, `staging`, `mart`, `prediction` 스키마를 만듭니다.
`002_create_raw_tables.sql`은 `raw.bike_station_status` 테이블과 조회용 인덱스를 만듭니다.

## 향후 개발 단계

1. Docker Compose 기반 PostgreSQL 실행 환경 구성
2. PostgreSQL 연결 및 raw 테이블 적재 구현
3. Airflow DAG 초안 작성
4. staging, mart, prediction 영역으로 확장
