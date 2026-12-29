# FANUC (FOCAS) 표준 태그 매핑 설계서 (향후 확장 설계용)

> **문서 성격 안내**  
> 본 문서는 **향후 FANUC CNC(0i, 30i, 31i 등) 설비를 추가로 연동할 때를 대비한 Vendor-agnostic 확장 설계 명세서**입니다.  
> 현재 프로젝트는 OPC UA 시뮬레이션 기반으로 동작하며, FANUC FOCAS 어댑터 연동 시에도 기존 DTO([models.py](../../src/domain/models.py))와 `TransitionEngine`을 수정 없이 재사용할 수 있도록 개념 매핑 기준을 정의합니다.

---

## 1. 확장 아키텍처 원칙

```text
[FANUC CNC] ──(Ethernet / FOCAS)──▶ [FANUC Adapter (매핑/정규화)] ──▶ [PlcRawSnapshot / SensorTelemetry] ──▶ [TransitionEngine]
```

- FANUC 장비는 OPC UA가 아닌 전용 라이브러리(**FOCAS**) 및 **PMC** 영역을 통해 데이터를 제공하는 경우가 많습니다.
- 따라서 수집 어댑터 계층에서 FOCAS API 호출 결과를 공통 도메인 DTO로 변환하면, 뒤쪽 OEE·Feature·ML/DL 파이프라인을 그대로 공유할 수 있습니다.

---

## 2. FOCAS 수집 함수 → 공통 DTO 개념 매핑

| FOCAS API 함수 (수집 대상) | 수집 데이터 성격 | 매핑 대상 공통 DTO 필드 | 현장 연동 시 구현 메모 |
|---|---|---|---|
| `cnc_statinfo()` | CNC 운전 상태·모드·알람 플래그 | `PlcRawSnapshot.operation_state`, `mode` | 기종별 상태/모드 코드값을 표준 `OperationState` / `EquipmentMode` Enum으로 매핑 |
| `cnc_rdalmmsg()` | 활성 알람 번호 및 메시지 | `PlcRawSnapshot.alarm_code`, `error_code` | 벤더 알람 번호를 [alarm_code_mapping.csv](../../mes/master_tables/alarm_code_mapping.csv) 체계로 변환 |
| `pmc_rdpmcrng()` | PMC 래더 접점 (도어, 비상정지, 카운터 등) | `PlcRawSnapshot.estop`, `total_count` 등 | 실제 라인 PLC/PMC 메모리 맵은 장비별 래더 사양서(LADDER-III) 확인 후 설정으로 바인딩 |
| `cnc_rdspmeter()` | 스핀들 회전 속도 및 스핀들 부하율 | `SensorTelemetry.rotational_speed_rpm`, `torque_nm` | 부하율/전류 단위를 물리 단위 또는 정규화 피처로 변환 |
| `cnc_rdposition()` | 축 위치(기계/절대 좌표) | 향후 확장 센서 필드 | 가공 경로·사이클 구간 분리 및 이상 탐지 고도화 시 활용 가능 |

---

## 3. 실제 FANUC 현장 연동 시 확인 사항

1. **CNC 기종 및 FOCAS 라이브러리 호환성**: 대상 컨트롤러(`0i`, `30i`, `31i` 등)별 FOCAS 함수 지원 여부 및 32/64bit 네이티브 DLL 호환 확인
2. **PMC 주소 매핑 테이블 외부화**: 장비/제조사(공작기계 본체)마다 달라지는 비상정지·도어·생산 카운트 PMC 주소는 코드에 하드코딩하지 않고 어댑터 설정 파일(YAML)로 분리
3. **수집 주기 분리**: 상태/알람(`PlcRawSnapshot`)은 변경 감지 위주로, 스핀들/부하(`SensorTelemetry`)는 고정 주기 폴링으로 분리 수집
