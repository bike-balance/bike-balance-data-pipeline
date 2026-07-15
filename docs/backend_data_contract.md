# Backend Data Contract

이 문서는 백엔드 팀과 공유할 따릉이 데이터 파이프라인의 DB 접속 정보와 컬럼 계약을 정리한 문서입니다.

실제 API KEY, 실제 DB 비밀번호, 개인 `.env` 파일 내용은 공유하지 않습니다. 아래 DB 정보는 로컬 개발 Docker PostgreSQL/PostGIS 기준입니다.

## 로컬 개발 DB 접속 정보

| 항목 | 값 |
| --- | --- |
| DBMS | PostgreSQL + PostGIS |
| Host | `localhost` |
| Port | `5432` |
| Database | 로컬 `.env`의 `DB_NAME` |
| Username | 로컬 `.env`의 `DB_USER` |
| Password | 로컬 `.env`의 `DB_PASSWORD` |
| JDBC URL | `jdbc:postgresql://${DB_HOST}:${DB_PORT}/${DB_NAME}` |
| Docker Image | `postgis/postgis:16-3.4` |

Spring Boot 예시:

```properties
spring.datasource.url=jdbc:postgresql://${DB_HOST}:${DB_PORT}/${DB_NAME}
spring.datasource.username=${DB_USER}
spring.datasource.password=${DB_PASSWORD}
spring.datasource.driver-class-name=org.postgresql.Driver
```

주의:

- DB 사용자와 비밀번호는 `.env`에만 저장하고, 별도 보안 채널로 공유해야 합니다.
- `.env.example`에는 실제 접속값을 작성하지 않습니다.
- `.env` 파일은 git에 올리지 않습니다.
- 별도 PostGIS 컨테이너를 `5432` 포트로 동시에 띄우면 이 프로젝트 DB 컨테이너와 충돌할 수 있습니다.

## 스키마 역할

| Schema | 역할 |
| --- | --- |
| `raw` | 외부 API에서 수집한 원천 데이터를 저장 |
| `staging` | raw 데이터를 정제하는 중간 영역 |
| `mart` | 백엔드/분석에서 조회하기 좋은 가공 테이블 영역 |
| `prediction` | 예측 결과와 재배치 추천 결과 저장 |

현재 초기 적재 확인은 `raw.bike_station_status`를 기준으로 할 수 있습니다.
백엔드 조회용 기본 테이블은 `mart.latest_station_status`입니다.
예측 기능을 붙일 때는 `prediction.station_demand_forecast`와 `prediction.station_rebalance_recommendation`을 별도 조회 테이블로 사용합니다.
예측 결과 적재는 `src/loaders/prediction_loader.py`의 loader 함수에서 담당합니다.
현재 baseline 예측은 `mart.latest_station_status`의 최신 값을 10분 뒤 예측값으로 그대로 저장하는 기준 예측입니다.
현재 baseline 재배치 추천은 예측 자전거 수와 예측 거치율 기준으로 `ADD_BIKES`, `REMOVE_BIKES`, `HOLD`를 저장합니다.

## 현재 공유 테이블

| 항목 | 값 |
| --- | --- |
| Schema | `mart` |
| Table | `latest_station_status` |
| Full table name | `mart.latest_station_status` |
| 의미 | 대여소별 마지막 수집 시점 기준 최신 상태 |

참고: raw 적재 검증이나 원본 추적이 필요하면 `raw.bike_station_status`를 확인합니다.

## 컬럼 계약

아래 컬럼명은 백엔드, 분석, 데이터 파이프라인 간 계약이므로 협의 없이 변경하지 않습니다.

| 컬럼명 | 타입 | 설명 | 백엔드 사용 여부 |
| --- | --- | --- | --- |
| `collected_at` | `TIMESTAMP` | 데이터 수집 실행 시각 | 필수 |
| `station_id` | `VARCHAR(50)` | 따릉이 대여소 ID | 필수 |
| `station_name` | `VARCHAR(200)` | 따릉이 대여소 이름 | 필수 |
| `parking_bike_count` | `INTEGER` | 현재 대여 가능한 자전거 수 | 필수 |
| `rack_count` | `INTEGER` | 거치대 총 개수 | 필수 |
| `rack_rate` | `NUMERIC(5,2)` | 거치율 또는 공유 비율 | 필수 |
| `latitude` | `DOUBLE PRECISION` | 대여소 위도 | 필수 |
| `longitude` | `DOUBLE PRECISION` | 대여소 경도 | 필수 |
| `location` | `GEOMETRY(Point,4326)` | PostGIS 위치 좌표 | 선택 |
| `updated_at` | `TIMESTAMP` | mart 테이블 갱신 시각 | 선택 |

백엔드에서 우선 사용하면 좋은 핵심 컬럼:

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

## 샘플 조회 쿼리

전체 대여소 최신 상태 조회:

```sql
SELECT
    station_id,
    station_name,
    parking_bike_count,
    rack_count,
    rack_rate,
    latitude,
    longitude,
    collected_at
FROM mart.latest_station_status
ORDER BY station_id;
```

특정 대여소의 최근 상태 조회:

```sql
SELECT
    station_id,
    station_name,
    parking_bike_count,
    rack_count,
    rack_rate,
    latitude,
    longitude,
    collected_at
FROM mart.latest_station_status
WHERE station_id = 'ST-10';
```

raw 기준 임시 지도 마커용 최소 컬럼:

```sql
SELECT
    station_id,
    station_name,
    parking_bike_count,
    rack_count,
    latitude,
    longitude
FROM raw.bike_station_status
WHERE collected_at = (
    SELECT MAX(collected_at)
    FROM raw.bike_station_status
);
```

mart 기준 지도 마커용 최소 컬럼:

```sql
SELECT
    station_id,
    station_name,
    parking_bike_count,
    rack_count,
    latitude,
    longitude
FROM mart.latest_station_status;
```

mart 기준 PostGIS 위치 컬럼 조회:

```sql
SELECT
    station_id,
    station_name,
    parking_bike_count,
    rack_count,
    latitude,
    longitude,
    ST_AsText(location) AS location_wkt
FROM mart.latest_station_status;
```

특정 좌표 주변 대여소 조회 예시:

```sql
SELECT
    station_id,
    station_name,
    parking_bike_count,
    ST_Distance(
        location::geography,
        ST_SetSRID(ST_MakePoint(126.9780, 37.5665), 4326)::geography
    ) AS distance_meters
FROM mart.latest_station_status
WHERE location IS NOT NULL
ORDER BY distance_meters
LIMIT 20;
```

예측 결과 조회 예시:

```sql
SELECT
    station_id,
    station_name,
    forecast_target_at,
    predicted_parking_bike_count,
    predicted_rack_rate,
    model_name,
    model_version
FROM prediction.station_demand_forecast
WHERE forecast_target_at >= CURRENT_TIMESTAMP
ORDER BY forecast_target_at, station_id;
```

재배치 추천 조회 예시:

```sql
SELECT
    station_id,
    station_name,
    recommendation_type,
    recommended_bike_count,
    reason,
    forecast_target_at
FROM prediction.station_rebalance_recommendation
WHERE forecast_target_at >= CURRENT_TIMESTAMP
ORDER BY forecast_target_at, station_id;
```

## 백엔드에 전달할 요약 메시지

```text
로컬 개발 DB는 PostgreSQL이고 접속 정보는 아래와 같습니다.

- JDBC URL: jdbc:postgresql://${DB_HOST}:${DB_PORT}/${DB_NAME}
- username/password: `DB_USER`, `DB_PASSWORD`를 별도 보안 채널로 전달
- 백엔드 조회용 테이블: mart.latest_station_status
- GIS 위치 컬럼: mart.latest_station_status.location
- 예측 결과 테이블: prediction.station_demand_forecast
- 재배치 추천 테이블: prediction.station_rebalance_recommendation
- 원본 확인용 테이블: raw.bike_station_status

우선 백엔드에서 사용할 컬럼은 아래 8개입니다.

- station_id
- station_name
- parking_bike_count
- rack_count
- rack_rate
- latitude
- longitude
- collected_at

이 컬럼명은 데이터 파이프라인/백엔드/분석 간 계약이라 임의 변경하지 않는 방향입니다.
실제 운영 DB 비밀번호나 API KEY는 문서/깃에 올리지 않고 별도 보안 채널로 공유해야 합니다.
```
