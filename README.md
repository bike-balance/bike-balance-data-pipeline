# bike-balance-data-pipeline

## 프로젝트 목적

서울시 따릉이 데이터를 수집, 변환, 적재하는 데이터 파이프라인 프로젝트입니다.
최종적으로는 PostgreSQL/PostGIS 기반 Raw / Staging / Mart / Prediction 구조를 만들고, 백엔드와 분석에서 사용할 수 있는 데이터를 제공하는 것을 목표로 합니다.

## 현재 단계

현재는 19단계 Airflow Slack 상세 알림 단계입니다.

정식 머신러닝 예측 모델은 아직 구현하지 않았습니다.
이번 단계에서는 Airflow DAG 성공 알림에 처리 테이블, 적재 건수, 수집 기간, null row 수를 함께 보낼 수 있도록 구성합니다.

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

PostgreSQL 컨테이너를 먼저 실행한 뒤 파이프라인을 실행합니다.

```powershell
docker compose up -d
```

```powershell
python -m src.main
```

정상 실행 시 다음과 비슷한 문장이 출력됩니다.

```text
Bike Balance data pipeline initialized.
Collected rows: 1000
Transformed rows: 1000
Inserted rows: 1000
Staged rows: 1000
Mart latest rows: 1000
Prediction forecast rows: 1000
Rebalance recommendation rows: 1000
Pipeline summary saved: C:\...\logs\latest_pipeline_summary.json
```

## 환경변수 설정

실제 실행용 `.env` 파일은 Git에 올리지 않습니다.
처음 실행할 때는 예시 파일을 복사해서 사용합니다.

```powershell
Copy-Item .env.example .env
```

`.env` 파일의 `SEOUL_BIKE_API_KEY`에는 실제 서울시 Open API 인증키를 넣습니다.
실제 API KEY, DB 계정, DB 비밀번호는 코드에 직접 작성하지 않습니다.
Slack Webhook URL도 비밀값이므로 코드나 문서에 직접 작성하지 않고 `.env` 또는 Airflow 환경변수로 관리합니다.

## SQL 파일

현재 SQL 파일은 PostgreSQL 기준입니다.

```text
sql/001_create_schema.sql
sql/002_create_raw_tables.sql
sql/003_create_staging_tables.sql
sql/004_create_mart_tables.sql
sql/005_create_prediction_tables.sql
sql/006_add_mart_location_geometry.sql
sql/007_add_rebalance_recommendation_constraint.sql
sql/checks/001_bike_status_quality_checks.sql
```

`000_enable_postgis_extension.sql`은 PostGIS extension을 활성화합니다.
`001_create_schema.sql`은 `raw`, `staging`, `mart`, `prediction` 스키마를 만듭니다.
`002_create_raw_tables.sql`은 `raw.bike_station_status` 테이블과 조회용 인덱스를 만듭니다.
`003_create_staging_tables.sql`은 `staging.bike_station_status_cleaned` 테이블과 조회용 인덱스를 만듭니다.
`004_create_mart_tables.sql`은 `mart.latest_station_status` 테이블과 조회용 인덱스를 만듭니다.
`005_create_prediction_tables.sql`은 `prediction.station_demand_forecast`, `prediction.station_rebalance_recommendation` 테이블과 조회용 인덱스를 만듭니다.
`006_add_mart_location_geometry.sql`은 `mart.latest_station_status`에 PostGIS `location` geometry 컬럼과 GIST 인덱스를 추가합니다.
`007_add_rebalance_recommendation_constraint.sql`은 같은 예측 결과에 추천이 중복 저장되지 않도록 제약조건을 추가합니다.
`checks/001_bike_status_quality_checks.sql`은 raw, staging, mart 데이터 품질을 확인하는 조회용 SQL입니다.

## PostgreSQL 실행

Docker Compose로 로컬 PostgreSQL을 실행합니다.

```powershell
docker compose up -d
```

이 프로젝트의 DB 이미지는 백엔드 GIS 조회를 위해 PostGIS 기반 이미지를 사용합니다.

```text
postgis/postgis:16-3.4
```

컨테이너 최초 실행 시 `sql/` 폴더의 SQL 파일이 자동 실행됩니다.

```text
sql/000_enable_postgis_extension.sql
sql/001_create_schema.sql
sql/002_create_raw_tables.sql
sql/003_create_staging_tables.sql
sql/004_create_mart_tables.sql
sql/005_create_prediction_tables.sql
sql/006_add_mart_location_geometry.sql
sql/007_add_rebalance_recommendation_constraint.sql
```

컨테이너 상태 확인:

```powershell
docker compose ps
```

주의: PostgreSQL 초기화 SQL은 데이터 볼륨이 처음 만들어질 때만 자동 실행됩니다.
이미 생성된 볼륨이 있는 상태에서 SQL을 다시 적용하려면 직접 SQL을 실행하거나 볼륨 재생성 여부를 신중히 결정해야 합니다.
별도 `docker run -p 5432:5432` 방식으로 PostGIS 컨테이너를 동시에 띄우면 이 프로젝트의 PostgreSQL 컨테이너와 포트가 충돌할 수 있습니다.
기존 `postgres:15` 또는 `postgis/postgis:15-3.4` 볼륨을 PostgreSQL 16 기반 PostGIS 이미지로 바꾸려면 dump/restore 또는 볼륨 재생성이 필요합니다. 볼륨 재생성은 기존 로컬 데이터가 삭제되므로 신중히 진행합니다.

## 데이터 품질 점검

파이프라인 실행 후 아래 명령으로 raw, staging, mart 데이터 상태를 점검할 수 있습니다.

```powershell
python -m src.quality.bike_status_quality_check
```

수동 SQL 점검은 아래 명령으로 실행할 수 있습니다.

```powershell
docker compose exec -T postgres psql -U bike_user -d bike_balance -f /docker-entrypoint-initdb.d/checks/001_bike_status_quality_checks.sql
```

품질 점검은 데이터를 변경하지 않고 조회만 수행합니다.
결측, 음수 값, 좌표 범위 오류, staging 누락, mart 최신성, 예측/추천 row 수를 확인합니다.

## Prediction 적재 로직

예측 결과 적재 함수는 아래 파일에 있습니다.

```text
src/loaders/prediction_loader.py
```

현재는 예측 모델을 만들지 않고, 예측 결과 dict list를 받아 `prediction.station_demand_forecast`와 `prediction.station_rebalance_recommendation`에 저장하는 함수만 제공합니다.

## Baseline 예측

baseline 예측기는 아래 파일에 있습니다.

```text
src/predictors/baseline_predictor.py
```

현재 baseline은 최신 대여소 상태가 10분 뒤에도 유지된다고 가정합니다.
정확한 머신러닝 모델이 아니라, `mart -> prediction` 흐름을 먼저 연결하기 위한 기준 예측입니다.

## Baseline 재배치 추천

baseline 재배치 추천기는 아래 파일에 있습니다.

```text
src/predictors/rebalance_recommender.py
```

현재 기준은 단순합니다.

- 예측 자전거 수가 3대 이하이면 `ADD_BIKES`
- 예측 거치율이 90 이상이면 `REMOVE_BIKES`
- 그 외에는 `HOLD`

## Airflow DAG 초안

Airflow DAG 파일은 아래 위치에 있습니다.

```text
dags/collect_bike_status_dag.py
```

이 DAG는 10분마다 `python -m src.main`을 실행하는 초안입니다.
현재 DAG 흐름은 `run_bike_status_pipeline -> run_quality_checks`입니다.
Airflow Docker 환경에서는 프로젝트 경로를 `BIKE_BALANCE_PROJECT_DIR` 환경변수로 맞출 수 있습니다.
현재 로컬 Windows 환경에는 Airflow를 직접 설치하지 않고, 추후 Docker 기반 Airflow 환경에서 실행하는 방향입니다.

## Slack 알림

Airflow DAG 알림은 Slack Incoming Webhook으로 전송합니다.

```text
SLACK_WEBHOOK_URL=
SLACK_NOTIFY_ON_SUCCESS=false
```

`SLACK_WEBHOOK_URL`에는 Slack에서 발급받은 Webhook URL을 넣습니다.
이 값은 비밀값이므로 Git에 올리지 않습니다.
기본값은 실패 알림만 보내는 설정입니다.
성공 알림까지 받고 싶으면 `SLACK_NOTIFY_ON_SUCCESS=true`로 설정합니다.
성공 알림은 `logs/latest_pipeline_summary.json` 파일을 읽어서 아래와 비슷한 형태로 전송합니다.

```text
[Bike Balance ETL 성공]
table: raw.bike_station_status
rows: 1,000
period: 2026-07-15 14:00:00 ~ 2026-07-15 14:00:00
null rows: 0
staging rows: 1,000
mart rows: 1,000
forecast rows: 1,000
recommendation rows: 1,000
```

Airflow callback 코드는 아래 파일에 있습니다.

```text
src/notifications/slack_notifier.py
```

## 향후 개발 단계

1. Airflow Docker 실행 환경 구성
2. 예측 모델 학습/추론 코드 추가
