# Analysis Data Contract

분석과 예측 학습의 기본 테이블은 `mart`입니다. `raw`는 원본 추적과 재처리 확인용이고, 일반 분석은 정제된 mart를 우선 사용합니다.

## 데이터 구분

| 데이터 | 기본 테이블 | 의미 | 분석 시 주의점 |
| --- | --- | --- | --- |
| 대여소 상태 스냅샷 | `raw.bike_station_status` | 10분 단위 수집 시점의 대여 가능 자전거 상태 | 초 단위 실시간이 아닌 마지막 수집 시점 기준 준실시간 상태 |
| 최신 상태 | `mart.latest_station_status` | 대여소별 최신 스냅샷 1건 | 이력 분석에는 적합하지 않음 |
| 대여/반납 수요 | `mart.station_demand_5min` | 대여소별 5분 단위 대여/반납 건수 | 원본 제공이 약 5일 지연됨 |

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
```

원본 중복, 음수 승객 수, 필수 ID 및 시간 결측, mart의 집계 차이와 `net_bike_change` 계산을 확인합니다.
