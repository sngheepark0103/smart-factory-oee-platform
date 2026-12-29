# Siemens / OPC UA 표준 태그 매핑 명세서 (시뮬레이션 & 확장 설계용)

> **문서 성격 안내**  
> 본 문서는 실제 현장의 특정 지멘스 PLC/CNC 프로젝트 주소를 복제한 문서가 아니라,  
> **시뮬레이션 환경(Python `asyncua` OPC UA 서버)과 향후 Siemens(SIMATIC S7 / SINUMERIK) 설비 연동을 위한 Vendor-agnostic 표준 데이터 매핑 명세서**입니다.

---

## 1. 아키텍처 매핑 원칙

- **설비 종속성 분리**: 설비·벤더마다 다른 OPC UA Node ID 및 원시 태그 이름을 Edge 어댑터(`src/edge/`) 계층에서 공통 도메인 DTO([models.py](../../src/domain/models.py))로 정규화합니다.
- **하위 파이프라인 불변성**: 정규화 이후의 상태 전이([transition_engine.py](../../src/domain/transition_engine.py)), OEE 산출, Feature 파이프라인, AI 이상 탐지 모델은 제조사와 무관하게 동일하게 동작합니다.

---

## 2. 이산 PLC 상태 태그 → `PlcRawSnapshot` 매핑

| 계층 / 시뮬레이션 OPC UA 경로 | 원시 데이터 타입 | 공통 DTO 필드 (`PlcRawSnapshot`) | 정규화 규칙 / 비고 |
|---|---|---|---|
| `Factory.Line_01.CNC_01.OperationState` | `Int32` | `operation_state` | 표준 Enum (`0:UNKNOWN ~ 5:FAULT`) |
| `Factory.Line_01.CNC_01.Mode` | `Int32` | `mode` | 표준 Enum (`0:UNKNOWN ~ 4:MAINTENANCE`) |
| `Factory.Line_01.CNC_01.PowerState` | `Int32` | `power_state` | 이진 플래그 (`0:OFF`, `1:ON`) |
| `Factory.Line_01.CNC_01.ErrorCode` | `Int32` | `error_code` | 설비 오류 코드 (`0` 정상, 그 외 매핑 테이블 참조) |
| `Factory.Line_01.CNC_01.AlarmCode` | `Int32` | `alarm_code` | 설비 경고/알람 코드 ([alarm_code_mapping.csv](../../mes/master_tables/alarm_code_mapping.csv)) |
| `Factory.Line_01.CNC_01.Estop` | `Int32` | `estop` | 비상정지 (`0:Normal`, `1:ESTOP`) |
| `Factory.Line_01.CNC_01.AliveCount` | `Int32` | `alive_count` | 설비 통신 생존 확인용 하트비트 |
| `Factory.Line_01.Conveyor_01.JamDetected` | `Int32` | `jam_detected` | 컨베이어 막힘 감지 (`0:Normal`, `1:Jam`) |
| `Factory.Line_01.TotalCount` | `Int32` | `total_count` | 라인 누적 총 생산 수량 |
| `Factory.Line_01.GoodCount` | `Int32` | `good_count` | 라인 누적 양품 수량 |
| `Factory.Line_01.RejectCount` | `Int32` | `reject_count` | 라인 누적 불량 수량 |

---

## 3. 연속 센서 태그 → `SensorTelemetry` 매핑

| 시뮬레이션 OPC UA 경로 | 원시 데이터 타입 | 공통 DTO 필드 (`SensorTelemetry`) | 물리 단위 / 비고 |
|---|---|---|---|
| `Factory.Line_01.CNC_01.AirTemperatureK` | `Double` | `air_temp_k` | 주변 온도 `[K]` (`> 0`) |
| `Factory.Line_01.CNC_01.ProcessTemperatureK` | `Double` | `process_temp_k` | 가공 온도 `[K]` (`> 0`) |
| `Factory.Line_01.CNC_01.RotationalSpeedRpm` | `Double` | `rotational_speed_rpm` | 스핀들 회전 속도 `[RPM]` (`>= 0`) |
| `Factory.Line_01.CNC_01.TorqueNm` | `Double` | `torque_nm` | 스핀들/서보 토크 `[Nm]` (`>= 0`) |
| `Factory.Line_01.CNC_01.ToolWearMin` | `Double` | `tool_wear_min` | 누적 공구 마모 시간 `[min]` (`>= 0`) |
| `Factory.Line_01.Conveyor_01.MotorCurrentA` | `Double` | `motor_current_a` | 컨베이어 구동 모터 전류 `[A]` (`>= 0`) |

---

## 4. 실제 Siemens 현장 설비 연동 시 확장 절차

실제 Siemens S7-1200/1500 또는 SINUMERIK 설비를 붙일 때는 도메인 코드를 수정하지 않고 아래 항목만 현장 시운전 체크리스트로 확인해 어댑터 설정(YAML)에 반영합니다.

1. CNC / PLC 모델명, 펌웨어 버전 및 OPC UA 서버 활성화 / 런타임 라이선스 보유 여부 확인
2. 실제 장비의 OPC UA Node ID 체계(`ns=...;s=...`) 확인 후 위 표준 경로 대신 설정 파일에 바인딩
3. 벤더 고유 상태/알람/에러 코드를 표준 `OperationState`, `EquipmentMode` 및 마스터 테이블에 매핑
