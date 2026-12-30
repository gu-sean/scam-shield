"""사기 문구 규칙 표

- 주제별 파일로 나눔. 새 규칙은 가장 가까운 파일에 더함
- 순서가 화면에 보이는 이유의 순서이므로 아래 차례를 바꾸지 않음
"""

from app.detection.rules import alerts, credentials, fees, impersonation, notices, offers, secondhand, services
from app.detection.rules.base import TextRule, TextSignal

RULES: tuple[TextRule, ...] = (
    *impersonation.RULES,
    *secondhand.RULES,
    *notices.RULES,
    *fees.RULES,
    *services.RULES,
    *credentials.RULES,
    *offers.RULES,
    *alerts.RULES,
)

__all__ = ["RULES", "TextRule", "TextSignal"]
