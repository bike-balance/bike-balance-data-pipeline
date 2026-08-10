# Analysis Data Contract

분석과 예측 학습의 기본 테이블은 `mart`입니다. `raw`는 원본 추적과 재처리 확인용이고, 일반 분석은 정제된 mart를 우선 사용합니다.

## 데이터 구분

| 데이터 | 기본 테이블 | 의미 | 분석 시 주의점 |
| --- | --- | --- | --- |
| 대여소 상태 스냅샷 | `raw.bike_station_status` | 10분 단위 수집 시점의 대여 가능 자전거 상태 | 초 단위 실시간이 아닌 마지막 수집 시점 기준 준실시간 상태 |
| 최신 상태 | `mart.latest_station_status` | 대여소별 최신 스냅샷 1건 | 이력 분석에는 적합하지 않음 |
| 대여/반납 수요 | `mart.station_demand_5min` | 대여소별 5분 단위 대여/반납 건수 | 원본 제공이 약 5일 지연됨 |
| 서울 관측 날씨 | `mart.seoul_weather_hourly` | 서울 지점 108의 시간별 과거 관측값 | 전날(D-1)까지 제공되며 예보가 아님 |
| 서울 예보 날씨 | `mart.seoul_weather_forecast_hourly` | 발표판별 서울 시간별 단기예보 | 예측 생성 시점 이전에 발표된 최신 판만 사용 |
| 시간당 수요 예측 v1 | `prediction.station_demand_hourly_forecast` | 6시간 뒤 한 시간의 대여·반납 예상 건수 | 미래 재고·재배치 수량이 아니며 v1은 날씨를 사용하지 않음 |

## 수요 분석 mart

`mart.station_demand_5min`은 대여소별·5분 단위로 한 행을 가집니다.

| 컬럼 | 타입 | 설명 |
| --- | --- | --- |
| `station_id` | `VARCHAR(50)` | 분석 기준 대여소 ID |
| `station_name` | `VARCHAR(200)` | 대여소 이름 |
| `demand_at` | `TIMESTAMP` | 5분 집계 시각 |
| `rental_count` | `INTEGER` | 해당 대여소에서 출발한 대여 건수 |
| `return_count` | `INTEGER` | 해당 대여소로 도착한 반납 건수 |
| `net_bike_change` | `INTEGER` | `return_count - rental_count` |

`net_bike_change`가 음수면 해당 시간대에 대여가 더 많아 자전거가 순감소한 것이고, 양수면 반납이 더 많아 순증가한 것입니다.

중복 방지 키는 `(station_id, demand_at)`입니다. 같은 날짜를 재실행해도 mart는 upsert됩니다.

## 적재 범위와 backfill

- 2026년 1~6월: 서울시 월별 ZIP을 한 번 backfill합니다. 월별 ZIP 내부의 날짜별 CSV를 순차 처리합니다.
- 2026년 7월 이후: Airflow `load_bike_trip_od` DAG가 매일 실행일 기준 5일 전 일별 파일을 적재합니다.
- 월별 ZIP의 특정 날짜 CSV가 0행일 수 있습니다. 2026년 1~6월 backfill에서는 `2026-05-16`, `2026-05-17`, `2026-06-29`, `2026-06-30`이 이 경우였습니다. 원본 데이터가 없는 날짜로 별도 확인하며, 임의로 0이 아닌 값으로 보정하지 않습니다.
- 일별 Airflow DAG는 `catchup=False`입니다. 따라서 DAG 활성화 전의 과거 7월 데이터가 필요하면 일별 backfill 명령으로 명시적으로 적재합니다.

월별 재적재 명령:

```powershell
python -m src.trip_od_main --start-month 2026-01 --end-month 2026-06
```

## 원본과 정제 단계

| 단계 | 테이블 | 역할 |
| --- | --- | --- |
| raw | `raw.bike_trip_od_5min` | ZIP CSV의 날짜, 집계기준, 시간대, 출발/도착 대여소, 승객 수 원문과 파일 행 번호 보존 |
| staging | `staging.bike_trip_od_cleaned` | 날짜/시간, 대여소 ID, 승객 수를 타입 변환하고 유효 여부와 검증 메시지 저장 |
| mart | `mart.station_demand_5min` | 출발시간을 대여량, 도착시간을 반납량으로 대여소별 5분 집계 |

staging은 다음을 검증합니다.

- `origin_station_id`, `destination_station_id` 필수 여부
- `demand_at`의 날짜와 5분 단위 시간 형식
- 승객 수 숫자 변환과 음수 여부
- 원본 집계 기준이 출발/도착 중 하나인지 여부

## 서울 시간별 관측 날씨 mart

`mart.seoul_weather_hourly`은 기상청 ASOS 서울 지점 `108`의 과거 시간별 관측값입니다.

| 컬럼 | 타입 | 설명 |
| --- | --- | --- |
| `weather_at` | `TIMESTAMP` | Asia/Seoul 기준 정각 |
| `weather_station_id` | `VARCHAR(20)` | ASOS 지점 번호. 현재 `108` |
| `temperature_c` | `DOUBLE PRECISION` | 기온(섭씨) |
| `precipitation_mm` | `DOUBLE PRECISION` | 강수량(mm). 원본 결측은 `NULL` |
| `humidity_pct` | `DOUBLE PRECISION` | 상대습도(0~100%) |
| `wind_speed_mps` | `DOUBLE PRECISION` | 풍속(m/s) |
| `snowfall_cm` | `DOUBLE PRECISION` | 원본 `hr3Fhsc`의 3시간 신적설(cm), 없으면 `NULL` |
| `weather_condition` | `VARCHAR(100)` | 원본 현상번호 `dmstMtphNo`, 없으면 `NULL` |

원본 강수량이 비어 있으면 비가 오지 않았다고 가정하지 않고 `NULL`로 유지합니다. `0.0`은 기상청 원본이 명시적으로 `0`을 제공한 경우입니다.

수요와 날씨의 기본 조인 기준:

```sql
SELECT
    demand.station_id,
    demand.demand_at,
    demand.rental_count,
    demand.return_count,
    weather.temperature_c,
    weather.precipitation_mm,
    weather.humidity_pct,
    weather.wind_speed_mps,
    weather.snowfall_cm
FROM mart.station_demand_5min AS demand
LEFT JOIN mart.seoul_weather_hourly AS weather
    ON DATE_TRUNC('hour', demand.demand_at) = weather.weather_at
   AND weather.weather_station_id = '108';
```

시간별 관측값이 누락될 수 있으므로 모델 학습 전에 날씨 컬럼의 `NULL`을 확인합니다. 결측 처리 방식은 분석 단계에서 결정하고 원본 파이프라인에서 임의로 0을 채우지 않습니다.

## 서울 시간별 예보 날씨 mart

`mart.seoul_weather_forecast_hourly`은 서울 대표 동네예보 격자 `60/127`의 단기예보 발표판 이력입니다. 기존 관측 날씨 테이블과 역할이 다릅니다.

| 컬럼 | 타입 | 설명 |
| --- | --- | --- |
| `forecast_issued_at` | `TIMESTAMP` | 기상청이 예보를 발표한 Asia/Seoul 시각 |
| `forecast_at` | `TIMESTAMP` | 예보 대상 정각 |
| `grid_x`, `grid_y` | `INTEGER` | 서울 대표 격자. 현재 `60`, `127` |
| `temperature_c` | `DOUBLE PRECISION` | 예보 기온(섭씨) |
| `precipitation_mm` | `DOUBLE PRECISION` | 정확한 숫자로 해석 가능한 강수량. 범위형 원문은 `NULL` |
| `precipitation_value_raw` | `VARCHAR(100)` | 강수량 원문 |
| `precipitation_probability_pct` | `DOUBLE PRECISION` | 강수확률(0~100%) |
| `humidity_pct` | `DOUBLE PRECISION` | 상대습도(0~100%) |
| `wind_speed_mps` | `DOUBLE PRECISION` | 숫자로 제공된 풍속(m/s) |
| `wind_speed_value_raw` | `VARCHAR(100)` | 풍속 원문 |
| `snowfall_cm` | `DOUBLE PRECISION` | 정확한 숫자로 해석 가능한 신적설. 범위형 원문은 `NULL` |
| `snowfall_value_raw` | `VARCHAR(100)` | 신적설 원문 |
| `sky_condition_code` | `VARCHAR(20)` | 하늘상태 코드 |
| `precipitation_type_code` | `VARCHAR(20)` | 강수형태 코드 |

기본키는 `(grid_x, grid_y, forecast_issued_at, forecast_at)`입니다. 따라서 같은 `forecast_at`도 발표시각이 다르면 모두 보존됩니다.

현재 이후 발표판은 Airflow가 API로 누적하고, 2026년 과거 발표판은 기상자료개방포털 월별 파일셋으로 backfill합니다. 파일셋의 UTC 시각은 Asia/Seoul로 변환되며, `TMP`, `SKY`, `PTY`, `POP`, `PCP`, `SNO`, `REH`, `WSD`를 사용합니다. 원본에 `POP`이 없는 과거 ZIP도 허용하므로 `precipitation_probability_pct`의 결측 여부는 분석 전에 확인합니다.

운영 예측 또는 walk-forward 검증에서는 `prediction_issued_at` 이후에 발표된 예보를 사용하면 미래 정보 누출이 생깁니다. 아래처럼 예보 대상 시각별로 당시 사용 가능했던 최신 발표판 하나만 선택합니다.

```sql
SELECT DISTINCT ON (forecast.forecast_at)
    forecast.*
FROM mart.seoul_weather_forecast_hourly AS forecast
WHERE forecast.forecast_issued_at <= :prediction_issued_at
  AND forecast.forecast_at >= :prediction_issued_at
  AND forecast.grid_x = 60
  AND forecast.grid_y = 127
ORDER BY
    forecast.forecast_at,
    forecast.forecast_issued_at DESC;
```

강수량과 적설량의 결측 및 범위형 원문은 임의로 0이나 대표값으로 바꾸지 않습니다. `강수없음`, `적설없음`처럼 원본이 무강수·무적설을 명시한 경우만 `0.0`입니다.

기상청 파일셋의 `-99`, `-999`, `-999.9` 계열 결측 코드는 staging에서 invalid로 기록되고 mart의 해당 날씨 변수는 `NULL`입니다. 분석 모델에서는 이 값을 실제 기온·습도·풍속이나 0으로 해석하지 않습니다.

## 시간당 수요 예측 v1

`prediction.station_demand_hourly_forecast`는 Airflow 논리 정각마다 6시간 뒤 한 시간의 대여·반납 수요를 계산합니다. 예를 들어 `prediction_issued_at = 2026-08-10 09:00:00`이면 `forecast_at = 2026-08-10 15:00:00`이고, 예측값은 15:00 이상 16:00 미만 구간의 예상 건수입니다.

v1 계산 규칙:

- `mart.station_demand_5min`의 서로 다른 `demand_at`이 288개인 날짜만 완전 적재일로 봅니다.
- 학습에는 `prediction_issued_at` 날짜보다 이전인 완전 적재일만 사용합니다.
- 대여소의 `first_valid_demand_date`는 완전 적재일의 유효한 행 중 `rental_count + return_count > 0`인 최초 날짜입니다. 특정 요일을 뜻하지 않습니다.
- 과거 같은 요일·시간 평균 75%와 완전 적재된 7일 전 같은 시간 수요 25%를 혼합합니다.
- 대여와 반납을 따로 판단하며, 해당 방향의 7일 전 수요가 5건 이상이면 혼합값 대신 7일 전 값을 사용합니다.
- 프로필은 첫 유효 수요 관측일부터 최신 완전 학습일까지 최소 28일이고 같은 요일의 완전 적재일이 최소 4일일 때 정상입니다.
- 완전 적재일에 대여소 활동 행이 없으면 해당 수요를 0으로 포함하지만, 미적재·불완전 날짜는 분모와 합계에서 제외합니다.

상태 의미:

| 상태 | 의미 |
| --- | --- |
| `PREDICTED_PROFILE` | 4주 프로필과 완전 적재된 7일 전 값이 모두 있음 |
| `FALLBACK_PROFILE` | 7일 전 날짜가 없지만 4주 프로필이 있어 순수 프로필을 사용 |
| `FALLBACK_SAME_WEEK` | 프로필 이력은 부족하지만 완전한 7일 전 값을 사용 |
| `UNAVAILABLE_NEW_STATION` | 신규 대여소이며 프로필과 7일 전 값을 만들 수 없음 |
| `UNAVAILABLE_SOURCE_DELAY` | 신규가 아니지만 원본 지연·불완전으로 입력을 만들 수 없음 |

`training_data_end_at`은 해당 논리 실행에서 cutoff를 통과한 완전 적재일의 `MAX(demand_at)`이며 같은 실행의 모든 대여소 행에 동일합니다. 완전 적재일이 없으면 `NULL`입니다. v1은 날씨를 섞지 않으므로 `weather_forecast_issued_at`도 항상 `NULL`입니다.

동일한 `(station_id, prediction_issued_at, forecast_at)`을 재실행하면 upsert합니다. 따라서 누락 원본을 backfill한 뒤 같은 논리 시각을 다시 계산하면 행을 추가하지 않고 fallback 상태와 예측값을 갱신합니다.

```sql
SELECT
    station_id,
    station_name,
    prediction_issued_at,
    forecast_at,
    predicted_rental_count,
    predicted_return_count,
    predicted_net_bike_change,
    prediction_status,
    training_data_end_at
FROM prediction.station_demand_hourly_forecast
WHERE prediction_issued_at = :prediction_issued_at
ORDER BY station_id;
```

## 대표 분석 쿼리

대여소별 시간대 수요:

```sql
SELECT
    station_id,
    station_name,
    DATE_PART('hour', demand_at) AS hour_of_day,
    SUM(rental_count) AS rentals,
    SUM(return_count) AS returns,
    SUM(net_bike_change) AS net_bike_change
FROM mart.station_demand_5min
GROUP BY station_id, station_name, DATE_PART('hour', demand_at)
ORDER BY station_id, hour_of_day;
```

자전거가 많이 빠지는 시간대 후보:

```sql
SELECT
    station_id,
    station_name,
    demand_at,
    rental_count,
    return_count,
    net_bike_change
FROM mart.station_demand_5min
WHERE net_bike_change < 0
ORDER BY net_bike_change ASC, demand_at DESC
LIMIT 100;
```

## 품질 점검

분석 전에는 `sql/checks/002_bike_trip_od_quality_checks.sql` 또는 아래 명령을 사용합니다.

```powershell
python -m src.quality.bike_trip_od_quality_check --date 2026-07-23
python -m src.quality.hourly_demand_forecast_quality_check --prediction-issued-at 2026-08-10T09:00
```

수요 원본은 중복, 음수 승객 수, 필수 ID 및 시간 결측, 하루 288개 `demand_at`, mart의 집계 차이와 `net_bike_change` 계산을 확인합니다. 시간당 예측은 serving 키 중복, 유효 대여소 커버리지, 상태별 NULL 규칙, 음수, net 계산, 360분 horizon과 v1 모델 계약을 확인합니다.
