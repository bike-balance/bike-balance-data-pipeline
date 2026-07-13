# Bike Balance Data Pipeline — 작업 지침

이 문서는 Codex/Claude/Cursor 등 AI 코딩 도구가 `bike-balance-data-pipeline` 레포에서 작업할 때 따라야 하는 공통 가이드다.

## 프로젝트 개요

이 레포는 서울시 따릉이 프로젝트의 데이터 파이프라인을 담당한다.

주요 역할은 다음과 같다.

* 서울시 따릉이 실시간 대여소 데이터 수집
* PostgreSQL 적재
* Raw / Staging / Mart / Prediction 스키마 관리
* 분석가가 사용할 데이터마트 생성
* 백엔드가 조회할 최신 상태 및 예측 결과 테이블 생성
* 추후 Airflow DAG, 수요 예측 모델, 재배치 추천 로직 확장

## 기술 스택

* Python 3.11
* PostgreSQL
* Docker Compose
* requests
* pandas
* SQLAlchemy
* psycopg2-binary
* python-dotenv
* Airflow 예정

## 문서 역할 분리

이 레포는 데이터 엔지니어링 파트를 혼자 관리하더라도, 백엔드/DB/분석 오가니제이션과 협업 가능한 형태로 문서를 분리한다.

* `AGENTS.md`: Codex/Claude/Cursor 등 AI 도구와 함께 작업할 때 따르는 내부 작업 지침
* `GIT_CONVENTIONS.md`: 여러 레포 또는 오가니제이션에 공유 가능한 Git 작업 규칙
* `docs/backend_data_contract.md`: 백엔드에 전달할 DB 접속 정보, 테이블명, 컬럼 계약, 샘플 쿼리
* `docs/analysis_data_contract.md`: 분석 쪽에 전달할 데이터 의미, 기준 컬럼, 샘플 분석 쿼리
* `docs/db_schema.md`: DB 쪽과 맞출 스키마/테이블 정의

외부 오가니제이션에는 필요한 `docs/` 문서만 전달한다. 이 레포의 내부 작업 지침인 `AGENTS.md` 전체를 공유 대상으로 삼지 않는다.

## Source of Truth

아래 파일과 테이블 구조는 협의 없이 임의 변경하지 않는다.

* SQL schema: `sql/`
* 환경변수 예시: `.env.example`
* 백엔드 공유 계약: `docs/backend_data_contract.md`
* 분석 공유 계약: `docs/analysis_data_contract.md`
* DB 스키마 문서: `docs/db_schema.md`
* 데이터 수집 코드: `src/collectors/`
* 데이터 변환 코드: `src/transforms/`
* DB 적재 코드: `src/loaders/`
* 실행 진입점: `src/main.py`

특히 아래 컬럼명은 백엔드, 분석, 데이터 파이프라인 간 계약이므로 임의 변경하지 않는다.

* `station_id`
* `station_name`
* `parking_bike_count`
* `rack_count`
* `rack_rate`
* `latitude`
* `longitude`
* `collected_at`

컬럼명을 변경해야 할 경우, 백엔드/분석 담당자와 먼저 협의하고 README 또는 별도 문서에 변경 이력을 남긴다.

## 디렉토리 구조

```text
bike-balance-data-pipeline/
├─ src/
│  ├─ collectors/
│  ├─ loaders/
│  ├─ transforms/
│  ├─ config/
│  └─ main.py
├─ sql/
├─ dags/
├─ docs/
│  ├─ backend_data_contract.md
│  ├─ analysis_data_contract.md
│  └─ db_schema.md
├─ docker-compose.yml
├─ .env.example
├─ AGENTS.md
├─ GIT_CONVENTIONS.md
├─ requirements.txt
├─ README.md
└─ .gitignore
```

## 작업 원칙

### 1. API KEY와 DB 비밀번호 하드코딩 금지

실제 API KEY, DB 계정, 비밀번호는 코드에 직접 작성하지 않는다.

반드시 `.env`를 사용한다.

`.env`는 git에 올리지 않는다.

### 2. `.env.example`은 항상 최신 상태 유지

새로운 환경변수를 추가하면 `.env.example`에도 반드시 반영한다.

### 3. SQL schema 변경 시 주의

`raw`, `staging`, `mart`, `prediction` 스키마는 데이터 흐름을 구분하기 위한 구조다.

* `raw`: 외부 API에서 수집한 원천 데이터
* `staging`: 정제 중간 데이터
* `mart`: 분석/백엔드 조회용 가공 데이터
* `prediction`: 예측 결과 및 재배치 추천 결과

기존 테이블 컬럼을 삭제하거나 타입을 변경할 때는 백엔드/분석 담당자와 협의한다.

### 4. 실시간 데이터와 예측 데이터 구분

현재 상태 데이터와 예측 데이터는 구분한다.

* 현재 상태: 마지막 수집 시점 기준 대여소 상태
* 예측 데이터: 현재 상태와 과거 패턴을 기반으로 계산한 미래 예상값

`현재 상태`를 초단위 실시간이라고 표현하지 않는다.
프로젝트에서는 “준실시간 최신 상태” 또는 “마지막 수집 시점 기준 최신 상태”로 표현한다.

### 5. Airflow는 현재 확장 예정

현재 단계에서는 Airflow DAG 초안만 작성한다.

Airflow를 로컬 Windows 환경에 직접 설치하지 않는다.
추후 Docker 기반 Airflow 환경에서 실행하는 것을 기본 방향으로 한다.

## Git 작업 규칙

상세 Git 컨벤션은 `GIT_CONVENTIONS.md`를 따른다.

### 금지

```bash
git add .
git add -A
git push --force
git commit --no-verify
```

명시 승인 없이 `git push`를 임의 실행하지 않는다. 커밋까지만 진행하고 push는 사용자 확정 후에만 진행한다.

작업한 파일만 명시적으로 add한다.

예:

```bash
git add src/collectors/bike_status_collector.py
git add sql/001_create_schema.sql
```

### 커밋 전 확인

```bash
git status
git log -1
```

커밋 전에는 변경 파일이 의도한 범위인지 확인한다.

### 커밋 메시지 예시

```text
🎉 add : 데이터 파이프라인 초기 구조 생성
✨ feat : 따릉이 실시간 API 수집 기능 추가
🩹 fix : 대여소 좌표 변환 오류 수정
📝 docs : README 실행 방법 추가
🙈 gitfix : 환경변수 파일 ignore 추가
```

## 작업 시작 전 확인

작업 시작 전 현재 브랜치를 확인한다.

```bash
git branch
git status
```

팀에서 `dev` 브랜치를 사용한다면 최신 상태를 확인한다.

```bash
git fetch origin
git log HEAD..origin/dev --oneline
```

새 커밋이 있으면 작업 전에 병합한다.

```bash
git merge origin/dev
```

push 직전에도 dev 동기화 상태를 다시 확인한다.

```bash
git fetch origin
git log HEAD..origin/dev --oneline
```

브랜치 기준은 다음과 같다.

* `main`: 배포용. 직접 커밋을 지양한다.
* `dev`: 개발 통합 브랜치.
* feature 브랜치: `<type>/<description>` 형식으로 생성한다.

## 테스트/실행 명령어

가상환경 생성:

```bash
python -m venv .venv
```

가상환경 실행:

```bash
.\.venv\Scripts\activate
```

패키지 설치:

```bash
pip install -r requirements.txt
```

PostgreSQL 실행:

```bash
docker compose up -d
```

수집/적재 테스트:

```bash
python -m src.main
```

## 주의사항

* 실제 서울시 API KEY는 절대 커밋하지 않는다.
* `.env`, 로그, 임시 데이터 파일은 git에 올리지 않는다.
* API 응답 필드명이 바뀔 수 있으므로 collector와 transformer를 분리한다.
* 백엔드에서 사용하는 데이터는 가능하면 `mart` 또는 `prediction` 스키마 기준으로 제공한다.
* 분석가는 raw 테이블보다 mart 테이블을 우선 사용하도록 한다.
* 대여소 ID 기준은 `station_id`로 통일한다.
