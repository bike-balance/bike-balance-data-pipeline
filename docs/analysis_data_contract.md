# Analysis Data Contract

이 문서는 분석 오가니제이션과 공유할 따릉이 데이터 계약 초안입니다.

현재 단계에서는 raw 수집 구조만 준비되어 있으므로, 분석에서는 `raw.bike_station_status`를 임시로 확인할 수 있습니다. 다만 실제 분석/대시보드 기준 테이블은 추후 `mart` 스키마에 별도로 만들 예정입니다.
staging 단계에서는 `staging.bike_station_status_cleaned`를 통해 raw보다 정제 기준이 반영된 중간 데이터를 확인할 수 있습니다.
백엔드/대시보드용 최신 상태는 `mart.latest_station_status`를 기준으로 조회합니다.
예측 분석은 추후 `prediction.station_demand_forecast`와 `prediction.station_rebalance_recommendation`을 기준으로 확장합니다.

## 현재 분석 가능 데이터

| 항목 | 값 |
| --- | --- |
| 현재 공유 테이블 | `raw.bike_station_status` |
| 정제 중간 테이블 | `staging.bike_station_status_cleaned` |
| 최신 상태 mart | `mart.latest_station_status` |
| 예측 결과 테이블 | `prediction.station_demand_forecast` |
| 재배치 추천 테이블 | `prediction.station_rebalance_recommendation` |
| 데이터 의미 | 수집 실행 시점 기준 대여소 상태 스냅샷 |
| 수집 주기 목표 | 추후 Airflow 기준 10분 주기 |
| 시간 기준 컬럼 | `collected_at` |
| 대여소 기준 컬럼 | `station_id` |

## 핵심 컬럼

아래 컬럼명은 백엔드, 분석, 데이터 파이프라인 간 계약이므로 임의 변경하지 않습니다.

| 컬럼명 | 설명 |
| --- | --- |
| `station_id` | 따릉이 대여소 ID |
| `station_name` | 따릉이 대여소 이름 |
| `parking_bike_count` | 현재 대여 가능한 자전거 수 |
| `rack_count` | 거치대 총 개수 |
| `rack_rate` | 거치율 또는 공유 비율 |
| `latitude` | 대여소 위도 |
| `longitude` | 대여소 경도 |
| `collected_at` | 데이터 수집 실행 시각 |

## 분석 시 주의사항

- `raw` 데이터는 외부 API 응답을 적재한 원천에 가까운 데이터입니다.
- 중복, 결측, 이상치는 `staging` 또는 `mart` 단계에서 정제합니다.
- `staging.bike_station_status_cleaned`는 raw 데이터를 분석/mart로 넘기기 전 점검하는 중간 테이블입니다.
- `mart.latest_station_status`는 대여소별 최신 상태만 담는 조회용 테이블입니다.
- `prediction.station_demand_forecast`는 예측 모델 실행 후 대여소별 미래 상태를 저장할 테이블입니다.
- `prediction.station_rebalance_recommendation`은 예측 결과를 바탕으로 재배치 추천을 저장할 테이블입니다.
- 예측 결과 적재 함수는 `src/loaders/prediction_loader.py`에 분리되어 있습니다.
- 현재 baseline 예측은 `mart.latest_station_status`의 최신 값을 10분 뒤 예측값으로 그대로 저장합니다.
- 현재 baseline 재배치 추천은 예측 자전거 수와 예측 거치율 기준으로 `ADD_BIKES`, `REMOVE_BIKES`, `HOLD`를 결정합니다.
- `현재 상태`는 초 단위 실시간이 아니라 마지막 수집 시점 기준 최신 상태입니다.
- 시계열 분석 시 `station_id`, `collected_at` 조합을 기준으로 봅니다.
- 지도 시각화는 `latitude`, `longitude`를 사용합니다.

## 데이터 품질 점검 SQL

분석 전에 아래 SQL로 수집/정제/최신 상태 테이블의 기본 품질을 확인할 수 있습니다.

```text
sql/checks/001_bike_status_quality_checks.sql
```

주요 점검 항목은 다음과 같습니다.

- raw, staging, mart 계층별 row count와 최신 수집 시각
- 최신 raw 데이터의 필수값 결측 여부
- 최신 raw 데이터의 음수 값 또는 좌표 범위 오류
- staging에서 유효하지 않은 데이터 요약
- raw에서 staging으로 넘어가지 못한 데이터
- 최신 raw 배치의 대여소 중복 여부
- mart 테이블의 최신성 여부

## 샘플 분석 쿼리

수집 시점별 전체 자전거 수 추이:

```sql
SELECT
    collected_at,
    SUM(parking_bike_count) AS total_available_bikes,
    COUNT(DISTINCT station_id) AS station_count
FROM raw.bike_station_status
GROUP BY collected_at
ORDER BY collected_at;
```

대여소별 평균 대여 가능 자전거 수:

```sql
SELECT
    station_id,
    station_name,
    AVG(parking_bike_count) AS avg_available_bikes,
    AVG(rack_rate) AS avg_rack_rate
FROM raw.bike_station_status
GROUP BY station_id, station_name
ORDER BY avg_available_bikes DESC;
```

최신 수집 시점 기준 자전거 부족 후보:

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
FROM raw.bike_station_status
WHERE collected_at = (
    SELECT MAX(collected_at)
    FROM raw.bike_station_status
)
ORDER BY parking_bike_count ASC
LIMIT 20;
```

mart 기준 최신 자전거 부족 후보:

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
ORDER BY parking_bike_count ASC
LIMIT 20;
```

## 추가 Mart 후보

추후 분석 쪽과 협의하여 아래 mart 테이블을 추가로 만들 수 있습니다.

| 후보 테이블 | 목적 |
| --- | --- |
| `mart.station_status_hourly` | 시간대별 대여소 상태 집계 |
| `mart.station_availability_daily` | 일별 대여 가능 자전거 수 통계 |
| `prediction.station_demand_forecast` | 대여소별 예측 결과 |
| `prediction.station_rebalance_recommendation` | 대여소별 재배치 추천 결과 |
