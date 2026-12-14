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
    PlcRawSnapshot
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
        product_id: Optional[str] = "BRAKEPOTER_A",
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

    
