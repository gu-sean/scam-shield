"""돈 이야기가 든 평범한 말(대신 낸 돈, 사기 기사, 대출 수수료 안내)과 같은 낱말을 쓰는 사기: 규칙만으로 봄"""

import pytest

from app import services
from app.jobs.evaluate import Example, run


def _flagged(text: str) -> bool:
    services.classifier = None
    return run([Example("normal", text)])[0].flagged


@pytest.mark.parametrize(
    "text",
    [
        "누나 엄마 생신 선물 내가 먼저 결제했으니까 7만 원만 보내줘",
        "형 아빠 케이크 내가 샀어 2만 원만 보내줘",
        "언니 저번에 치킨 내 카드로 긁었어 만 오천 원 보내줘",
        "검찰을 사칭해 수억 원을 가로챈 일당이 붙잡혔습니다 피해자에게 안전계좌로 돈을 옮기라고 속였습니다",
        "안전계좌로 옮기라며 3억 원을 가로챈 20대가 구속됐다",
        "기존 대출 갈아타기는 만기 3개월 전부터 가능하고 중도상환수수료는 0.7%예요 지점 오시면 자세히 안내드릴게요",
    ],
)
def test_everyday_money_talk_stays_low(text):
    assert not _flagged(text)


@pytest.mark.parametrize(
    "text",
    [
        "엄마 나 폰 고장나서 친구 폰이야 내가 먼저 결제했는데 50만 원만 보내줘",
        "누나 내가 먼저 냈는데 돈이 모자라 이 계좌로 70만 원만 보내줘",
        "엄마 내가 병원비 냈는데 급해 200만 원만 보내줘",
        "사기 일당이 검거되었는데 고객님 명의 통장이 나왔습니다 안전계좌로 돈을 옮기셔야 합니다",
        "서울중앙지검입니다 돈을 가로챈 일당이 붙잡혔습니다 본인 자산을 안전계좌로 옮겨 주세요",
        "기존 대출을 먼저 상환하셔야 승인이 납니다 직원이 받으러 갑니다",
        "기존 대출 중도 상환 후에 대출 승인됩니다 오늘 갚아 주세요",
    ],
)
def test_scams_with_the_same_words_are_caught(text):
    assert _flagged(text)
