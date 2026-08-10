# Seoul Weather Forecast Data Source

## 공식 출처 확인

- 제공기관: 기상청
- 운영 수집: [기상청 API허브 동네예보 조회](https://apihub.kma.go.kr/apiList.do?apiMov=%ED%86%B5%EB%B3%B4%EB%AC%B8&seqApi=10&seqApiSub=286)
- 과거 backfill: [기상자료개방포털 단기예보 파일셋](https://data.kma.go.kr/data/rmt/rmtList.do?code=420&pgmNo=572)
- API: `VilageFcstInfoService_2.0/getVilageFcst`
- 서울 대표 격자: `nx=60`, `ny=127`
- 시간 기준: Asia/Seoul
- 공식 발표시각: 매일 02, 05, 08, 11, 14, 17, 20, 23시

기상청 API허브 안내에는 단기예보 보유기간이 `2008-10-30 17:00 KST ~ 현재`로 표시되지만, 현재 운영용 `getVilageFcst` 응답은 오래된 발표판을 제한할 수 있습니다. 이 프로젝트는 API를 새 발표판 수집에 사용하고, 과거 발표판은 공식 파일셋으로 backfill합니다.

기상자료개방포털 파일셋은 `2010년 6월부터 조회일 전일`까지 제공한다고 안내합니다. 파일의 시간 단위는 UTC이므로 적재 시 9시간을 더해 Asia/Seoul 기준의 `forecast_issued_at`, `forecast_at`으로 변환합니다.

## 과거 파일셋 적재

서울 대표 격자 `60/127`에 대해 아래 7개 항목을 같은 기간으로 내려받습니다.

| 코드 | 파일 항목 | mart 사용 컬럼 |
| --- | --- | --- |
| `TMP` | 1시간 기온 | `temperature_c` |
| `SKY` | 하늘상태 | `sky_condition_code` |
| `PTY` | 강수형태 | `precipitation_type_code` |
| `POP` | 강수확률 | `precipitation_probability_pct` |
| `PCP` | 1시간 강수량 | `precipitation_mm` |
| `SNO` | 1시간 적설 | `snowfall_cm` |
| `REH` | 습도 | `humidity_pct` |
| `WSD` | 풍속 | `wind_speed_mps` |

포털의 ZIP 생성은 기간이 넓을 때 실패하거나 빈 ZIP을 반환할 수 있으므로 월별로 나누어 내려받습니다. 적재기는 ZIP 유효성, 7개 필수 CSV 존재 여부, 선택 `POP`, 격자, CP949 인코딩, 중복 발표·대상시각을 검사한 후 batch insert합니다.

```powershell
python -m src.weather_forecast_backfill_main --source-zip C:\path\to\2026-01.zip
```

다운로드한 ZIP은 원본 재처리를 위해 로컬에 보관할 수 있지만 Git에는 커밋하지 않습니다.

## 발표시각과 예보시각

| API 필드 | mart 컬럼 | 의미 |
| --- | --- | --- |
| `baseDate` + `baseTime` | `forecast_issued_at` | 예보가 발표된 시각 |
| `fcstDate` + `fcstTime` | `forecast_at` | 날씨가 예측된 대상 시각 |
| `nx`, `ny` | `grid_x`, `grid_y` | 동네예보 격자 |

같은 `forecast_at`에 대한 값도 `forecast_issued_at`이 다르면 별도 스냅샷입니다. 모델 검증에서는 예측을 만든 시점에 아직 발표되지 않은 예보를 사용하면 안 됩니다.

## 사용 예보 요소

| category | mart 컬럼 | 의미 |
| --- | --- | --- |
| `TMP` | `temperature_c` | 기온(섭씨) |
| `PCP` | `precipitation_mm`, `precipitation_value_raw` | 1시간 강수량과 원문 |
| `POP` | `precipitation_probability_pct` | 강수확률(%) |
| `REH` | `humidity_pct` | 상대습도(%) |
| `WSD` | `wind_speed_mps`, `wind_speed_value_raw` | 풍속과 원문 |
| `SNO` | `snowfall_cm`, `snowfall_value_raw` | 1시간 신적설과 원문 |
| `SKY` | `sky_condition_code` | 하늘상태 코드 |
| `PTY` | `precipitation_type_code` | 강수형태 코드 |

## 값 보존 원칙

- 강수량과 적설량이 비어 있으면 `NULL`로 유지합니다.
- `강수없음`, `적설없음` 또는 원본의 명시적인 0만 숫자 `0.0`으로 저장합니다.
- `1.0mm 미만`, `30.0~50.0mm` 같은 범위형 원문은 하나의 숫자로 바꾸지 않습니다. 원문 컬럼에 보존하고 숫자 컬럼은 `NULL`로 둡니다.
- 단기예보 연장 구간에는 강수량, 눈의 양, 풍속이 정성 코드로 제공될 수 있습니다. 원문 컬럼을 함께 저장하며 분석에서 필요한 예보 범위를 명시적으로 선택합니다.
- API 응답이 없는 과거 발표판은 성공한 데이터처럼 만들거나 0으로 채우지 않습니다.
- 파일셋의 `-99`, `-999`, `-999.9` 계열 값은 기상청 결측 코드로 처리합니다. 부동소수점 표현인 `-999.900024`도 같은 결측으로 판별하며 staging에는 invalid, mart에는 `NULL`로 반영합니다.

## 운영 제약

- API허브 인증키는 `.env`의 `KMA_FORECAST_API_KEY`에만 저장합니다.
- Airflow는 공식 발표시각보다 20분 늦게 실행합니다.
- 원본 공개가 늦으면 20분 간격으로 3회 추가 재시도합니다.
- 개발계정 호출 한도와 과거 backfill 요청량을 확인하고 필요한 기간만 명시적으로 실행합니다.
- 과거 파일셋 다운로드는 포털 로그인이 필요하므로 Airflow가 자동화하지 않습니다. Airflow DAG는 현재 시점부터 새 발표판을 누적합니다.
- 파일셋과 운영 API의 제공 요소 수가 다를 수 있지만, mart의 기존 컬럼과 기본키 계약은 동일하게 유지합니다.
