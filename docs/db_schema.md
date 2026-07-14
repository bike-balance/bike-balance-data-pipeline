# DB Schema

이 문서는 DB 오가니제이션과 공유할 따릉이 데이터 파이프라인의 스키마/테이블 정의 초안입니다.

실제 운영 DB 비밀번호와 개인 `.env` 값은 이 문서에 작성하지 않습니다.

## Database

| 항목 | 값 |
| --- | --- |
| DBMS | PostgreSQL + PostGIS |
| Database | `bike_balance` |
| 로컬 Host | `localhost` |
| 로컬 Port | `5432` |
| 로컬 Docker Image | `postgis/postgis:16-3.4` |

## Schema 역할

| Schema | 역할 |
| --- | --- |
| `raw` | 외부 API에서 수집한 원천 데이터 |
| `staging` | raw 데이터를 정제하는 중간 데이터 |
| `mart` | 분석/백엔드 조회용 가공 데이터 |
| `prediction` | 예측 결과 및 재배치 추천 결과 |

## 초기 생성 SQL

```sql
CREATE EXTENSION IF NOT EXISTS postgis;
CREATE SCHEMA IF NOT EXISTS raw;
CREATE SCHEMA IF NOT EXISTS staging;
CREATE SCHEMA IF NOT EXISTS mart;
CREATE SCHEMA IF NOT EXISTS prediction;
```

## raw.bike_station_status

수집 실행 시점 기준 따릉이 대여소 상태 스냅샷을 저장합니다.

```sql
CREATE TABLE IF NOT EXISTS raw.bike_station_status (
    id BIGSERIAL PRIMARY KEY,
    collected_at TIMESTAMP NOT NULL,
    station_id VARCHAR(50),
    station_name VARCHAR(200),
    parking_bike_count INTEGER,
    rack_count INTEGER,
    rack_rate NUMERIC(5, 2),
    latitude DOUBLE PRECISION,
    longitude DOUBLE PRECISION,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
```

권장 인덱스:

```sql
CREATE INDEX IF NOT EXISTS idx_bike_station_status_collected_at
    ON raw.bike_station_status (collected_at);

CREATE INDEX IF NOT EXISTS idx_bike_station_status_station_id
    ON raw.bike_station_status (station_id);
```

## staging.bike_station_status_cleaned

raw 데이터를 정제한 중간 결과를 저장합니다.

raw 테이블은 수집 결과를 보존하는 성격이 강하고, staging 테이블은 분석/mart로 넘기기 전에 타입, 범위, 유효성 기준을 맞춘 데이터를 담습니다.

```sql
CREATE TABLE IF NOT EXISTS staging.bike_station_status_cleaned (
    id BIGSERIAL PRIMARY KEY,
    raw_id BIGINT REFERENCES raw.bike_station_status (id),
    collected_at TIMESTAMP NOT NULL,
    station_id VARCHAR(50) NOT NULL,
    station_name VARCHAR(200),
    parking_bike_count INTEGER CHECK (parking_bike_count IS NULL OR parking_bike_count >= 0),
    rack_count INTEGER CHECK (rack_count IS NULL OR rack_count >= 0),
    rack_rate NUMERIC(5, 2) CHECK (rack_rate IS NULL OR rack_rate >= 0),
    latitude DOUBLE PRECISION CHECK (latitude IS NULL OR latitude BETWEEN -90 AND 90),
    longitude DOUBLE PRECISION CHECK (longitude IS NULL OR longitude BETWEEN -180 AND 180),
    is_valid BOOLEAN DEFAULT TRUE,
    validation_message TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
```

권장 인덱스:

```sql
CREATE INDEX IF NOT EXISTS idx_bike_station_status_cleaned_collected_at
    ON staging.bike_station_status_cleaned (collected_at);

CREATE INDEX IF NOT EXISTS idx_bike_station_status_cleaned_station_id
    ON staging.bike_station_status_cleaned (station_id);

CREATE INDEX IF NOT EXISTS idx_bike_station_status_cleaned_is_valid
    ON staging.bike_station_status_cleaned (is_valid);
```

## mart.latest_station_status

백엔드 지도 API와 분석 대시보드가 바로 조회할 수 있는 최신 대여소 상태 테이블입니다.

이 테이블은 대여소마다 최신 상태 1건만 유지하는 조회용 테이블입니다. 원본 추적이 필요할 때는 `source_staging_id`로 staging 데이터를 확인합니다.

```sql
CREATE TABLE IF NOT EXISTS mart.latest_station_status (
    station_id VARCHAR(50) PRIMARY KEY,
    station_name VARCHAR(200),
    parking_bike_count INTEGER CHECK (parking_bike_count IS NULL OR parking_bike_count >= 0),
    rack_count INTEGER CHECK (rack_count IS NULL OR rack_count >= 0),
    rack_rate NUMERIC(5, 2) CHECK (rack_rate IS NULL OR rack_rate >= 0),
    latitude DOUBLE PRECISION CHECK (latitude IS NULL OR latitude BETWEEN -90 AND 90),
    longitude DOUBLE PRECISION CHECK (longitude IS NULL OR longitude BETWEEN -180 AND 180),
    collected_at TIMESTAMP NOT NULL,
    source_staging_id BIGINT REFERENCES staging.bike_station_status_cleaned (id),
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
```

권장 인덱스:

```sql
CREATE INDEX IF NOT EXISTS idx_latest_station_status_collected_at
    ON mart.latest_station_status (collected_at);

CREATE INDEX IF NOT EXISTS idx_latest_station_status_parking_bike_count
    ON mart.latest_station_status (parking_bike_count);
```

PostGIS 위치 컬럼:

```sql
ALTER TABLE mart.latest_station_status
    ADD COLUMN IF NOT EXISTS location GEOMETRY(Point, 4326)
    GENERATED ALWAYS AS (
        CASE
            WHEN longitude IS NOT NULL AND latitude IS NOT NULL
                THEN ST_SetSRID(ST_MakePoint(longitude, latitude), 4326)
            ELSE NULL
        END
    ) STORED;

CREATE INDEX IF NOT EXISTS idx_latest_station_status_location
    ON mart.latest_station_status
    USING GIST (location);
```

## prediction.station_demand_forecast

대여소별 미래 대여 가능 자전거 수 예측 결과를 저장합니다.

현재 단계에서는 예측 모델을 구현하지 않고, 추후 모델이 결과를 저장할 테이블 구조만 정의합니다.

```sql
CREATE TABLE IF NOT EXISTS prediction.station_demand_forecast (
    id BIGSERIAL PRIMARY KEY,
    station_id VARCHAR(50) NOT NULL,
    station_name VARCHAR(200),
    forecast_target_at TIMESTAMP NOT NULL,
    forecast_created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    prediction_horizon_minutes INTEGER NOT NULL CHECK (prediction_horizon_minutes > 0),
    predicted_parking_bike_count NUMERIC(8, 2) CHECK (
        predicted_parking_bike_count IS NULL
        OR predicted_parking_bike_count >= 0
    ),
    predicted_rack_rate NUMERIC(5, 2) CHECK (
        predicted_rack_rate IS NULL
        OR predicted_rack_rate >= 0
    ),
    model_name VARCHAR(100) NOT NULL,
    model_version VARCHAR(50) NOT NULL,
    source_collected_at TIMESTAMP,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_station_demand_forecast UNIQUE (
        station_id,
        forecast_target_at,
        model_name,
        model_version
    )
);
```

권장 인덱스:

```sql
CREATE INDEX IF NOT EXISTS idx_station_demand_forecast_station_id
    ON prediction.station_demand_forecast (station_id);

CREATE INDEX IF NOT EXISTS idx_station_demand_forecast_target_at
    ON prediction.station_demand_forecast (forecast_target_at);

CREATE INDEX IF NOT EXISTS idx_station_demand_forecast_created_at
    ON prediction.station_demand_forecast (forecast_created_at);
```

## prediction.station_rebalance_recommendation

예측 결과를 기준으로 대여소별 자전거 재배치 추천 결과를 저장합니다.

```sql
CREATE TABLE IF NOT EXISTS prediction.station_rebalance_recommendation (
    id BIGSERIAL PRIMARY KEY,
    forecast_id BIGINT REFERENCES prediction.station_demand_forecast (id),
    station_id VARCHAR(50) NOT NULL,
    station_name VARCHAR(200),
    recommendation_type VARCHAR(20) NOT NULL CHECK (
        recommendation_type IN ('ADD_BIKES', 'REMOVE_BIKES', 'HOLD')
    ),
    recommended_bike_count INTEGER CHECK (
        recommended_bike_count IS NULL
        OR recommended_bike_count >= 0
    ),
    reason TEXT,
    forecast_target_at TIMESTAMP NOT NULL,
    recommendation_created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_station_rebalance_recommendation_forecast UNIQUE (forecast_id)
);
```

권장 인덱스:

```sql
CREATE INDEX IF NOT EXISTS idx_station_rebalance_recommendation_station_id
    ON prediction.station_rebalance_recommendation (station_id);

CREATE INDEX IF NOT EXISTS idx_station_rebalance_recommendation_target_at
    ON prediction.station_rebalance_recommendation (forecast_target_at);

CREATE INDEX IF NOT EXISTS idx_station_rebalance_recommendation_created_at
    ON prediction.station_rebalance_recommendation (recommendation_created_at);
```

## 컬럼 계약

아래 컬럼은 백엔드/분석과 공유되는 계약이므로 협의 없이 이름을 변경하지 않습니다.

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

## 변경 원칙

- 기존 컬럼 삭제는 백엔드/분석 영향도를 확인한 뒤 진행합니다.
- 기존 컬럼 타입 변경은 마이그레이션 계획을 먼저 작성합니다.
- 신규 컬럼 추가 시 `.env.example`, README, 관련 data contract 문서도 함께 확인합니다.
- 백엔드가 직접 조회하는 테이블은 가능하면 `mart` 또는 `prediction` 스키마 기준으로 제공합니다.
