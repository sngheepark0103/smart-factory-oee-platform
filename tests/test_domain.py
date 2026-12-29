"""도메인 DTO(models) 및 상태 전이 엔진(transition_engine) 단위·회귀 테스트."""

from datetime import datetime, timezone
import json
from pathlib import Path
import re

from pydantic import ValidationError
import pytest

from src.domain.models import (
    EquipmentMode,
    EventType,
    OperationState,
    PlcProcessedEvent,
    PlcRawSnapshot,
    SensorTelemetry,
)
from src.domain.transition_engine import TransitionEngine


# ============================================================
# 1. DTO 계약 테스트 (models.py)
# ============================================================
def test_timestamp_normalized_to_utc() -> None:
    """한국 시간(+09:00) 입력 시 자동으로 UTC(+00:00)로 변환되는지 검증."""
    ev = PlcProcessedEvent(
        timestamp="2026-03-03T17:00:00+09:00",
        equipmentId="CNC_01",
        eventType="STATE_TRANSITION",
        durationSec=150,
    )
    assert ev.timestamp == datetime(2026, 3, 3, 8, 0, 0, tzinfo=timezone.utc)
    assert ev.timestamp.tzinfo == timezone.utc
    assert ev.equipment_id == "CNC_01"
    assert ev.event_type == EventType.STATE_TRANSITION


def test_sensor_rejects_negative_values() -> None:
    """음수 토크 같은 물리 불가능 센서값이 ValidationError로 차단되는지 검증."""
    with pytest.raises(ValidationError):
        SensorTelemetry(
            timestamp="2026-03-03T08:00:00Z",
            equipment_id="CNC_01",
            air_temp_k=300.0,
            process_temp_k=310.0,
            rotational_speed_rpm=1500,
            torque_nm=-5.0,
            tool_wear_min=10.0,
        )


def test_domain_model_is_immutable() -> None:
    """과거 사실(Fact) 객체가 생성 후 수정 불가(frozen=True)인지 검증."""
    snap = PlcRawSnapshot(
        timestamp="2026-03-03T08:00:00Z",
        equipment_id="CNC_01",
    )
    with pytest.raises(ValidationError):
        snap.alarm_code = 99


# ============================================================
# 2. 상태 전이 엔진 단위 테스트 (transition_engine.py)
# ============================================================
def test_state_and_mode_transition_with_duration() -> None:
    """초기 스냅샷 이후 모드·상태 변경 시 유지 시간(duration_sec) 계산 검증."""
    engine = TransitionEngine()

    # 첫 스냅샷: 기준 상태만 저장하고 전이 이벤트는 발생하지 않아야 함
    first = engine.process_snapshot(
        PlcRawSnapshot(
            timestamp="2026-03-03T08:00:00Z",
            equipment_id="CNC_01",
            operation_state=OperationState.IDLE,
            mode=EquipmentMode.SETUP,
        )
    )
    assert first == []

    # 10초 후 SETUP -> AUTO, IDLE -> RUN 전환
    second = engine.process_snapshot(
        PlcRawSnapshot(
            timestamp="2026-03-03T08:00:10Z",
            equipment_id="CNC_01",
            operation_state=OperationState.RUN,
            mode=EquipmentMode.AUTO,
        )
    )
    assert len(second) == 2
    assert second[0].event_type == EventType.MODE_TRANSITION
    assert second[0].previous_mode == "SETUP"
    assert second[0].current_mode == "AUTO"
    assert second[1].event_type == EventType.STATE_TRANSITION
    assert second[1].previous_state == "IDLE"
    assert second[1].current_state == "RUN"
    assert second[1].duration_sec == 10.0


def test_alarm_escalation_closes_previous_alarm() -> None:
    """S03 핵심 규칙: 알람 21 -> 22 승격 시 21 OFF와 22 ON이 함께 발행되는지 검증."""
    engine = TransitionEngine()

    ev_warn = engine.process_snapshot(
        PlcRawSnapshot(
            timestamp="2026-03-03T08:08:11Z",
            equipment_id="Conveyor_01",
            operation_state=OperationState.RUN,
            mode=EquipmentMode.AUTO,
            alarm_code=21,
        )
    )
    assert [e.event_type for e in ev_warn] == [EventType.ALARM_ON]
    assert ev_warn[0].alarm_code == 21

    ev_stop = engine.process_snapshot(
        PlcRawSnapshot(
            timestamp="2026-03-03T08:09:10Z",
            equipment_id="Conveyor_01",
            operation_state=OperationState.RUN,
            mode=EquipmentMode.AUTO,
            alarm_code=22,
        )
    )
    assert [(e.event_type, e.alarm_code) for e in ev_stop] == [
        (EventType.ALARM_OFF, 21),
        (EventType.ALARM_ON, 22),
    ]


def test_production_complete_and_counter_reset() -> None:
    """Line_01 생산 증가분(delta) 계산 및 카운터 리셋 감지 검증."""
    engine = TransitionEngine()

    ev1 = engine.process_snapshot(
        PlcRawSnapshot(
            timestamp="2026-03-03T08:04:10Z",
            equipment_id="Line_01",
            total_count=1,
            good_count=1,
            reject_count=0,
        )
    )
    assert len(ev1) == 1
    assert ev1[0].event_type == EventType.PRODUCTION_COMPLETE
    assert ev1[0].delta_total == 1
    assert ev1[0].delta_good == 1
    assert ev1[0].delta_reject == 0

    ev2 = engine.process_snapshot(
        PlcRawSnapshot(
            timestamp="2026-03-03T08:07:00Z",
            equipment_id="Line_01",
            total_count=3,
            good_count=2,
            reject_count=1,
        )
    )
    assert ev2[0].delta_total == 2
    assert ev2[0].delta_good == 1
    assert ev2[0].delta_reject == 1

    # 작업 교대 등으로 카운터가 0으로 초기화된 경우
    ev3 = engine.process_snapshot(
        PlcRawSnapshot(
            timestamp="2026-03-03T08:10:00Z",
            equipment_id="Line_01",
            total_count=0,
            good_count=0,
            reject_count=0,
        )
    )
    assert [e.event_type for e in ev3] == [EventType.COUNTER_RESET]


# ============================================================
# 3. v1 실제 샘플 데이터 리플레이 회귀 테스트
# ============================================================
def _load_v1_raw_jsonl(path: Path) -> list[dict]:
    """주석(//)이 포함된 v1 Raw JSONL 샘플 파일을 파싱한다."""
    lines = [
        line
        for line in path.read_text(encoding="utf-8").splitlines()
        if not line.lstrip().startswith("//")
    ]
    text = "\n".join(lines)
    decoder = json.JSONDecoder()
    idx = 0
    records = []
    while idx < len(text):
        match = re.search(r"\S", text[idx:])
        if not match:
            break
        idx += match.start()
        obj, end = decoder.raw_decode(text, idx)
        records.append(obj)
        idx = end
    return records


def test_replay_v1_tooldelay_s02_sample() -> None:
    """v1 s02 Raw 샘플(44건)을 리플레이해 전이 이벤트 47건이 생성되는지 검증."""
    sample_path = (
        Path(__file__).resolve().parents[1]
        / "edge"
        / "raw_topic_samples"
        / "plc_raw_cnc_tooldelay_s02.jsonl"
    )
    raw_records = _load_v1_raw_jsonl(sample_path)
    engine = TransitionEngine()
    events: list[PlcProcessedEvent] = []

    for rec in raw_records:
        tags = rec["tags"]
        snap = PlcRawSnapshot(
            timestamp=rec["timestamp"],
            equipment_id=rec["equipmentId"],
            operation_state=tags.get("OperationState"),
            mode=tags.get("Mode"),
            power_state=tags.get("PowerState"),
            error_code=tags.get("ErrorCode", 0),
            alarm_code=tags.get("AlarmCode", 0),
            estop=tags.get("Estop", 0),
            jam_detected=tags.get("JamDetected", 0),
            total_count=tags.get("TotalCount"),
            good_count=tags.get("GoodCount"),
            reject_count=tags.get("RejectCount"),
        )
        events.extend(engine.process_snapshot(snap))

    assert len(raw_records) == 44
    assert len(events) == 47
    assert sum(1 for e in events if e.event_type == EventType.PRODUCTION_COMPLETE) == 12
    assert sum(1 for e in events if e.event_type == EventType.ALARM_ON) == 1