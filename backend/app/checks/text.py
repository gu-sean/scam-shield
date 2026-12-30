"""글 판정: 규칙 → 위험 목록·유사 사례 → (애매할 때만) 모델·LLM"""

import re
import time
from collections import Counter

from app import services
from app.ai.classifier import (
    CLASSIFIER_THRESHOLD,
    CLASSIFIER_WIDE_THRESHOLD,
    LONG_TEXT_THRESHOLD,
    SPAM_THRESHOLD,
    Analysis,
)
from app.ai.llm import SCHEMA, SYSTEM_PROMPT, LlmVerdict, build_prompt
from app.checks import url as url_check
from app.checks.advice import (
    ACTIONS,
    ADULT_SUMMARY,
    APPROACH_ACTIONS,
    APPROACH_TOPIC,
    CODE_TOPICS,
    GAMBLING_SUMMARY,
    HIDDEN_SUMMARY,
    INSTALL_ACTIONS,
    LINK_CONTEXT_SUMMARY,
    LINK_TALK,
    MONEY_CONTEXT_SUMMARY,
    NO_LINK,
    OTHER_IMPERSONATION,
    REQUEST_CONTEXT_SUMMARY,
    SEEN_SUMMARY,
    SPAM_ACTIONS,
    SPAM_SIGNAL,
    SPAM_SUMMARY,
    SUMMARY,
    UNCHECKED,
    UNCHECKED_SUMMARIES,
    WEAK_SIGNALS_SUMMARY,
    situation,
    topic_actions,
)
from app.checks.model import card_delivery_notice, harmless_topic, model_analysis, owner_account_advice
from app.checks.url import MAX_AGE_LOOKUPS, age_reasons, lookup_threats, result_ttl, start_age_lookups
from app.detection.combos import LURE_CODES, install_request, money_request, script_combo, sensitive_request
from app.detection.context import rule_view, warning_context
from app.detection.domain import analyze_url, extract_host, is_known_site, is_official_link
from app.detection.masking import hidden_address, mask_text
from app.detection.scoring import PATTERN_COMBO_MIN, WEIGHTS, needs_llm, risk_level, score
from app.detection.text_rules import analyze_text, extract_urls, guess_scam_type
from app.lookups.safe_browsing import ADVISORY_URL, ATTRIBUTION
from app.schemas import CheckTextRequest, CheckTextResponse, LlmRequest, SimilarCase
from app.stores.sightings import Checker

# bge-m3 코사인 유사도가 이 이상인 사례만 보여주거나 LLM에 넘김 (정상 메시지 중앙값 0.51 바로 위)
SIMILAR_CASE_DISPLAY_MIN = 0.53
# 결과에 보여 줄 사례 수. 판정한 수법과 유형이 같은 것만 보여 주므로 넉넉히 찾은 뒤 거름
# 사례가 길면 '이렇게 하세요'가 아래로 밀리므로 둘까지만
SIMILAR_CASE_SEARCH = 8
SIMILAR_CASE_SHOW = 2
# LLM에 물어야 할 메시지인데 답을 못 받았을 때 (키가 없거나 호출 실패). 위험도는 올리지 않고 확인을 권함
LONE_CONTEXT_CODES = frozenset({"FAMILY_CALL", "AUTH_CODE", "EVENT_INVITE", "GOV_NOTICE"})

# 텍스트 결과의 '발견한 신호'에 규칙 이름과 함께 보여줄 조합·링크 근거. 점수에 들어간 것은 화면에도 나와야 함
EXTRA_SIGNAL_LABELS = {
    "SCRIPT_COMBO": "사기 수법에 자주 함께 나오는 말의 조합",
    "LURE_LINK": "미끼 문구와 함께 온 낯선 링크",
    "TYPOSQUAT": "공식 사이트 주소를 흉내 낸 링크",
    "BRAND_IN_DOMAIN": "공식 사이트 주소를 흉내 낸 링크",
    "IP_HOST": "숫자로 된 주소의 링크",
    "IP_LIKE_HOST": "숫자로 된 주소처럼 꾸민 링크",
    "HOMOGLYPH_HOST": "다른 나라 글자로 공식 주소를 흉내 낸 링크",
    "USERINFO_HOST": "'@' 앞에 다른 주소를 넣어 꾸민 링크",
    "GOV_LOOKALIKE": "정부 기관을 흉내 낸 링크",
    "LURE_HOST": "사기 문자에 자주 쓰이는 이름의 링크",
    "SPLIT_WORDS": "차단을 피하려고 낱말 사이에 기호를 끼운 글",
    "HIDDEN_ADDRESS": "차단을 피하려고 글자를 바꿔 적은 주소",
    "BLOCKLIST": "위험 사이트 목록에 있는 링크",
    "SAFE_BROWSING": "위험 사이트 목록에 있는 링크",
    "NEW_DOMAIN": "만든 지 30일이 안 된 주소의 링크",
    "NEW_CERT": "보안 인증서를 처음 받은 지 30일이 안 된 링크",
    "IDENTIFIER_SEEN_RISKY": "최근 여러 사람의 의심 메시지에 나온 번호·계좌",
    "MODEL_RISKY": "자체 AI 모델: 사기 문장과 비슷함",
    "MODEL_RISKY_MONEY": "자체 AI 모델: 사기 문장과 비슷함",
}
# 규칙이 짚은 도박 광고, 또는 다른 수법 없이 주소만 바꿔 적은 글
SPLIT_WORDS = re.compile(
    "|".join(f"{a}[.*^_~;ㆍᆞ·]{b}" for a, b in ("택배", "대출", "신용", "한도", "주소", "인증", "환급"))
)
GAMBLING_CODES = frozenset(
    {
        "GAMBLING_AD",
        "GAMBLING_CONTACT",
        "GAMBLING_ACCOUNT_BAIT",
        "GAMBLING_HANGUL_HOST",
        "GAMBLING_SLANG",
    }
)
# 도박인지 성인 광고인지 가를 수 없거나 성인 광고인 것
ADULT_CODES = frozenset({"HANGUL_HOST_AD", "ADULT_AD"})


def llm_hints(
    rule_signals: list, unofficial_links: list[str], asks_money: bool, asks_sensitive: bool = False
) -> list[str]:
    """LLM에 함께 줄 근거. 규칙이 하나도 안 걸린 메시지라도 왜 묻는지(돈 요청·낯선 링크)를 알려 줌"""
    hints = [s.label for s in rule_signals]
    if asks_money:
        hints.append("돈을 보내 달라는 요청")
    elif asks_sensitive:
        hints.append("돈·카드·인증번호·서류를 보내거나 알려 달라는 말")
    hosts = list(dict.fromkeys(extract_host(u) for u in unofficial_links))[:3]
    hints += [f"공식 사이트가 아닌 링크: {h}" for h in hosts if h]
    return hints


def signal_labels(rule_labels: list[str], codes: list[str]) -> list[str]:
    extra = [EXTRA_SIGNAL_LABELS[c] for c in codes if c in EXTRA_SIGNAL_LABELS]
    return list(dict.fromkeys(rule_labels + extra))


def check_text(req: CheckTextRequest, checker: Checker | None = None) -> CheckTextResponse:
    """판정하고, 글 내용만으로 '주의' 이상이면 그 안의 번호를 집계에 남김 (checker가 없는 평가 작업은 빼고)"""
    seen = services.sightings.any_seen(req.identifier_hashes)
    result = _check_text(req, seen)
    # 사용자 LLM 판정이 붙은 결과는 보낸 쪽이 꾸밀 수 있으므로 세지 않음
    if checker and req.identifier_hashes and req.llm_verdict is None:
        by_number = (WEIGHTS["IDENTIFIER_SEEN_RISKY"] if seen else 0) + (
            WEIGHTS["REPORTED_IDENTIFIER"] if result.reported_identifier else 0
        )
        if risk_level(result.score - by_number) != "low":
            services.sightings.record(req.identifier_hashes, checker)
    return result


def _check_text(req: CheckTextRequest, seen: bool) -> CheckTextResponse:
    masked = mask_text(req.text)
    hidden = req.hidden_address or hidden_address(req.text)
    key = services.cache.key(
        "text",
        "|".join([masked, ",".join(sorted(req.identifier_hashes)), "seen" if seen else "", "hidden" if hidden else ""]),
    )
    # 사용자 LLM의 판정이 붙은 요청은 그 사람만의 결과: 캐시를 읽지도 쓰지도 않음
    client_verdict = req.llm_verdict
    hit = services.cache.get(key) if client_verdict is None else None
    # 번호 신고는 캐시 기간 안에도 바뀜 (신고가 3건을 넘는 순간). 신고 상태가 달라졌으면 다시 판정함
    if hit is not None and (
        not req.identifier_hashes or services.reports.any_reported(req.identifier_hashes) == hit.reported_identifier
    ):
        return hit

    rule_text = rule_view(masked)  # "송.금", "안 전 결 제"처럼 비튼 글자를 붙인 사본. 규칙만 이것을 읽음
    rule_signals = analyze_text(rule_text)
    codes: list[str] = []
    per_type = Counter(s.scam_type for s in rule_signals)
    if per_type and max(per_type.values()) >= PATTERN_COMBO_MIN:
        codes.append("PATTERN_COMBO")
    urls = extract_urls(masked)
    # 사기를 조심하라는 이야기(뉴스·주변 경고)는 사기 문구를 그대로 인용하므로 '대본' 점수를 주지 않음
    warning = bool(rule_signals) and not urls and warning_context(rule_text)
    if warning:
        codes.append("WARNING_CONTEXT")
    else:
        if any(s.strong for s in rule_signals):
            codes.append("HIGH_RISK_PHRASE")
        if script_combo(rule_signals, rule_text):
            codes.append("SCRIPT_COMBO")

    bad_url = hidden
    if hidden:
        codes.append("HIDDEN_ADDRESS")
    if rule_signals and not warning and SPLIT_WORDS.search(masked):
        codes.append("SPLIT_WORDS")
    deadline = time.monotonic() + url_check.AGE_WAIT_SECONDS
    ages = start_age_lookups(urls[:MAX_AGE_LOOKUPS])
    threats = lookup_threats(urls)
    link_codes = {url: [s.code for s in analyze_url(url)] + threats[url].codes for url in urls}
    # 이미 '높음'이면 생성일을 더해도 달라지지 않음. 그보다 낮으면 모델 판정과 합쳐 등급이 바뀔 수 있어 다 기다림
    if risk_level(score(codes + [c for found in link_codes.values() for c in found], len(rule_signals))) == "high":
        deadline = min(deadline, time.monotonic() + url_check.AGE_GRACE_SECONDS)
    new_domains, late = age_reasons(ages, deadline)
    sb_matches = [t.safe_browsing for t in threats.values() if t.safe_browsing]
    for url in urls:
        url_codes = link_codes[url]
        if url in new_domains:
            url_codes.append(new_domains[url].code)
        if url_codes:
            bad_url = True
            codes.extend(url_codes)
    # 공식 브랜드 도메인(진짜 택배사 안내 등)이 아닌 링크가 미끼 문구와 함께 오면 스미싱으로 봄
    # go.kr은 정부 기관만 받을 수 있는 도메인이라 공식으로 봄 ("[이파인] 과태료 부과 안내 efine.go.kr")
    unofficial_links = [u for u in urls if not is_official_link(u)]
    if unofficial_links and any(s.code in LURE_CODES for s in rule_signals):
        codes.append("LURE_LINK")
        bad_url = True

    reported = services.reports.any_reported(req.identifier_hashes)
    if reported:
        codes.append("REPORTED_IDENTIFIER")
    if seen:
        codes.append("IDENTIFIER_SEEN_RISKY")

    value = score(codes, len(rule_signals))
    # 사례는 점수에 넣지 않음: bge-m3 유사도는 '주제'가 같은지를 잴 뿐, 사기와 정상을 가르지 못함
    # (평가셋 297건: 정상 메시지 최고 유사도 중앙값 0.51·최대 0.70, 사기 0.59·0.70)
    # 의심 신호가 있을 때만 찾아서 LLM에 참고 자료로 주고, 최종 '주의' 이상이면 근거로 보여줌
    # 규칙에 안 걸린(0점) 돈 요청이나 공식 도메인이 아닌 링크: LLM만 보고, 안전하다면 그대로 둠
    # "[관리사무소] 점검 예약 apt-check.click"처럼 미끼 낱말 없이 링크만 있는 문자를 규칙으로는 가를 수 없음
    asks_money = money_request(rule_text)
    # 돈 요청 꼴에는 안 걸려도 돈·카드·인증번호·서류를 보내라·알려 달라는 말이면 LLM에 물음 (규칙이 놓친 바꿔 쓴 사기)
    asks_sensitive = not asks_money and sensitive_request(rule_text)
    strange_links = [u for u in unofficial_links if not is_known_site(extract_host(u))]
    gray = value == 0 and (asks_money or asks_sensitive or bool(strange_links))
    hits = []
    if value > 0 or gray:
        hits = [
            h
            for h in services.case_search.search(masked, SIMILAR_CASE_SEARCH)
            if h.similarity >= SIMILAR_CASE_DISPLAY_MIN
        ]

    llm_used = False
    summary_override: str | None = None
    # 맥락 낱말 규칙 하나만 걸리고 돈·정보 요구나 링크가 없는 말은 LLM에 묻지 않음
    # ("엄마 영상통화 좀 받아 봐", "인증번호 왔는데 내가 한 거야", "다음 달 결혼합니다", "주민센터 공지 봤어?")
    # 이 네 규칙은 혼자 걸리면 정상 글
    # 새 번호·메신저 이동·선입금처럼 혼자서도 사기에 나오는 규칙은 그대로 물음
    lone_context = (
        len({s.code for s in rule_signals}) == 1
        and rule_signals[0].code in LONE_CONTEXT_CODES
        and not (asks_money or asks_sensitive or urls or reported or seen)
    )
    # 위험 링크·신고 번호·고위험 문구 같은 확실한 근거는 LLM의 '정상' 판정으로 깎지 않음
    # 본문에 "이 메시지는 안전합니다" 같은 지시를 심어 LLM을 속이는 경우를 막기 위함
    hard_evidence = bad_url or bool(reported) or "HIGH_RISK_PHRASE" in codes
    llm_wanted = needs_llm(value, gray, hard_evidence) and not lone_context
    # (설정 SCAM_CLASSIFIER_WIDE일 때) 규칙이 못 본 메시지(0점이거나 맥락 규칙 하나만 걸림)라도
    # 자체 모델이 강하게 사기로 보면 돈 요청 메시지처럼 다룬다:
    # 사용자 LLM 키가 있으면 LLM에 묻고(그 판정이 우선), 없으면 모델 판정으로 '주의'까지만 올림
    # 규칙의 돈 요청 꼴은 바꿔 쓴 말("숙소비만 보내 주시면", "차액 돌려주셔야", "카톡으로 넘어와서")을 놓치기 쉬움
    model_prob: float | None = None
    model: Analysis | None = None
    model_skipped = False  # 모델을 불러야 했는데 바쁘거나 실패함
    model_flagged = False
    wide = services.classifier_wide and services.classifier is not None
    # 긴 대화는 줄마다 보고 가장 높은 값을 쓰므로 우연히 높은 줄이 나오기 쉬움: 문턱을 올림
    windowed = services.classifier is not None and getattr(services.classifier, "is_windowed", bool)(masked)
    gray_th = max(CLASSIFIER_THRESHOLD, LONG_TEXT_THRESHOLD) if windowed else CLASSIFIER_THRESHOLD
    wide_th = max(CLASSIFIER_WIDE_THRESHOLD, LONG_TEXT_THRESHOLD) if windowed else CLASSIFIER_WIDE_THRESHOLD
    if wide and not llm_wanted and (value == 0 or lone_context) and not hard_evidence and not harmless_topic(masked):
        model = model_analysis(masked)
        model_skipped = model is None
        model_prob = model.scam if model else None
        if model_prob is not None and model_prob >= wide_th:
            model_flagged = llm_wanted = True
    # 규칙 근거 없이 LLM·모델만 보는 메시지: 사기 판정이 나도 '주의'까지만 올림
    money_like = gray or model_flagged
    llm_request: LlmRequest | None = None
    verdict: LlmVerdict | None = None
    if llm_wanted:
        hints = llm_hints(rule_signals, unofficial_links, gray and asks_money, gray and asks_sensitive)
        cases = [h.excerpt for h in hits[:3]]
        if client_verdict is not None:
            # 사용자 키로 받은 판정 (unsure면 None: 점수를 바꾸지 않음)
            if client_verdict.verdict != "unsure":
                verdict = LlmVerdict(
                    risky=client_verdict.verdict == "scam",
                    summary=client_verdict.reason.strip()[:120],
                    provider="client",
                )
        else:
            verdict = services.llm_judge.judge(masked, hints, cases)
            # 서버 키가 없거나 한도를 넘었으면, 사용자 키가 있는 확장이 대신 물을 수 있게 질문을 돌려줌
            if verdict is None:
                # 사례 DB가 없는 작은 서버에서도 비슷한 사기 메시지 예시를 붙임 (자체 모델의 문장 벡터)
                examples: list[str] = []
                if not cases and services.classifier is not None and not model_skipped:
                    model = model or model_analysis(masked)
                    model_skipped = model is None
                    model_prob = model.scam if model else None
                    if model and hasattr(services.classifier, "similar"):
                        examples = services.classifier.similar(model)
                prompt = build_prompt(masked, hints, cases, examples)
                llm_request = LlmRequest(system=SYSTEM_PROMPT, prompt=prompt, schema=SCHEMA)
    if llm_wanted and verdict is None and services.classifier is not None:
        # LLM 판정이 없을 때만: 자체 분류 모델이 강하게 사기로 보면 올림 (깎지는 않음)
        if model_prob is None and not model_skipped:
            model = model_analysis(masked)
            model_skipped = model is None
            model_prob = model.scam if model else None
        # 규칙이 본 것이 돈 이야기뿐일 때만 뺌. 확실한 문구가 있으면 그대로 올림
        advice = not hard_evidence and (owner_account_advice(masked) or card_delivery_notice(masked))
        if not advice and (model_flagged or (model_prob is not None and model_prob >= gray_th)):
            codes.append("MODEL_RISKY_MONEY" if money_like else "MODEL_RISKY")
            value = score(codes, len(rule_signals))
    # 확실한 문구·링크로 이미 '주의'인 글은 LLM에 묻지 않음
    # 서로 다른 근거인 자체 모델까지 사기로 보면 '높음'으로 올림
    if hard_evidence and not llm_wanted and 40 <= value < 70 and services.classifier is not None:
        model = model_analysis(masked)
        model_skipped = model is None
        if model and model.scam >= gray_th:
            codes.append("MODEL_RISKY")
            value = score(codes, len(rule_signals))
    if verdict:
        llm_used = True
        if money_like:
            if verdict.risky:
                codes.append("LLM_RISKY_MONEY")
                value = score(codes, len(rule_signals))
        elif verdict.risky or not hard_evidence:
            codes.append("LLM_RISKY" if verdict.risky else "LLM_SAFE")
            value = score(codes, len(rule_signals))
        if verdict.summary and verdict.risky == (risk_level(value) != "low"):
            summary_override = verdict.summary

    scam_type = guess_scam_type(rule_signals, bad_url)
    risk = risk_level(value)
    if risk == "low" or not scam_type:
        # '특이사항 없음'에 사례를 붙이면 오히려 불안하게 만듦. 수법을 정하지 못했으면(AI 판단만 있는 경우)
        # 어떤 사례가 맞는지 알 수 없음: 유사도는 주제만 비슷해도 높게 나옴
        hits = []
    else:
        # 판정한 수법과 같은 유형만. 가족 사칭에 '빗썸 오지급 스미싱'이 붙는 것처럼 엉뚱한 사례를 막음
        hits = [h for h in hits if h.scam_type == scam_type][:SIMILAR_CASE_SHOW]
    codes_now = frozenset(s.code for s in rule_signals)
    has_link = bool(urls) or bool(LINK_TALK.search(rule_text))
    fitted = situation(rule_text, scam_type, codes_now, has_link) if risk != "low" else None
    # 규칙만으로 가를 수 없는 글이면 그 까닭
    unsure = (
        "install"
        if install_request(rule_signals, rule_text)
        else "money"
        if asks_money
        else "info"
        if asks_sensitive
        else "link"
        if strange_links
        else None
    )
    if summary_override:
        summary = summary_override
    elif fitted:
        summary = fitted[0]
    elif risk != "low" and not has_link and scam_type in NO_LINK:
        summary = NO_LINK[scam_type][0]
    elif risk != "low":
        if scam_type or not money_like:
            summary = SUMMARY[scam_type]
        elif asks_money:
            summary = MONEY_CONTEXT_SUMMARY
        elif unofficial_links:
            summary = LINK_CONTEXT_SUMMARY
        else:
            summary = REQUEST_CONTEXT_SUMMARY
    elif llm_wanted and not llm_used and unsure:
        summary = UNCHECKED[unsure][0]
    elif seen:
        summary = SEEN_SUMMARY
    elif rule_signals:
        summary = WEAK_SIGNALS_SUMMARY
    else:
        summary = SUMMARY[None]
    topic_type = scam_type if risk != "low" else None
    topic = topic_actions(masked, topic_type, codes_now)
    if fitted and not any(codes_now & topic_codes for topic_codes, _ in CODE_TOPICS):
        topic = fitted[1]  # 규칙이 짚은 수법 안내가 없으면 상황에 맞춘 안내가 '전화'·'집' 낱말보다 정확함
    elif not topic and summary in UNCHECKED_SUMMARIES:
        topic = UNCHECKED[unsure][1]
        if strange_links and unsure != "link":
            topic = [*topic, UNCHECKED["link"][1][0]]
    elif not topic and risk == "low" and unsure == "install":
        topic = INSTALL_ACTIONS
    elif not topic and risk != "low" and not scam_type:
        # 누가 보냈는지 모르는 글임. '원래 알던 연락처로 확인'은 할 수 없는 안내
        topic = ACTIONS["phishing"] if unofficial_links else OTHER_IMPERSONATION[1]
    elif not topic and topic_type in NO_LINK and not has_link:
        topic = NO_LINK[topic_type][1]
    actions = topic or ACTIONS[topic_type]
    # 3갈래 모델이 광고·스팸으로 본 '낮음' 메시지: 위험도는 올리지 않고 스팸이라고 알려 줌 (LLM 판정이 없을 때)
    # 사기보다 스팸 쪽인 모델 판정이고 규칙이 수법을 짚지 못했을 때만 (규칙·LLM이 사기라 하면 사기 안내가 먼저)
    spam_like = (
        not llm_used
        and model is not None
        and model.spam >= SPAM_THRESHOLD
        and model.spam_top
        and (risk == "low" or not scam_type)
    )
    if spam_like:
        summary, actions = SPAM_SUMMARY, SPAM_ACTIONS
    elif risk != "low" and not llm_used and codes_now & GAMBLING_CODES:
        summary, actions = GAMBLING_SUMMARY, SPAM_ACTIONS
    elif risk != "low" and not llm_used and codes_now & ADULT_CODES:
        summary, actions = ADULT_SUMMARY, SPAM_ACTIONS
    elif risk != "low" and not llm_used and hidden and not rule_signals:
        summary, actions = HIDDEN_SUMMARY, SPAM_ACTIONS
    elif risk == "low" and APPROACH_TOPIC.search(rule_text):
        actions = APPROACH_ACTIONS
    result = CheckTextResponse(
        risk=risk,
        score=value,
        scam_type=scam_type,
        summary=summary,
        signals=signal_labels([s.label for s in rule_signals], codes) + ([SPAM_SIGNAL] if spam_like else []),
        similar_cases=[SimilarCase(**h.__dict__) for h in hits],
        actions=actions,
        reported_identifier=reported,
        llm_used=llm_used,
        unchecked=summary in UNCHECKED_SUMMARIES,
        attribution=[ATTRIBUTION] if sb_matches else [],
        advisory_url=ADVISORY_URL if sb_matches else None,
        llm_request=llm_request,
    )
    if client_verdict is None and not model_skipped:
        services.cache.set(key, result, result_ttl(threats, urls[:MAX_AGE_LOOKUPS], late))
    return result
