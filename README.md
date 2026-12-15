# 스마트 팩토리 OEE & 이벤트 기반 이상 탐지 플랫폼

> **생산 손실이 발생하기 전에 이상 징후를 조기에 탐지합니다.**

> [!NOTE]
> **🚀 v2 아키텍처 고도화 진행 중 (`feat/phase1-opcua-kafka-oee`)**  
> 현재 `master`는 이벤트 기반 프로토타입(v1)이며, 실시간 OT-to-AI 플랫폼(v2)으로 확장 개발 중입니다.  
> - **Phase 1**: OPC UA 시뮬레이터(이산 PLC + `ai4i2020` 연속 센서) → Kafka(Avro) → 실시간 OEE/Feature & TimescaleDB  
> - **Phase 2**: ML 이상 탐지 & 원인 설명 (`Rule + Z-score` Baseline vs `Isolation Forest` vs `LightGBM + SHAP`)  
> - **Phase 3**: PyTorch `1D-CNN` / `LSTM Autoencoder` 기반 다변량 시계열 조기 이상 탐지  
> - **Phase 4**: FastAPI 실시간 추론 서빙 & Spring Boot MES 예지 알람 연동

---

## 문제 정의 (Problem)

생산 손실은 이상 발생 그 자체가 아니라 **늦은 탐지 시점** 때문에 발생합니다.

- 원시 PLC 데이터만으로는 설비의 연속적인 동작 흐름을 직접 파악하기 어렵습니다.
- 조기 이상 신호는 존재하지만, 단편적인 이벤트 로그 속에 숨겨져 있습니다.

---

## 프로젝트 핵심 역할 (What This Project Does)

본 프로젝트는 **이벤트 기반 제조 데이터 파이프라인(Event-Driven Pipeline)**을 구축하여:

- 원시 PLC 신호를 의미 있는 생산 이벤트로 변환하고
- 이벤트 시퀀스로부터 연속적인 생산 타임라인을 복원하며
- 실제 설비 동작 기반으로 OEE(설비종합효율)를 산출하고
- 생산 동적 특성에서 Feature 신호를 추출하여
- 품질·생산 손실이 가시화되기 전에 이상 징후를 조기에 탐지합니다.

---

## 시스템 흐름 (System Flow)

```
PLC → Edge → Kafka → MES → Feature → Detection → Visualization
```
![architecture](docs/architecture.png)

원시 PLC 신호를 구조화된 설비 동작 이벤트와 이상 탐지 시그널로 변환하는 파이프라인입니다.

---

## 해결 과제 (Challenge)

### 1. PLC 데이터의 한계
PLC는 연속적인 시스템 상태가 아니라 **상태가 바뀐 순간의 이산 신호**만 기록합니다.

- 상태 변화 시점의 이벤트만 기록됨
- 두 이벤트 사이의 설비 상태는 암묵적으로만 존재
- 원시 로그만으로는 생산 흐름과 체류 시간을 직접 관찰할 수 없음

→ **이벤트 시퀀스로부터 연속적인 시스템 거동을 복원해야 합니다.**

### 2. 이상 탐지의 한계
제조 현장의 이상 탐지는 단순 오류 구분을 넘어 **"생산 손실이 발생하기 전에 얼마나 일찍 잡느냐"**가 핵심입니다.

- **Rule 기반 탐지**: 명확한 고장은 잡지만, 이미 공정 열화가 진행된 뒤(사후)에 반응
- **통계 기반 탐지**: 미세한 변화는 포착하지만, 노이즈가 섞인 이벤트 데이터에서는 불안정
- 단일 기법만으로는 조기 탐지와 신뢰성을 동시에 확보하기 어려움

→ **조기 변화 신호와 도메인 신뢰 조건을 결합한 하이브리드 탐지가 필요합니다.**

---

## 해결 방안 (Solution)

### 1. 설비 거동 복원 (Behavior Reconstruction)
이산 이벤트 로그를 연속적인 생산 흐름으로 재구성합니다.

- 시간 순서에 따른 상태·모드·알람 전이 연결
- 각 구간의 유지 시간(`durationSec`) 및 생산 간격 산출
- 설비 간(CNC ↔ Conveyor) 흐름 의존성 타임라인 복원

### 2. Feature 엔지니어링 (Feature Transformation)
이벤트 스트림을 최근 5개 제품 슬라이딩 윈도우 기반의 정량 신호로 변환합니다.

- 생산 간격 (`production_interval_avg / std`: 속도 저하 감지)
- 불량률 및 연속 불량 (`reject_rate / reject_streak`: 품질 열화 감지)
- 알람 빈도 (`alarm_count / alarm_rate`: 설비 불안정성 감지)
- 정지/대기 비율 (`hold_count / idle_count / manual_mode_count`: 흐름 방해 및 작업자 개입)

📓 [Feature 생성 로직 노트북](notebooks/feature_topic/feature_topic_tooldelay_s02.ipynb)

### 3. 하이브리드 이상 탐지 (Hybrid Detection)
도메인 규칙(Rule)과 통계적 편차(Rolling Z-score)를 결합해 조기 경보를 생성합니다.

```python
rule_alert = (
    (reject_streak >= 2) or
    (cycle_time_avg > baseline * 1.1) or
    (hold_rate > threshold)
)

stat_alert = abs(z_score) > 2

combined_alert = rule_alert or stat_alert
```

- **Rule 기반**: 확정적 고장/불량 패턴 포착
- **통계 기반**: 정상 기준선 대비 초기 편차 포착
- **하이브리드**: 빠른 조기 탐지와 높은 신뢰성 동시 확보

📓 [이상 탐지 로직 노트북](notebooks/anomaly_detection/anomaly_detection_tooldelay_s02.ipynb)

---

## 주요 시나리오 (Interactive)

### 1. 적시 대응 (Timely Response)
📊 [타임라인 보기](https://sngheepark0103.github.io/smart-factory-oee-platform/toolchange_s01_timeline.html)  
📓 [상태 복원 노트북](notebooks/analytics/state_timeline_s01.ipynb)

### 2. 지연 대응 — 숨은 이상 (Delayed Response)
📊 [타임라인 보기](https://sngheepark0103.github.io/smart-factory-oee-platform/tooldelay_s02_timeline.html)  
📓 [상태 복원 노트북](notebooks/analytics/state_timeline_s02.ipynb)

### 3. 라인 정체 전파 (Line Jam)
📊 [CNC 타임라인](https://sngheepark0103.github.io/smart-factory-oee-platform/cnc_line_jam_timeline_03.html)  
📊 [Conveyor 타임라인](https://sngheepark0103.github.io/smart-factory-oee-platform/conveyor_line_jam_03_timeline.html)  
📓 [상태 복원 노트북](notebooks/analytics/state_timeline_s03.ipynb)

---

## 핵심 인사이트 (Key Insight)

> **생산 손실은 이상 그 자체가 아니라 '대응 타이밍'이 결정한다.**

---

## 기술 스택 (Tech Stack)

Kafka · Python · Pandas · Plotly · PLC / MES  

---

## 상세 문서 (Docs)

[상세 설계 문서 보기](docs/)
