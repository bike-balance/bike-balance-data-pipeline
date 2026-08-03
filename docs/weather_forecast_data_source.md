# Seoul Weather Forecast Data Source

## 공식 출처 확인

- 제공기관: 기상청
- 서비스: [기상청 API허브 동네예보 조회](https://apihub.kma.go.kr/apiList.do?apiMov=4.+%EB%8F%99%EB%84%A4%EC%98%88%EB%B3%B4%28%EC%B4%88%EB%8B%A8%EA%B8%B0%EC%8B%A4%ED%99%A9%C2%B7%EC%B4%88%EB%8B%A8%EA%B8%B0%EC%98%88%EB%B3%B4%C2%B7%EB%8B%A8%EA%B8%B0%EC%98%88%EB%B3%B4%29+%EC%A1%B0%ED%9A%8C&seqApi=10&seqApiSub=286)
- API: `VilageFcstInfoService_2.0/getVilageFcst`
- 서울 대표 격자: `nx=60`, `ny=127`
- 시간 기준: Asia/Seoul
- 공식 발표시각: 매일 02, 05, 08, 11, 14, 17, 20, 23시

기상청 API허브는 단기예보 보유기간을 `2008-10-30 17:00 KST ~ 현재`로 안내합니다. 따라서 과거 예보를 임의 생성하지 않고 공식 발표판을 `base_date`, `base_time`으로 조회할 수 있습니다.

공공데이터포털의 [단기예보 조회서비스](https://www.data.go.kr/data/15084084/openapi.do)는 시간 범위를 `현재`로 표시합니다. 이 프로젝트는 발표판 이력 보존과 공식 과거 backfill을 위해 기상청 API허브를 원천으로 사용합니다. API허브 인증키와 API 활용신청은 공공데이터포털 키와 별도로 준비합니다.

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

## 운영 제약

- API허브 인증키는 `.env`의 `KMA_FORECAST_API_KEY`에만 저장합니다.
- Airflow는 공식 발표시각보다 20분 늦게 실행합니다.
- 원본 공개가 늦으면 20분 간격으로 3회 추가 재시도합니다.
- 개발계정 호출 한도와 과거 backfill 요청량을 확인하고 필요한 기간만 명시적으로 실행합니다.
