# bike-balance-data-pipeline

서울시 전체 따릉이 대여소 데이터를 수집하고 PostgreSQL/PostGIS에 적재하는 데이터 파이프라인입니다.

이 레포는 백엔드의 즉시 응답 기능과 분석/예측용 이력 적재를 구분합니다. 현재 상태 데이터는 초 단위 실시간이 아니라, **마지막 수집 시점 기준 준실시간 최신 상태**입니다.

## 파이프라인 구성

### 1. 대여소 현재 상태 파이프라인

```text
서울시 bikeList API
  -> raw.bike_station_status
  -> staging.bike_station_status_cleaned
  -> mart.latest_station_status
```

- Airflow가 10분마다 실행합니다.
- 서울시 `bikeList` API의 최대 조회 건수인 1,000건에 맞춰 페이지를 반복 호출합니다.
- `list_total_count`를 보조 종료 정보로 사용하되, 마지막 페이지가 1,000건보다 작은지도 함께 확인해 누락을 막습니다.
- 동일한 `station_id`가 여러 페이지에서 오면 첫 번째 행만 남겨 한 수집 배치 안의 중복 적재를 막습니다.

### 2. 분석용 대여/반납 수요 파이프라인

```text
서울시 5분 단위 대여소별 출발지/도착지 승객수 ZIP
  -> raw.bike_trip_od_5min
  -> staging.bike_trip_od_cleaned
  -> mart.station_demand_5min
```

- 이 파이프라인은 백엔드의 현재 상태 조회용이 아닙니다.
- 시간대별 대여/반납 패턴 분석과 예측 모델 학습용 이력을 만듭니다.
- 서울시 원본은 매일 갱신되지만 보통 실행일 기준 약 5일 전 데이터가 제공됩니다.
- 원본의 `출발시간` 행은 `rental_count`, `도착시간` 행은 `return_count`로 집계합니다.
- `net_bike_change`는 `return_count - rental_count`입니다. 양수면 자전거 순증가, 음수면 순감소입니다.

공식 원본: [서울시 공공자전거 따릉이 대여소별 대여/반납 승객수 정보](https://data.seoul.go.kr/dataList/OA-21229/F/1/datasetView.do)

### 3. 분석용 서울 시간별 관측 날씨 파이프라인

```text
기상청 ASOS 시간자료 API, 서울 지점 108
  -> raw.seoul_weather_hourly
  -> staging.seoul_weather_hourly_cleaned
  -> mart.seoul_weather_hourly
```

- 시간대별 수요 분석과 예측 모델 학습에 사용하는 과거 관측 날씨입니다.
- `weather_at`은 Asia/Seoul 기준 정각이며 수요의 `DATE_TRUNC('hour', demand_at)`과 연결합니다.
- 강수량과 신적설 결측은 `NULL`로 보존하고, 원본이 명시적으로 `0`일 때만 `0.0`으로 적재합니다.
- 미래 예보는 기존 관측 테이블을 변경하지 않고 별도 스냅샷 파이프라인에 저장합니다.

공식 원본: [기상청 지상(종관, ASOS) 시간자료 조회서비스](https://www.data.go.kr/en/data/15057210/openapi.do)

### 4. 운영 예측용 서울 시간별 예보 날씨 파이프라인

```text
기상청 단기예보 API와 과거 파일셋, 서울 격자 60/127
  -> raw.seoul_weather_forecast_snapshot
  -> staging.seoul_weather_forecast_cleaned
  -> mart.seoul_weather_forecast_hourly
```

- `forecast_issued_at`은 기상청이 예보를 발표한 시각이고 `forecast_at`은 예보 대상 시각입니다.
- 같은 예보 대상 시각도 발표판마다 별도 행으로 보존하여 과거 예보를 덮어쓰지 않습니다.
- 현재 이후의 발표판은 API로 계속 수집하고, 2026년 과거 발표판은 기상자료개방포털의 월별 파일셋 ZIP으로 backfill합니다.
- 과거 파일의 UTC 발표시각은 적재 전에 Asia/Seoul 시각으로 변환합니다.
- 강수량과 적설량의 범위형 원문은 숫자로 임의 변환하지 않고 원문을 보존하며, 숫자 컬럼은 `NULL`로 둡니다.

공식 원본: [기상청 API허브 동네예보 조회](https://apihub.kma.go.kr/apiList.do?apiMov=%ED%86%B5%EB%B3%B4%EB%AC%B8&seqApi=10&seqApiSub=286), [기상자료개방포털 단기예보 파일셋](https://data.kma.go.kr/data/rmt/rmtList.do?code=420&pgmNo=572)

### 5. 시간당 대여소 수요 예측 v1

```text
mart.station_demand_5min + mart.latest_station_status
  -> 시간 단위 수요와 과거 요일·시간 프로필 계산
  -> prediction.station_demand_hourly_forecast
```

- Airflow 논리 실행 시각으로부터 6시간 뒤 한 시간 동안의 대여·반납 건수를 예측합니다.
- 7일 전 같은 시간 수요 25%와 과거 같은 요일·시간 평균 75%를 혼합합니다. 방향별 7일 전 수요가 5건 이상이면 해당 방향은 7일 전 값을 그대로 사용합니다.
- 완전 적재일은 서로 다른 `demand_at`이 288개인 날짜입니다. 미적재·불완전 날짜는 0으로 만들지 않고 학습에서 제외합니다.
- 원본 지연이나 신규 대여소는 fallback 또는 unavailable 상태로 명시하며, 사용할 수 없는 예측값을 임의로 0으로 채우지 않습니다.
- 이 결과는 **한 시간 동안 발생할 수요 건수**입니다. 미래 대여 가능 자전거 수, 거치율 또는 재배치 수량이 아닙니다.

## 주요 폴더

```text
src/
  collectors/   # 서울시 API와 ZIP 파일을 내려받는 코드
  transforms/   # 원본을 raw/staging 형태로 바꾸고 검증하는 코드
  loaders/      # PostgreSQL raw, staging, mart 적재 코드
  predictors/   # 과거 수요로 시간당 예측을 계산하는 코드
  monitoring/   # Airflow 성공 알림에 사용할 실행 요약 코드
  quality/      # 데이터 품질 점검 코드
  main.py       # 대여소 현재 상태 파이프라인 진입점
  trip_od_main.py # 대여/반납 수요 파이프라인 진입점
  weather_main.py # 서울 시간별 관측 날씨 파이프라인 진입점
  weather_forecast_main.py # 서울 시간별 예보 스냅샷 파이프라인 진입점
  weather_forecast_backfill_main.py # 과거 예보 월별 ZIP backfill 진입점
  hourly_demand_forecast_main.py # 시간당 수요 예측 진입점
dags/           # Airflow DAG
sql/            # 스키마, 테이블, 품질 점검 SQL
docs/           # 백엔드/분석/DB 협업 계약 문서
```

## Python 3.11 환경 준비

```powershell
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
```

## 환경변수 설정

예시 파일을 복사해 개인 실행용 `.env`를 만듭니다.

```powershell
Copy-Item .env.example .env
```

필수 설정값:

| 변수 | 설명 |
| --- | --- |
| `SEOUL_BIKE_API_KEY` | 서울시 `bikeList` API 인증키 |
| `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD` | PostgreSQL 연결 정보 |
| `COLLECT_START_INDEX` | 상태 API 시작 번호. 기본값 `1` |
| `COLLECT_PAGE_SIZE` | 상태 API 한 페이지 크기. 최대 `1000` |
| `COLLECT_MAX_PAGES` | 비정상 응답 시 무한 반복을 막는 최대 페이지 수 |
| `TRIP_OD_DELAY_DAYS` | 대여/반납 원본의 기본 지연 일수. 기본값 `5` |
| `TRIP_OD_REQUEST_TIMEOUT_SECONDS` | 대여/반납 ZIP 다운로드 제한 시간 |
| `KMA_ASOS_API_KEY` | 공공데이터포털에서 발급받은 ASOS 시간자료 일반 인증키(Decoding) |
| `KMA_ASOS_API_BASE_URL` | 기상청 ASOS 시간자료 API 주소 |
| `KMA_ASOS_STATION_ID` | 서울 대표 ASOS 지점 번호. 기본값 `108` |
| `WEATHER_REQUEST_TIMEOUT_SECONDS` | ASOS API 요청 제한 시간 |
| `KMA_FORECAST_API_KEY` | 기상청 API허브에서 발급받은 단기예보 인증키 |
| `KMA_FORECAST_API_BASE_URL` | 기상청 API허브 동네예보 단기예보 주소 |
| `KMA_FORECAST_GRID_X`, `KMA_FORECAST_GRID_Y` | 서울 대표 예보 격자. 기본값 `60`, `127` |
| `FORECAST_REQUEST_TIMEOUT_SECONDS` | 단기예보 API 요청 제한 시간 |
| `FORECAST_RELEASE_DELAY_MINUTES` | 공식 발표시각 이후 수집 대기 시간. 기본값 `15` |

`.env`에는 실제 API 키와 비밀번호가 들어가므로 Git에 올리지 않습니다.

## PostgreSQL/PostGIS 실행

```powershell
docker compose up -d --build
docker compose ps
```

DB 컨테이너를 처음 만들 때 `sql/`의 초기화 SQL이 자동 실행됩니다. 이미 DB 볼륨이 만들어진 상태라면 새 SQL 파일은 자동 적용되지 않습니다. 이번에 추가한 대여/반납 테이블은 아래처럼 한 번 적용합니다.

```powershell
docker compose exec -T postgres psql -U <DB_USER> -d <DB_NAME> -f /docker-entrypoint-initdb.d/008_create_bike_trip_od_tables.sql
docker compose exec -T postgres psql -U <DB_USER> -d <DB_NAME> -f /docker-entrypoint-initdb.d/009_expand_rack_rate_precision.sql
docker compose exec -T postgres psql -U <DB_USER> -d <DB_NAME> -f /docker-entrypoint-initdb.d/010_create_seoul_weather_tables.sql
docker compose exec -T postgres psql -U <DB_USER> -d <DB_NAME> -f /docker-entrypoint-initdb.d/011_create_seoul_weather_forecast_tables.sql
docker compose exec -T postgres psql -U <DB_USER> -d <DB_NAME> -f /docker-entrypoint-initdb.d/012_create_station_demand_hourly_forecast.sql
```

`<DB_USER>`, `<DB_NAME>`에는 개인 `.env`에 설정한 값을 넣습니다.

## 실행 방법

### 대여소 현재 상태 수집

```powershell
python -m src.main
```

서울 전체 대여소를 페이지 단위로 수집한 뒤 raw, staging, mart를 갱신합니다.

### 대여/반납 수요 기본 적재

실행일 기준 5일 전 파일을 적재합니다.

```powershell
python -m src.trip_od_main
```

특정 날짜를 다시 적재할 수 있습니다.

```powershell
python -m src.trip_od_main --date 2026-07-23
```

지정 기간 backfill도 가능합니다. 초기에는 여러 해를 자동으로 받지 않고, 필요한 기간만 명시적으로 실행합니다.

```powershell
python -m src.trip_od_main --start-date 2026-07-20 --end-date 2026-07-23
```

2026년 1~6월처럼 과거 월별 ZIP으로 제공되는 기간은 월별 backfill 명령을 사용합니다. 월별 ZIP 안의 날짜별 CSV를 하루씩 처리하므로, 반년치 데이터를 한 번에 메모리에 올리지 않습니다.

```powershell
python -m src.trip_od_main --month 2026-01
python -m src.trip_od_main --start-month 2026-01 --end-month 2026-06
```

월별 backfill은 과거 이력을 채우는 일회성 작업입니다. 7월 이후 신규 데이터는 `load_bike_trip_od` DAG가 일별 파일을 계속 적재합니다.

이 저장소에서 실행한 2026년 1~6월 backfill에서는 서울시 원본 ZIP 안의 `2026-05-16`, `2026-05-17`, `2026-06-29`, `2026-06-30` CSV가 0행이었습니다. 이는 파이프라인이 만든 0건이 아니라 서울시가 빈 원본 파일을 제공한 경우이므로, 임의 데이터를 넣지 않고 원본 상태 그대로 남깁니다.

`load_bike_trip_od` DAG는 `catchup=False`이므로, DAG를 켜기 전의 과거 7월 일별 파일을 자동으로 소급 적재하지 않습니다. 7월의 특정 기간도 채워야 하면 기존 일별 backfill 명령을 사용합니다.

```powershell
python -m src.trip_od_main --start-date 2026-07-01 --end-date 2026-07-31
```

서울시가 해당 날짜 파일을 아직 ZIP으로 공개하지 않았다면 `load_bike_trip_od` DAG는 4시간 간격으로 3회 더 재시도합니다. 처음 실행을 포함해 최대 4회 모두 실패하면 task는 failed 상태로 남고 기존 Slack 실패 알림이 전송됩니다. 미공개 파일을 성공으로 처리하거나 건너뛰지는 않습니다.

대상 날짜는 `TRIP_OD_DELAY_DAYS` 환경변수로 결정합니다. 서울시의 실제 공개 시점이 계속 늦어지면 운영 환경의 이 값을 조정한 뒤 Airflow 컨테이너를 다시 생성합니다. ZIP이 아닌 응답 중 HTML은 미공개 파일로 처리하지만, 인증 오류, 서버 오류, 손상된 ZIP, 기타 형식 오류는 각각 실패 원인을 구분해 기록합니다.

### 서울 시간별 관측 날씨 적재

기본 실행은 기상청에서 제공 가능한 전날(D-1) 서울 지점 `108` 자료를 적재합니다.

```powershell
python -m src.weather_main
```

특정 날짜 또는 기간을 다시 적재할 수 있습니다.

```powershell
python -m src.weather_main --date 2026-03-01
$weatherEndDate = (Get-Date).AddDays(-1).ToString("yyyy-MM-dd")
python -m src.weather_main --start-date 2026-01-01 --end-date $weatherEndDate
```

같은 날짜를 다시 실행해도 `(weather_station_id, weather_at)` 기준으로 mart가 갱신되며 raw와 staging에 중복 행이 추가되지 않습니다. 기상청 원본의 빈 강수량은 비가 오지 않았다는 뜻으로 단정하지 않고 `NULL`로 유지합니다.

### 서울 시간별 예보 스냅샷 적재

기본 실행은 기상청의 가장 최근 공식 발표판을 적재합니다.

```powershell
python -m src.weather_forecast_main
```

운영 API가 제공하는 최근 발표판은 발표시각을 지정해 다시 적재할 수 있습니다.

```powershell
python -m src.weather_forecast_main --issued-at 2026-08-03T08:00
```

오래된 발표판은 기상자료개방포털에서 서울 격자 `60/127`의 `TMP`, `SKY`, `PTY`, `POP`, `PCP`, `SNO`, `REH`, `WSD` 항목을 월별 ZIP으로 내려받아 적재합니다. `POP`은 선택 항목이며 나머지 7개 항목은 필수입니다. 큰 기간을 한 번에 요청하면 빈 ZIP이 생성될 수 있으므로 한 달씩 내려받고, ZIP은 `data/`처럼 Git에서 제외된 경로에 보관합니다.

```powershell
python -m src.weather_forecast_backfill_main --source-zip C:\path\to\2026-01.zip
python -m src.weather_forecast_backfill_main --source-zip C:\path\to\2026-01.zip C:\path\to\2026-02.zip
```

과거 파일 시각은 UTC이므로 코드에서 9시간을 더해 Asia/Seoul로 저장합니다. 같은 ZIP을 다시 실행하면 raw와 staging은 중복 삽입하지 않고, 같은 `(grid_x, grid_y, forecast_issued_at, forecast_at)` mart 행만 갱신합니다. 응답이 없던 발표판이나 결측값을 임의로 만들거나 0으로 채우지 않습니다.

정제 규칙을 변경한 뒤 저장된 raw를 기준으로 staging과 mart를 다시 만들려면 아래 명령을 사용합니다. raw 원문은 변경하지 않습니다.

```powershell
python -m src.weather_forecast_reprocess_main --start-issued-at 2026-01-01T11:00 --end-issued-at 2026-08-10T08:00
```

### 시간당 대여소 수요 예측

운영 실행은 Airflow 논리 시각을 정각으로 전달합니다. 아래 예시는 2026-08-10 09:00에 예측을 발행하고, 6시간 뒤인 15:00부터 16:00까지의 대여·반납 수요를 계산합니다.

```powershell
python -m src.hourly_demand_forecast_main --prediction-issued-at 2026-08-10T09:00
```

같은 논리 시각을 다시 실행하면 `(station_id, prediction_issued_at, forecast_at)` 기준으로 기존 행을 갱신합니다. 모델 상태나 이름이 달라져도 serving 행이 중복되지 않습니다.

## Airflow DAG

| DAG | 실행 주기 | 역할 |
| --- | --- | --- |
| `collect_bike_status` | 10분마다 | 서울 전체 대여소의 준실시간 최신 상태 수집 |
| `load_bike_trip_od` | 매일 03:00 | 실행일 기준 5일 전 5분 단위 대여/반납 수요 적재 |
| `load_seoul_weather` | 매일 05:30 | 전날 서울 ASOS 시간별 관측 날씨 적재 |
| `load_seoul_weather_forecast` | 매일 02:20부터 3시간마다 | 서울 단기예보 발표판 스냅샷 적재 |
| `predict_station_demand_hourly` | 매시 정각 | 논리 시각 기준 6시간 뒤의 한 시간 대여·반납 수요 예측 |

Airflow 컨테이너를 실행한 뒤 DAG를 unpause하면 됩니다. 수동 날짜 적재와 backfill은 위의 Python 명령으로 실행합니다.

## 데이터 품질 점검

```powershell
python -m src.quality.bike_status_quality_check
python -m src.quality.bike_trip_od_quality_check --date 2026-07-23
python -m src.quality.seoul_weather_quality_check --date 2026-03-01
python -m src.quality.seoul_weather_forecast_quality_check --issued-at 2026-08-03T08:00
python -m src.quality.seoul_weather_forecast_backfill_quality_check --start-issued-at 2026-01-01T11:00 --end-issued-at 2026-02-01T08:00
python -m src.quality.hourly_demand_forecast_quality_check --prediction-issued-at 2026-08-10T09:00
```

SQL로도 확인할 수 있습니다.

```text
sql/checks/001_bike_status_quality_checks.sql
sql/checks/002_bike_trip_od_quality_checks.sql
sql/checks/003_seoul_weather_quality_checks.sql
sql/checks/004_seoul_weather_forecast_quality_checks.sql
```

대여/반납 점검은 raw/staging/mart 건수, 원본 중복, 음수 승객 수, 필수 대여소 ID 및 `demand_at` 결측, mart 대여/반납 집계와 `net_bike_change` 계산을 확인합니다.

날씨 점검은 24개 정각 관측의 누락, 중복, 습도 범위, 음수 강수량·풍속·신적설, raw에서 staging으로 이동하지 않은 행을 확인합니다. 자세한 출처와 필드 제약은 [날씨 데이터 출처](docs/weather_data_source.md)를 참고합니다.

예보 점검은 발표판별 raw/staging/mart 건수, 카테고리 중복, 발표시각보다 이른 예보 대상, 값 범위, 강수·적설 원문 보존 여부를 확인합니다. 월별 backfill 점검은 적재 범위의 중복 키, 시각 범위, 7개 필수 항목과 선택 `POP`, 대상시각별 발표판 개수도 함께 확인합니다. 출처와 과거 자료 범위는 [예보 날씨 데이터 출처](docs/weather_forecast_data_source.md)를 참고합니다.

시간당 수요 예측 점검은 현재 유효 대여소 대비 행 커버리지, serving 키 중복, 상태별 NULL 규칙, 음수 예측값, 순변화 계산, v1의 360분 horizon과 모델 계약을 확인합니다.

## 협업 문서

- [백엔드 데이터 계약](docs/backend_data_contract.md)
- [분석 데이터 계약](docs/analysis_data_contract.md)
- [DB 스키마](docs/db_schema.md)

백엔드는 기본적으로 `mart.latest_station_status`를 조회합니다. 데이터가 15분보다 오래됐거나 없을 때만 서울시 API를 직접 fallback 호출하며, fallback 결과를 pipeline DB에 적재하지 않습니다.
