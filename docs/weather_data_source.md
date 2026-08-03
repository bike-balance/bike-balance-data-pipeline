# Seoul Weather Data Source

## 공식 출처

- 제공기관: 기상청
- 서비스: [지상(종관, ASOS) 시간자료 조회서비스](https://www.data.go.kr/en/data/15057210/openapi.do)
- API: `AsosHourlyInfoService/getWthrDataList`
- 관측 지점: 서울 `108`
- 자료 코드: `ASOS`
- 날짜 코드: `HR`
- 시간 기준: Asia/Seoul

ASOS는 주요 도시에서 기온, 강수량, 습도, 풍속 등 종관기상 요소를 관측합니다. 현재 파이프라인은 서울 전체 수요에 결합할 대표 관측값으로 서울 지점 한 곳만 사용합니다.

## 사용 필드

| API 필드 | mart 컬럼 | 의미 |
| --- | --- | --- |
| `tm` | `weather_at` | 관측 시각 |
| `stnId` | `weather_station_id` | 관측 지점 번호 |
| `ta` | `temperature_c` | 기온(섭씨) |
| `rn` | `precipitation_mm` | 강수량(mm) |
| `hm` | `humidity_pct` | 상대습도(%) |
| `ws` | `wind_speed_mps` | 풍속(m/s) |
| `hr3Fhsc` | `snowfall_cm` | 3시간 신적설(cm) |
| `dmstMtphNo` | `weather_condition` | 현상번호 |

## 제약사항

- 공공데이터포털 활용신청과 서비스 인증키가 필요합니다. 실제 키는 `.env`의 `KMA_ASOS_API_KEY`에만 저장합니다.
- 공식 명세상 전날(D-1)까지의 관측자료를 제공합니다.
- 관측 요소는 선택 항목이라 값이 비어 있을 수 있습니다.
- 빈 강수량은 무강수로 단정하지 않고 `NULL`로 유지합니다. 원본에 `0`이 있을 때만 `0.0`으로 적재합니다.
- `snowfall_cm`은 시간당 적설량이 아니라 원본 `hr3Fhsc`의 3시간 신적설입니다.
- `weather_condition`은 해석된 한글 상태명이 아니라 원본 현상번호이며 관측되지 않으면 `NULL`입니다.
- 동일한 지점번호라도 장기간에는 관측 위치가 바뀔 수 있습니다. 이번 2026년 학습 범위는 서울 대표 지점 `108` 한 곳으로 고정합니다.
- 이 파이프라인과 `mart.seoul_weather_hourly`는 과거 관측값만 다룹니다. 미래 예보는 별도 [예보 날씨 데이터 출처](weather_forecast_data_source.md)와 `mart.seoul_weather_forecast_hourly` 계약을 사용합니다.
