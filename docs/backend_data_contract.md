# Backend Data Contract

이 문서는 백엔드와 데이터 파이프라인 사이의 조회 책임을 정리합니다. 실제 API 키, DB 비밀번호, 개인 `.env` 값은 문서와 Git에 작성하지 않습니다.

## 책임 경계

| 담당 | 책임 |
| --- | --- |
| 데이터 파이프라인 | 서울시 데이터 수집, raw/staging/mart/prediction 적재, 이력 관리 |
| 백엔드 | 지도/대여소 상세 API, 사용자 기능, Redis 캐시, 최신성 판단과 fallback 응답 |

백엔드는 pipeline의 raw, staging, mart 테이블에 직접 적재하지 않습니다. 서울시 API fallback으로 받은 데이터도 백엔드 응답에만 사용하고, DB 적재 책임은 데이터 파이프라인에 둡니다.

## 현재 상태 조회 계약

기본 조회 테이블은 `mart.latest_station_status`입니다. 이 데이터는 10분 주기로 적재되는 **마지막 수집 시점 기준 준실시간 최신 상태**이며, 초 단위 실시간 데이터가 아닙니다.

1. 백엔드는 `mart.latest_station_status`를 먼저 조회합니다.
2. `collected_at`이 현재 시각 기준 15분 이내이면 mart 데이터를 응답합니다.
3. mart 데이터가 없거나 15분보다 오래되면 백엔드가 서울시 `bikeList` API를 직접 호출해 fallback 응답을 만듭니다.
4. fallback 성공 결과는 응답에만 사용합니다. `raw`, `staging`, `mart`에 직접 쓰지 않습니다.
5. fallback도 실패하면 마지막 mart 데이터를 `stale=true`로 응답하는 정책은 백엔드에서 별도로 결정합니다.

최신성 확인 예시:

```sql
SELECT
    station_id,
    station_name,
    parking_bike_count,
    rack_count,
    rack_rate,
    latitude,
    longitude,
    collected_at,
    collected_at >= CURRENT_TIMESTAMP - INTERVAL '15 minutes' AS is_fresh
FROM mart.latest_station_status
ORDER BY station_id;
```

권장 응답 필드:

| 필드 | 설명 |
| --- | --- |
| `collected_at` | mart 수집 시각 또는 fallback API 응답 시각 |
| `data_source` | `mart` 또는 `seoul_api_fallback` |
| `stale` | 선택 필드. 오래된 mart 데이터를 대체 응답할 때 `true` |

## 조회 테이블과 컬럼

| 항목 | 값 |
| --- | --- |
| 기본 테이블 | `mart.latest_station_status` |
| 보조 위치 컬럼 | `location GEOMETRY(Point, 4326)` |
| 시간 기준 | `collected_at` |
| 대여소 기준 | `station_id` |

| 컬럼 | 타입 | 설명 |
| --- | --- | --- |
| `station_id` | `VARCHAR(50)` | 따릉이 대여소 ID |
| `station_name` | `VARCHAR(200)` | 대여소 이름 |
| `parking_bike_count` | `INTEGER` | 마지막 수집 시점의 대여 가능 자전거 수 |
| `rack_count` | `INTEGER` | 거치대 수 |
| `rack_rate` | `NUMERIC(7,2)` | 거치율 또는 공유 비율 |
| `latitude` | `DOUBLE PRECISION` | 위도 |
| `longitude` | `DOUBLE PRECISION` | 경도 |
| `collected_at` | `TIMESTAMP` | pipeline 수집 시각 |
| `updated_at` | `TIMESTAMP` | mart 갱신 시각 |

아래 이름은 데이터 파이프라인, 백엔드, 분석 사이의 계약입니다.

```text
station_id
station_name
parking_bike_count
rack_count
rack_rate
latitude
longitude
collected_at
```

## 백엔드 연동 범위와 우선순위

현재 백엔드 MVP가 직접 조회할 필수 테이블은 2개입니다. 재배치 추천과 시간당 수요 예측은 해당 화면 또는 운영자 기능이 확정될 때 선택적으로 연동합니다.

| 구분 | 테이블 | 백엔드 용도 | 현재 연동 여부 |
| --- | --- | --- | --- |
| 필수 | `mart.latest_station_status` | 현재 대여소 상태와 지도 위치 | 연동 대상 |
| 필수 | `prediction.station_demand_forecast` | 10분 후 예상 자전거 수와 거치율 | 연동 대상 |
| 선택 | `prediction.station_rebalance_recommendation` | 자전거 추가·회수·유지 추천 | 운영자 기능 확정 시 연동 |
| 선택 | `prediction.station_demand_hourly_forecast` | 6시간 뒤 한 시간 동안의 대여·반납 수요 | 분석·향후 기능 |

백엔드는 `raw`, `staging` 및 모델 학습용 `mart.station_demand_5min`을 직접 조회하지 않습니다.

## 10분 후 자전거 수 예측 계약

`prediction.station_demand_forecast`는 대여소별 미래 대여 가능 자전거 수와 거치율을 저장합니다. `forecast_target_at`은 백엔드 조회 시각이 아니라 예측 대상이 되는 미래 시각입니다.

| 컬럼 | 설명 |
| --- | --- |
| `station_id`, `station_name` | 대여소 식별 정보 |
| `forecast_target_at` | 예측 대상 미래 시각 |
| `forecast_created_at` | 예측 결과를 생성한 시각 |
| `prediction_horizon_minutes` | 예측 생성 기준에서 대상 시각까지의 분 단위 간격. 현재 10분 |
| `predicted_parking_bike_count` | 예측 대상 시각의 예상 이용 가능 자전거 수 |
| `predicted_rack_rate` | 예측 대상 시각의 예상 거치율 |
| `model_name`, `model_version` | 사용한 모델과 버전 |
| `source_collected_at` | 예측에 사용한 상태 데이터의 수집 시각 |
| `created_at` | 예측 행이 DB에 삽입된 시각 |

현재 구현은 `current_value_baseline`입니다. 마지막 수집 상태를 10분 후 예상값으로 사용하는 초기 기준 모델이므로, 학습 모델이 계산한 실제 변화량으로 표현하지 않습니다. 백엔드는 응답에 `forecast_target_at`, `source_collected_at`, `model_name`, `model_version`을 포함하는 것을 권장합니다.

가장 가까운 미래 예측 조회 예시:

```sql
SELECT DISTINCT ON (station_id)
    station_id,
    station_name,
    forecast_target_at,
    forecast_created_at,
    prediction_horizon_minutes,
    predicted_parking_bike_count,
    predicted_rack_rate,
    model_name,
    model_version,
    source_collected_at
FROM prediction.station_demand_forecast
WHERE forecast_target_at >= CURRENT_TIMESTAMP
ORDER BY station_id, forecast_target_at, forecast_created_at DESC;
```

## 재배치 추천 선택 계약

`prediction.station_rebalance_recommendation`은 현재 백엔드 MVP의 필수 조회 테이블이 아닙니다. 운영자용 재배치 화면이나 기능이 확정될 때 연동합니다.

현재 추천은 `prediction.station_demand_forecast`의 baseline 결과를 사용하는 초기 규칙 기반 추천입니다.

| 조건 | `recommendation_type` | 추천 수량 |
| --- | --- | --- |
| 예상 자전거 수가 3대 이하 | `ADD_BIKES` | 최소 5대가 되도록 추가 |
| 예상 거치율이 90% 이상 | `REMOVE_BIKES` | 3대 회수 |
| 그 외 | `HOLD` | 0대 |

이 결과는 인접 대여소, 이동 거리, 차량 경로, 운송 용량을 고려한 최적화 결과가 아닙니다. 백엔드는 이를 실제 운영 지시로 표현하지 않고 초기 참고 추천으로만 사용합니다.

## 분석용 수요 테이블

`mart.station_demand_5min`은 대여/반납 분석과 예측 학습용입니다. 서울시 원본이 약 5일 지연되므로, 지도 API의 현재 상태를 이 테이블로 응답하지 않습니다.

| 컬럼 | 설명 |
| --- | --- |
| `station_id`, `station_name` | 대여소 식별 정보 |
| `demand_at` | 5분 집계 시각 |
| `rental_count` | 해당 시각 대여 건수 |
| `return_count` | 해당 시각 반납 건수 |
| `net_bike_change` | `return_count - rental_count` |

## 시간당 수요 예측 조회 계약

`prediction.station_demand_hourly_forecast`는 `forecast_at`부터 한 시간 동안 예상되는 대여·반납 건수를 제공합니다. v1은 매시 정각의 `prediction_issued_at`을 기준으로 6시간 뒤를 예측합니다.

이 테이블은 현재 백엔드 MVP의 필수 연동 대상이 아닙니다. 시간대별 수요 전망 화면이나 관련 기능이 확정될 때 선택적으로 연동합니다.

이 예측은 미래 재고가 아닙니다. `predicted_rental_count`를 현재 자전거 수에서 바로 빼거나 `predicted_net_bike_change`를 재배치 수량으로 사용하지 않습니다. 미래 대여 가능 자전거 수는 기존 `prediction.station_demand_forecast`, 재배치 추천은 `prediction.station_rebalance_recommendation`의 별도 책임입니다.

| 컬럼 | 설명 |
| --- | --- |
| `prediction_issued_at` | 예측을 생성한 Airflow 논리 시각 |
| `forecast_at` | 한 시간 예측 구간의 시작 시각 |
| `predicted_rental_count`, `predicted_return_count` | 해당 한 시간의 예상 대여·반납 건수 |
| `predicted_net_bike_change` | `predicted_return_count - predicted_rental_count` |
| `prediction_status` | 정상, fallback 또는 unavailable 상태 |
| `training_data_end_at` | 해당 실행에서 사용한 최신 완전 적재 수요 시각 |

대여소의 특정 예측 구간을 조회하는 예시입니다.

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
    status_reason,
    training_data_end_at
FROM prediction.station_demand_hourly_forecast
WHERE station_id = :station_id
  AND forecast_at >= CURRENT_TIMESTAMP
ORDER BY forecast_at, prediction_issued_at DESC;
```

`UNAVAILABLE_NEW_STATION`과 `UNAVAILABLE_SOURCE_DELAY`는 예측값이 `NULL`입니다. 백엔드는 이를 0건 예측으로 바꾸지 않고 상태와 사유를 함께 전달합니다.

## 로컬 개발 DB

| 항목 | 값 |
| --- | --- |
| DBMS | PostgreSQL + PostGIS |
| Host/Port | 개인 `.env`의 `DB_HOST`, `DB_PORT` |
| Database/User/Password | 개인 `.env`의 `DB_NAME`, `DB_USER`, `DB_PASSWORD` |
| JDBC URL | `jdbc:postgresql://${DB_HOST}:${DB_PORT}/${DB_NAME}` |
| Docker Image | `postgis/postgis:16-3.4` |

로컬 접속 값은 별도 보안 채널로만 공유합니다.
