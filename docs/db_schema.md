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

현재 상태 데이터는 10분마다 수집되는 마지막 수집 시점 기준 준실시간 최신 상태입니다. 초 단위 실시간 조회는 백엔드의 서울시 API fallback 책임이며, pipeline mart를 실시간 데이터로 표현하지 않습니다.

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
    rack_rate NUMERIC(7, 2),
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
    rack_rate NUMERIC(7, 2) CHECK (rack_rate IS NULL OR rack_rate >= 0),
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
    rack_rate NUMERIC(7, 2) CHECK (rack_rate IS NULL OR rack_rate >= 0),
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

## raw.bike_trip_od_5min

서울시 5분 단위 대여소별 출발지/도착지 승객수 ZIP의 원문을 보존합니다. `source_file_date`, `source_file_name`, `source_row_number`은 같은 원본 파일을 다시 적재해도 중복되지 않게 하는 추적 키입니다.

| 컬럼 | 설명 |
| --- | --- |
| `source_file_date` | 다운로드 대상 원본 파일 날짜 |
| `source_date_raw` | CSV의 `기준_날짜` 원문 |
| `aggregation_basis_raw` | CSV의 `집계_기준` 원문. 출발시간 또는 도착시간 |
| `time_slot_raw` | CSV의 `기준_시간대` 원문 |
| `origin_station_id`, `origin_station_name` | 시작 대여소 ID와 이름 |
| `destination_station_id`, `destination_station_name` | 종료 대여소 ID와 이름 |
| `passenger_count_raw` | CSV의 `전체_건수` 원문 |
| `loaded_at` | DB 적재 시각 |

## staging.bike_trip_od_cleaned

raw 원문을 분석 가능한 타입으로 바꾸고 유효성 결과를 남깁니다. 유효하지 않은 데이터도 원인 확인을 위해 staging에 보존하고 `is_valid = FALSE`와 `validation_message`로 표시합니다.

| 컬럼 | 설명 |
| --- | --- |
| `raw_id` | 원본 raw 행 참조. 한 raw 행당 하나의 staging 행 |
| `source_date` | 원본 날짜를 `DATE`로 변환한 값 |
| `demand_at` | 날짜와 시간대를 합친 5분 집계 시각 |
| `aggregation_type` | `departure` 또는 `arrival` |
| `passenger_count` | 숫자로 변환한 승객 수 |
| `is_valid`, `validation_message` | 결측, 시간 형식, 음수 승객 수 검증 결과 |

## mart.station_demand_5min

분석 및 예측 학습용 대여소별 5분 수요 테이블입니다. 백엔드의 현재 상태 API는 이 테이블을 사용하지 않습니다.

```sql
CREATE TABLE IF NOT EXISTS mart.station_demand_5min (
    station_id VARCHAR(50) NOT NULL,
    station_name VARCHAR(200),
    demand_at TIMESTAMP NOT NULL,
    rental_count INTEGER NOT NULL DEFAULT 0,
    return_count INTEGER NOT NULL DEFAULT 0,
    net_bike_change INTEGER NOT NULL,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (station_id, demand_at)
);
```

`net_bike_change`은 `return_count - rental_count`이며, 테이블 제약조건으로 이 계산식을 확인합니다. `(station_id, demand_at)` 기본 키를 기준으로 upsert하므로 같은 날짜를 재실행해도 중복 행이 생기지 않습니다.

## 서울 시간별 관측 날씨 테이블

기상청 ASOS 시간자료를 서울 지점 `108` 기준으로 적재합니다.

| 단계 | 테이블 | 역할 |
| --- | --- | --- |
| raw | `raw.seoul_weather_hourly` | API의 관측시각, 지점, 기온, 강수, 습도, 풍속, 신적설, 현상번호 원문 보존 |
| staging | `staging.seoul_weather_hourly_cleaned` | 숫자·정각 변환과 유효성 검사 결과 보존 |
| mart | `mart.seoul_weather_hourly` | 수요 분석과 모델 학습용 서울 시간별 관측 날씨 |

```sql
CREATE TABLE IF NOT EXISTS mart.seoul_weather_hourly (
    weather_at TIMESTAMP NOT NULL,
    weather_station_id VARCHAR(20) NOT NULL,
    temperature_c DOUBLE PRECISION,
    precipitation_mm DOUBLE PRECISION,
    humidity_pct DOUBLE PRECISION,
    wind_speed_mps DOUBLE PRECISION,
    snowfall_cm DOUBLE PRECISION,
    weather_condition VARCHAR(100),
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (weather_station_id, weather_at)
);
```

`weather_at`은 Asia/Seoul 기준의 timezone 정보 없는 로컬 시각입니다. `(weather_station_id, weather_at)` 기본 키로 동일 시간 재실행 시 중복을 방지합니다.

## 서울 시간별 예보 날씨 테이블

기상청 API와 기상자료개방포털 파일셋의 서울 대표 격자 `60/127` 단기예보를 발표판별로 적재합니다. 운영 API는 새 발표판을 누적하고, 공식 월별 파일셋은 과거 발표판 backfill에 사용합니다. 기존 `mart.seoul_weather_hourly` 관측 계약은 변경하지 않습니다.

| 단계 | 테이블 | 역할 |
| --- | --- | --- |
| raw | `raw.seoul_weather_forecast_snapshot` | 발표일·시각, 예보일·시각, 격자, 카테고리, 예보 값 원문 보존 |
| staging | `staging.seoul_weather_forecast_cleaned` | 발표·대상 시각, 격자, 숫자 범위와 유효 여부 검증 |
| mart | `mart.seoul_weather_forecast_hourly` | 발표판과 예보 대상 시각별 서울 시간 예보 |

```sql
CREATE TABLE IF NOT EXISTS mart.seoul_weather_forecast_hourly (
    forecast_issued_at TIMESTAMP NOT NULL,
    forecast_at TIMESTAMP NOT NULL,
    grid_x INTEGER NOT NULL,
    grid_y INTEGER NOT NULL,
    temperature_c DOUBLE PRECISION,
    precipitation_mm DOUBLE PRECISION,
    precipitation_value_raw VARCHAR(100),
    precipitation_probability_pct DOUBLE PRECISION,
    humidity_pct DOUBLE PRECISION,
    wind_speed_mps DOUBLE PRECISION,
    wind_speed_value_raw VARCHAR(100),
    snowfall_cm DOUBLE PRECISION,
    snowfall_value_raw VARCHAR(100),
    sky_condition_code VARCHAR(20),
    precipitation_type_code VARCHAR(20),
    source_category_count INTEGER NOT NULL,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (grid_x, grid_y, forecast_issued_at, forecast_at)
);
```

`forecast_issued_at`과 `forecast_at`은 모두 Asia/Seoul 기준 timezone 정보 없는 로컬 시각입니다. 파일셋의 UTC 시각은 적재 전에 Asia/Seoul로 변환합니다. 기본키에 두 시각을 모두 포함하므로 새 발표판이 과거 발표판을 덮어쓰지 않습니다.

## prediction.station_demand_hourly_forecast

대여소별 미래 한 시간의 대여·반납 수요 건수를 저장합니다. `forecast_at`은 예측 구간 시작 시각이며 v1은 `prediction_issued_at`으로부터 6시간 뒤, `prediction_horizon_minutes`는 360입니다.

이 테이블의 값은 미래 대여 가능 자전거 수나 재배치 수량이 아닙니다. `predicted_net_bike_change`는 예상 반납 건수에서 예상 대여 건수를 뺀 값입니다.

```sql
CREATE TABLE IF NOT EXISTS prediction.station_demand_hourly_forecast (
    id BIGSERIAL PRIMARY KEY,
    station_id VARCHAR(50) NOT NULL,
    station_name VARCHAR(200),
    prediction_issued_at TIMESTAMP NOT NULL,
    forecast_at TIMESTAMP NOT NULL,
    prediction_horizon_minutes INTEGER NOT NULL CHECK (
        prediction_horizon_minutes > 0
    ),
    predicted_rental_count NUMERIC(10, 2) CHECK (
        predicted_rental_count IS NULL
        OR predicted_rental_count >= 0
    ),
    predicted_return_count NUMERIC(10, 2) CHECK (
        predicted_return_count IS NULL
        OR predicted_return_count >= 0
    ),
    predicted_net_bike_change NUMERIC(10, 2)
        GENERATED ALWAYS AS (
            predicted_return_count - predicted_rental_count
        ) STORED,
    model_name VARCHAR(100) NOT NULL,
    model_version VARCHAR(50) NOT NULL,
    model_scope VARCHAR(40) NOT NULL CHECK (
        model_scope IN ('ALL_KNOWN_STATIONS', 'TOP_200_STATIONS')
    ),
    prediction_status VARCHAR(40) NOT NULL CHECK (
        prediction_status IN (
            'PREDICTED_PROFILE',
            'PREDICTED_FORECAST',
            'FALLBACK_PROFILE',
            'FALLBACK_SAME_WEEK',
            'UNAVAILABLE_NEW_STATION',
            'UNAVAILABLE_SOURCE_DELAY'
        )
    ),
    status_reason TEXT,
    training_data_end_at TIMESTAMP,
    weather_forecast_issued_at TIMESTAMP,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT ck_station_demand_hourly_forecast_time_order CHECK (
        forecast_at > prediction_issued_at
    ),
    CONSTRAINT ck_station_demand_hourly_forecast_values_by_status CHECK (
        (
            prediction_status IN (
                'UNAVAILABLE_NEW_STATION',
                'UNAVAILABLE_SOURCE_DELAY'
            )
            AND predicted_rental_count IS NULL
            AND predicted_return_count IS NULL
        )
        OR
        (
            prediction_status NOT IN (
                'UNAVAILABLE_NEW_STATION',
                'UNAVAILABLE_SOURCE_DELAY'
            )
            AND predicted_rental_count IS NOT NULL
            AND predicted_return_count IS NOT NULL
        )
    ),
    CONSTRAINT uq_station_demand_hourly_forecast UNIQUE (
        station_id,
        prediction_issued_at,
        forecast_at
    )
);

CREATE INDEX IF NOT EXISTS idx_station_demand_hourly_forecast_station_target
    ON prediction.station_demand_hourly_forecast (
        station_id,
        forecast_at DESC
    );

CREATE INDEX IF NOT EXISTS idx_station_demand_hourly_forecast_issue_target
    ON prediction.station_demand_hourly_forecast (
        prediction_issued_at DESC,
        forecast_at
    );

CREATE INDEX IF NOT EXISTS idx_station_demand_hourly_forecast_status
    ON prediction.station_demand_hourly_forecast (prediction_status);
```

동일한 `(station_id, prediction_issued_at, forecast_at)`을 재실행하면 upsert로 갱신합니다. 따라서 원본 지연 데이터가 복구되어 fallback 상태가 정상 상태로 바뀌어도 행이 추가로 생기지 않습니다. `PREDICTED_FORECAST`는 향후 날씨 모델을 위한 허용 상태이며 v1에서는 생성하지 않습니다.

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
    predicted_rack_rate NUMERIC(7, 2) CHECK (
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
