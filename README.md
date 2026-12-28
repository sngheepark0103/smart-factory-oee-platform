# Smart Factory OEE & Event-Driven Anomaly Detection Platform

**PLC 이산 이벤트 스트림 기반 실시간 설비 상태 복원, OEE 산출 및 조기 이상 탐지 파이프라인**

[![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Pydantic](https://img.shields.io/badge/Pydantic-v2-E92063)](https://docs.pydantic.dev/)
[![Kafka](https://img.shields.io/badge/Apache%20Kafka-Avro%20Schema-231F20?logo=apachekafka)](https://kafka.apache.org/)
[![Tests](https://img.shields.io/badge/pytest-7%20passed-0A9EDC?logo=pytest)](tests/test_domain.py)

---

## 1. 프로젝트 개요 (Executive Summary)

제조 현장의 설비(PLC)는 연속적인 가동 상태가 아니라 **상태가 전이되는 순간의 이산 태그 스냅샷**만 기록합니다. 이로 인해 단순 로그 적재만으로는 설비별 비계획 정지 시간, 라인 병목 전파, 그리고 불량 누적 전의 미세한 전조 증상을 실시간으로 파악하기 어렵습니다.

본 프로젝트는 `CNC → Conveyor → Vision` 가공 라인을 대상으로 **PLC Raw 스냅샷 → 상태 전이 이벤트 → OEE/Feature 산출 → 하이브리드 이상 탐지**로 이어지는 이벤트 기반 제조 데이터 파이프라인을 설계·구현했습니다.

- **핵심 성과 및 구현 포인트**
  - **상태 기반 이벤트 압축 및 타임라인 복원**: 설비별 In-Memory State 비교로 `STATE / MODE / ALARM / PRODUCTION` 전이 이벤트 및 체류 시간(`durationSec`) 산출
  - **현업 기준 OEE & 유효 생산량 분리**: `AUTO + RUN/COMPLETE` 가동 시간 집계와 알람·수동모드(`MANUAL`) 중 생산을 격리하는 **`Valid vs Isolated` 수량 분리** 구현
  - **시계열 Data Leakage 방지 탐지**: 도메인 규칙(Rule)과 직전 윈도우 기준(`shift(1).rolling(5)`) Rolling Z-score를 결합한 조기 경보 로직 구현
  - **엔터프라이즈 도메인 코어 및 회귀 테스트**: Pydantic v2 불변 DTO(`frozen=True`, UTC 정규화, camelCase/snake_case 양방향 호환) + `TransitionEngine` 구현 및 v1 샘플 리플레이 검증(`pytest 7 passed`)

---

## 2. 해결하고자 한 제조 현장의 문제 (Problem Statement)

| 현장 데이터 한계 | 발생하는 운영 리스크 | 본 프로젝트의 해결 방식 |
|---|---|---|
| **이산 PLC 로그의 시간 공백** | 두 이벤트 사이의 설비 상태·체류 시간이 기록되지 않아 OEE 가동률 및 다운타임 원인 집계가 불가능 | 설비별 상태 전이 엔진(`TransitionEngine`)과 Forward-fill 타임라인 복원으로 연속 구간(`durationSec`) 재구성 |
| **품질/운전 맥락 혼재** | 알람 활성 중이나 `MANUAL` 시운전 생산이 정상 생산량에 섞여 OEE 품질/성능 지표가 왜곡 | MES 기준 설비 상태(`AUTO` 여부·알람 활성)를 제품 완료 이벤트(`Line_01`)와 시점 매칭해 `valid` / `isolated` 분리 |
| **직렬 라인 정체 전파** | 하류 컨베이어 미세정지/Jam이 상류 CNC 정지로 이어지지만 단위 설비 로그만 보면 근본 원인 파악 지연 | 상·하류 설비 이벤트 동기화 및 알람 승격 라이프사이클(`Warning 21 → Stop 22` 시 하위 알람 자동 종료) 추적 |
| **사후적 불량 탐지 한계** | 불량품이 연속 발생한 뒤에야 이상을 인지해 공정 손실 확대 | 최근 5개 제품 슬라이딩 윈도우 기반 동적 Feature 추출 + `shift(1)` 기준 통계 이탈(Z-score) 조기 포착 |

---

## 3. 시스템 아키텍처 (System Architecture)

```text
[PLC / OT] ──▶ [Edge Transition Engine] ──▶ [Kafka (Avro)] ──▶ [MES OEE & Feature Pipeline] ──▶ [Anomaly Detection & Timeline]
```

![architecture](docs/architecture.png)

### 데이터 계약 및 스키마 설계 (Data Contract)
- **Raw Topic (`plc_raw_topic.avsc`)**: `equipmentId` 파티션 키 기반 설비별 태그 스냅샷 (`OperationState`, `Mode`, `PowerState`, `ErrorCode`, `AlarmCode`, `Estop`, `JamDetected`, `Total/Good/RejectCount`)
- **Processed Topic (`plc_processed_topic.avsc`)**: MES 작업지시(`jobId`, `productId`, `lotId`)를 결합하고 전이 유형(`STATE_TRANSITION`, `MODE_TRANSITION`, `ALARM_ON/OFF`, `PRODUCTION_COMPLETE`, `COUNTER_RESET`) 및 `durationSec`·증감분(`deltaTotal/Good/Reject`) 산출
- **Feature Topic (`plc_feature_topic.avsc`)**: `PRODUCTION_COMPLETE` 트리거 시 최근 5개 제품 Count Window 기반으로 13종 동적 운영 피처 생성

---

## 4. 핵심 엔지니어링 설계 (Key Engineering Highlights)

### ① 스트리밍·배치 공용 도메인 코어 (`src/domain/`)
- 인프라(파일 I/O, Kafka, DB) 의존성을 분리한 순수 도메인 모듈 설계로, 오프라인 배치 검증과 실시간 스트리밍·서빙에서 동일한 스키마 및 전이 로직 재사용
- **UTC 정규화 및 불변 객체 계약**: 타임존 혼재로 인한 시계열 연산 오류를 막기 위해 모든 타임스탬프를 UTC로 강제 정규화하며, 과거 사실(Fact) 이벤트 변조를 방지(`frozen=True`)
- **Alarm Lifecycle 정합성**: 상위 심각도 알람 발생(`21 Jam Warning → 22 Jam Stop`) 시 하위 알람 `ALARM_OFF` 이벤트를 동시 발행해 중복 활성 알람 상태 방지

### ② OEE 다운타임 및 유효 생산량 산출 (`mes/oee/`)
- **Availability**: `state in ["RUN", "COMPLETE"] and mode == "AUTO"` 구간만 유효 생산 시간으로 집계하고, 비생산 구간별 활성 알람 코드 매핑 ([downtime_cnc.py](mes/oee/downtime_cnc.py))
- **Valid vs Isolated 분리**: `Line_01` 생산 완료 시점 직전의 `CNC_01` 상태를 조회해 `alarm_active` 또는 `MANUAL` 모드 구간 생산량은 `isolated`로 별도 격리 ([production_count.py](mes/oee/production_count.py))

### ③ Feature 엔지니어링 및 하이브리드 이상 탐지 (`notebooks/`)
- **Count-based Sliding Window (`maxlen=5`)**: 생산 간격(`production_interval_avg/std`), CNC 가공 사이클(`cycle_time_avg/std`), 알람률(`alarm_rate`), 정지/수동 개입 빈도, 불량률·연속 불량(`reject_rate`, `reject_streak`) 추출
- **Data Leakage 차단 통계 탐지**: 현재 관측값이 기준 통계에 섞이지 않도록 `df[col].shift(1).rolling(5)`로 직전 정상 기준선 평균·표준편차를 산출해 `|Z| > 2` 탐지

```python
rule_alert = (
    (reject_streak >= 2) or
    (cycle_time_avg > baseline * 1.1) or
    (hold_rate > threshold)
)
stat_alert = abs(z_score) > 2
combined_alert = rule_alert or stat_alert
```

---

## 5. 검증 시나리오 및 분석 결과 (Scenarios & Verification)

| 시나리오 | 공정 상황 | 운영/품질 결과 (5-Product Window 기준) | 인터랙티브 결과 |
|---|---|---|---|
| **S01. 적시 대응**<br>*(Timely Response)* | `Tool Change` 알람(11) 발생 직후 `MANUAL` 전환 → 조치 및 시운전 후 복귀 | 조기 개입으로 `reject_rate = 0.0`, `reject_streak = 0` 유지하며 정상 생산 복귀 | [📊 타임라인](https://sngheepark0103.github.io/smart-factory-oee-platform/toolchange_s01_timeline.html) · [📓 노트북](notebooks/analytics/state_timeline_s01.ipynb) |
| **S02. 지연 대응**<br>*(Delayed Response)* | 알람(11) 활성 상태에서 `AUTO` 생산 강행 후 뒤늦게 개입 | 초기 양품 뒤 품질 열화 누적으로 `reject_rate` 최대 `0.8`, `reject_streak` 최대 `4`까지 급증 | [📊 타임라인](https://sngheepark0103.github.io/smart-factory-oee-platform/tooldelay_s02_timeline.html) · [📓 Feature](notebooks/feature_topic/feature_topic_tooldelay_s02.ipynb) · [📓 탐지](notebooks/anomaly_detection/anomaly_detection_tooldelay_s02.ipynb) |
| **S03. 라인 정체 전파**<br>*(Line Jam)* | 하류 `Conveyor_01` 미세정지(20) → Jam 경고(21) → Jam 정지(22)로 격상 | 하류 정체가 상류 `CNC_01` 강제 정지(`HOLD`)로 전파, 윈도우 내 알람 4건(`alarm_rate = 0.67`) 발생 | [📊 CNC](https://sngheepark0103.github.io/smart-factory-oee-platform/cnc_line_jam_timeline_03.html) · [📊 Conveyor](https://sngheepark0103.github.io/smart-factory-oee-platform/conveyor_line_jam_03_timeline.html) · [📓 노트북](notebooks/analytics/state_timeline_s03.ipynb) |

---

## 6. v2 아키텍처 고도화 로드맵 (In Progress)

> [!NOTE]
> 기존 v1(`v1.0.0`, `release/v1` 태그/브랜치 보존)의 도메인 설계를 기반으로 **실시간 OT 스트리밍 및 ML/DL 예지보전 플랫폼(v2)**으로 단계적 확장 중입니다.

- [x] **Phase 1-A**: 도메인 공용 DTO 계약(`models.py`) · 상태 전이 엔진(`TransitionEngine`) · v1 리플레이 회귀 테스트(`pytest 7 passed`)
- [ ] **Phase 1-B**: OEE(A·P·Q) 공용 계산기 + Python `asyncua` OPC UA 시뮬레이터(이산 PLC + `ai4i2020` 연속 센서) + Docker Compose(Kafka · Avro · TimescaleDB)
- [ ] **Phase 2**: ML 이상 탐지 & 원인 설명 (`Rule + Z-score` Baseline vs `Isolation Forest` vs `LightGBM + SHAP`)
- [ ] **Phase 3**: PyTorch `1D-CNN` / `LSTM Autoencoder` 다변량 시계열 복원오차 기반 조기 이상 탐지
- [ ] **Phase 4**: FastAPI 실시간 추론 서빙 & Spring Boot MES 예지 알람 연동

---

## 7. 실행 및 테스트 방법 (Quick Start)

```bash
# 1. 가상환경 생성 및 의존성 설치 (Python 3.12)
python -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements.txt

# 2. 도메인 모델 및 상태 전이 회귀 테스트 실행
python -m pytest -v

# 3. v1 OEE 다운타임 및 유효/격리 생산량 산출 실행
python mes/oee/downtime_cnc.py
python mes/oee/production_count.py
```

---

## 8. 기술 스택 & 설계 문서

- **Core & Streaming**: Python 3.12, Pydantic v2, Apache Kafka, Avro Schema, asyncua (OPC UA)
- **Analytics & Testing**: Pandas, NumPy, Plotly, scikit-learn, pytest
- **설계 문서**: [PLC 태그 정의서](docs/plc_tag_definition.md) · [Edge 전이 설계](docs/edge_transition_design.md) · [Feature 생성 로직](docs/feature_generation_logic.md) · [전체 문서 폴더](docs/)
