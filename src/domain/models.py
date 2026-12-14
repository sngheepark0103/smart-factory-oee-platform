"""도메인 공용 데이터 계약(DTO) 정의 모듈.

OT(OPC UA) → Edge → Kafka(Avro/JSON) → OEE/Feature → ML/DL 서빙 전 구간에서
동일한 스키마·불변성·UTC 타임스탬프 계약을 보장한다.
"""

from datetime import datetime, timezone
from enum import Enum, IntEnum
from typing import Annotated, Literal, Optional

from pydantic import AfterValidator, BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel


def _ensure_utc(dt: datetime) -> datetime:
    """타임존 없는 datetime은 UTC로 간주하고, 타 타임존은 UTC로 정규화한다."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


# 모든 도메인 이벤트가 공유하는 UTC-aware 타임스탬프 타입
UtcDatetime = Annotated[datetime, AfterValidator(_ensure_utc)]
BinaryFlag = Literal[0, 1]


class DomainModel(BaseModel):
    """모든 도메인 DTO의 공통 베이스 클래스 (불변성 + 공백 제거 + camelCase 호환)."""

    model_config = ConfigDict(
        frozen=True,                # 과거 사실(Fact) 불변 객체화
        str_strip_whitespace=True,  # 앞뒤 공백 자동 제거
        alias_generator=to_camel,   # Python(snake_case) <-> JSON/Avro(camelCase) 자동 변환
        populate_by_name=True,      # 양쪽 이름 모두 입력 허용
    )


class OperationState(IntEnum):
    """설비 동작 상태 코드표 (docs/plc_tag_definition.md)."""

    UNKNOWN = 0
    RUN = 1
    IDLE = 2
    HOLD = 3
    COMPLETE = 4
    FAULT = 5


class EquipmentMode(IntEnum):
    """설비 운전 모드 코드표 (docs/plc_tag_definition.md)."""

    UNKNOWN = 0
    AUTO = 1
    MANUAL = 2
    SETUP = 3
    MAINTENANCE = 4


class EventType(str, Enum):
    """상태 전이 이벤트 유형 (edge/avro_schemas/plc_processed_topic.avsc)."""

    STATE_TRANSITION = "STATE_TRANSITION"
    MODE_TRANSITION = "MODE_TRANSITION"
    ALARM_ON = "ALARM_ON"
    ALARM_OFF = "ALARM_OFF"
    PRODUCTION_COMPLETE = "PRODUCTION_COMPLETE"
    COUNTER_RESET = "COUNTER_RESET"


class PlcRawSnapshot(DomainModel):
    """PLC 이산 태그 원시 스냅샷 DTO (OPC UA -> factory.plc.raw)."""

    timestamp: UtcDatetime
    equipment_id: str = Field(..., min_length=1)
    operation_state: Optional[OperationState] = None
    mode: Optional[EquipmentMode] = None
    power_state: Optional[BinaryFlag] = None
    error_code: int = Field(default=0, ge=0)
    alarm_code: int = Field(default=0, ge=0)
    estop: BinaryFlag = 0
    jam_detected: BinaryFlag = 0
    total_count: Optional[int] = Field(default=None, ge=0)
    good_count: Optional[int] = Field(default=None, ge=0)
    reject_count: Optional[int] = Field(default=None, ge=0)
    alive_count: int = Field(default=0, ge=0, description="설비 통신 생존 확인용 하트비트")


class SensorTelemetry(DomainModel):
    """CNC 연속 센서 Raw DTO (OPC UA -> factory.sensor.raw)."""

    timestamp: UtcDatetime
    equipment_id: str = Field(..., min_length=1)
    product_type: Literal["L", "M", "H"] = "M"
    air_temp_k: float = Field(..., gt=0, description="주변 온도 [K]")
    process_temp_k: float = Field(..., gt=0, description="가공 온도 [K]")
    rotational_speed_rpm: float = Field(..., ge=0, description="스핀들 회전수 [RPM]")
    torque_nm: float = Field(..., ge=0, description="토크 [Nm]")
    tool_wear_min: float = Field(..., ge=0, description="누적 공구 마모 [min]")
    motor_current_a: Optional[float] = Field(
        default=None, ge=0, description="컨베이어 모터 전류 [A]"
    )


class PlcProcessedEvent(DomainModel):
    """가공된 상태 전이 이벤트 DTO (Edge -> factory.plc.processed)."""

    timestamp: UtcDatetime
    edge_id: str = Field(default="EDGE_01", min_length=1)
    equipment_id: str = Field(..., min_length=1)
    job_id: Optional[str] = None
    product_id: Optional[str] = None
    lot_id: Optional[str] = None
    event_type: EventType
    previous_state: Optional[str] = None
    current_state: Optional[str] = None
    previous_mode: Optional[str] = None
    current_mode: Optional[str] = None
    duration_sec: Optional[float] = Field(default=None, ge=0)
    alarm_code: Optional[int] = Field(default=None, ge=0)
    delta_total: Optional[int] = Field(default=None, ge=0)
    delta_good: Optional[int] = Field(default=None, ge=0)
    delta_reject: Optional[int] = Field(default=None, ge=0)