"""오탐·미탐 신고를 저장할 형태로 바꿈. 원문 대신 검사 캐시와 같은 해시와 마스킹한 앞부분만 남김"""

from urllib.parse import urlsplit

from app import services
from app.detection.masking import mask_text
from app.stores.reports import EXCERPT_CHARS, FeedbackItem, FeedbackKind, FeedbackTarget


def url_excerpt(url: str) -> str:
    """경로·쿼리에는 토큰이나 개인정보가 들어갈 수 있어 호스트까지만 남김"""
    try:
        parts = urlsplit(url if "://" in url else f"http://{url}")
    except ValueError:
        return "(깨진 주소)"
    return f"{parts.scheme}://{parts.hostname or ''}"


def build_item(kind: FeedbackKind, target: FeedbackTarget, raw: str, reporter: str) -> FeedbackItem:
    if target == "url":
        # 같은 URL 검사 결과와 이어 볼 수 있게 check_url 캐시 키와 같은 해시를 씀
        return FeedbackItem(services.cache.key("url", raw), kind, target, url_excerpt(raw), reporter)
    masked = mask_text(raw)
    return FeedbackItem(services.cache.key("text", masked), kind, target, masked[:EXCERPT_CHARS], reporter)
