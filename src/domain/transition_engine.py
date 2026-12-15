"""Edge 상태 전이 엔진 모듈.

PLC Raw 스냅샷 스트림(PlcRawSnapshot)을 설비별 In-Memory State와 비교해
의미 기반 전이 이벤트(PlcProcessedEvent)로 변환한다.
"""

from dataclasses import dataclass
from datetime import datetime
import logging
from typing import Dict, List, Optional

from src.domain.models import (
    EquipmentMode,
    EventType,
    OperationState,
    PlcProcessedEvent,
    PlcRawSnapshot,
)

logger = logging.getLogger(__name__)


@dataclass
class EquipmentState:
    """설비 1대의 직전 상태를 보관하는 In-Memory State Store."""

    last_state: Optional[OperationState] = None
    last_mode: Optional[EquipmentMode] = None
    last_state_change_ts: Optional[datetime] = None
    last_alarm_code: int = 0
    last_total_count: int = 0
    last_good_count: int = 0
    last_reject_count: int = 0


class TransitionEngine:
    """PLC Raw 스냅샷을 상태/모드/알람/생산 전이 이벤트로 변환하는 엔진."""

    def __init__(
        self,
        edge_id: str = "EDGE_01",
        job_id: Optional[str] = "JOB_001",
        product_id: Optional[str] = "BRAKEROTER_A",
        lot_id: Optional[str] = "LOT_01",
    ) -> None:
        self.edge_id = edge_id
        self.job_id = job_id
        self.product_id = product_id
        self.lot_id = lot_id
        self._states: Dict[str, EquipmentState] = {}

    def update_job_context(
        self,
        job_id: Optional[str],
        product_id: Optional[str],
        lot_id: Optional[str],
    ) -> None:
        """MES로부터 새 작업지시(Job/Product/Lot)를 받아 컨텍스트를 갱신한다."""
        self.job_id = job_id
        self.product_id = product_id
        self.lot_id = lot_id

    def _build_event(
        self,
        snapshot: PlcRawSnapshot,
        event_type: EventType,
        **fields: object,
    ) -> PlcProcessedEvent:
        """불변(frozen=True) PlcProcessedEvent를 생성 시점에 한 번에 조립한다."""
        return PlcProcessedEvent(
            timestamp=snapshot.timestamp,
            edge_id=self.edge_id,
            equipment_id=snapshot.equipment_id,
            job_id=self.job_id,
            product_id=self.product_id,
            lot_id=self.lot_id,
            event_type=event_type,
            **fields,
        )

    def process_snapshot(self, snapshot: PlcRawSnapshot) -> List[PlcProcessedEvent]:
        """Raw 스냅샷 1건을 처리해 발생한 전이 이벤트 목록을 반환한다."""
        eq_id = snapshot.equipment_id
        if eq_id not in self._states:
            self._states[eq_id] = EquipmentState()

        state = self._states[eq_id]
        events: List[PlcProcessedEvent] = []

        # 1) 운전 모드 전이 (MODE_TRANSITION)
        if snapshot.mode is not None:
            if state.last_mode is not None and snapshot.mode != state.last_mode:
                events.append(
                    self._build_event(
                        snapshot,
                        EventType.MODE_TRANSITION,
                        previous_mode=state.last_mode.name,
                        current_mode=snapshot.mode.name,
                    )
                )
            state.last_mode = snapshot.mode

        # 2) 설비 동작 상태 전이 (STATE_TRANSITION + duration_sec 계산)
        if snapshot.operation_state is not None:
            if (
                state.last_state is not None
                and snapshot.operation_state != state.last_state
            ):
                duration: Optional[float] = None
                if state.last_state_change_ts is not None:
                    raw_duration = (
                        snapshot.timestamp - state.last_state_change_ts
                    ).total_seconds()
                    if raw_duration < 0:
                        logger.warning(
                            "Out-of-order timestamp for %s: %.3fs",
                            eq_id,
                            raw_duration,
                        )
                    duration = max(0.0, raw_duration)

                events.append(
                    self._build_event(
                        snapshot,
                        EventType.STATE_TRANSITION,
                        previous_state=state.last_state.name,
                        current_state=snapshot.operation_state.name,
                        duration_sec=duration,
                    )
                )
                state.last_state_change_ts = snapshot.timestamp
            elif state.last_state is None:
                state.last_state_change_ts = snapshot.timestamp
            state.last_state = snapshot.operation_state

        # 3) 알람 변경 (ALARM_OFF -> ALARM_ON, 승격 시 기존 알람 자동 종료)
        if snapshot.alarm_code != state.last_alarm_code:
            if state.last_alarm_code != 0:
                events.append(
                    self._build_event(
                        snapshot,
                        EventType.ALARM_OFF,
                        alarm_code=state.last_alarm_code,
                    )
                )
            if snapshot.alarm_code != 0:
                events.append(
                    self._build_event(
                        snapshot,
                        EventType.ALARM_ON,
                        alarm_code=snapshot.alarm_code,
                    )
                )
            state.last_alarm_code = snapshot.alarm_code

        # 4) 생산량 증가 / 카운터 리셋 (PRODUCTION_COMPLETE / COUNTER_RESET)
        if snapshot.total_count is not None:
            good = snapshot.good_count or 0
            reject = snapshot.reject_count or 0

            if snapshot.total_count > state.last_total_count:
                events.append(
                    self._build_event(
                        snapshot,
                        EventType.PRODUCTION_COMPLETE,
                        delta_total=snapshot.total_count - state.last_total_count,
                        delta_good=max(0, good - state.last_good_count),
                        delta_reject=max(0, reject - state.last_reject_count),
                    )
                )
            elif snapshot.total_count < state.last_total_count:
                events.append(self._build_event(snapshot, EventType.COUNTER_RESET))

            state.last_total_count = snapshot.total_count
            state.last_good_count = good
            state.last_reject_count = reject

        return events