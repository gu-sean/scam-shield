"""규칙 표의 이름이 서로 맞는지 봄

조합(SCRIPT_PAIRS)이나 돈 요구 목록이 없는 이름을 가리키면 오류 없이 영영 걸리지 않음
이름이 어긋나면 여기서 실패함
"""

import time
from collections import Counter
from pathlib import Path

import pytest

from app.detection import combos, context, rules, scoring, text_rules


def _eval_files() -> list[Path]:
    """규칙이 걸리는지 볼 평가 파일. LLM용과 주소 묶음은 뺌"""
    root = Path(__file__).parents[1] / "eval"
    return [*root.glob("*.tsv"), *(root / "holdout").glob("*.tsv")]


def test_rule_codes_are_unique_and_distinct_from_helpers():
    codes = [r.code for r in rules.RULES]
    assert [c for c, n in Counter(codes).items() if n > 1] == []
    assert set(codes) & set(combos._HELPERS) == set()


def test_pairs_and_money_helpers_name_existing_codes():
    known = {r.code for r in rules.RULES} | set(combos._HELPERS)
    for left, right in combos.SCRIPT_PAIRS:
        assert left and right
        assert (left | right) <= known, (left | right) - known
    assert set(combos.MONEY_REQUEST_HELPERS) <= set(combos._HELPERS)


def test_every_helper_is_used_by_a_pair_or_the_money_gate():
    used = set().union(*(a | b for a, b in combos.SCRIPT_PAIRS)) | set(combos.MONEY_REQUEST_HELPERS)
    assert set(combos._HELPERS) - used == set()


def test_rules_have_labels_and_known_scam_types():
    for r in rules.RULES:
        assert r.label.strip(), r.code
        assert r.scam_type in {"phishing", "impersonation", "secondhand"}, r.code


def test_lure_codes_are_rule_codes():
    assert set(combos.LURE_CODES) <= {r.code for r in rules.RULES}


def test_domain_signal_codes_have_weights():
    for code in ("TYPOSQUAT", "BRAND_IN_DOMAIN", "IP_HOST", "IP_LIKE_HOST", "GOV_LOOKALIKE"):
        assert code in scoring.WEIGHTS, code


def test_domain_signal_codes_have_user_labels():
    from app.checks.text import EXTRA_SIGNAL_LABELS

    for code in ("TYPOSQUAT", "BRAND_IN_DOMAIN", "IP_HOST", "IP_LIKE_HOST", "GOV_LOOKALIKE", "LURE_LINK"):
        assert EXTRA_SIGNAL_LABELS.get(code), code


@pytest.mark.parametrize(
    "text",
    [
        ("전화 라고 하면서 " * 300)[:2000],
        ("팀장님 먼저 " * 400)[:2000],
        "a " * 1000,
        "1" * 2000,
        "a." * 1000,
        "ㅋ" * 2000,
        "💰" * 1000,
        "돈 " * 1000,
        ("엄마 폰 고장 났어 계좌로 보내줘 " * 200)[:2000],
        # 넓힌 규칙·LLM 관문의 낱말 (QR, 입금 증빙, 판매자 링크, 계정 비번, 회비 계좌)
        ("qr " * 700)[:2000],
        ("완료 화면 먼저 " * 300)[:2000],
        ("판매자 링크 " * 400)[:2000],
        ("정산 받으시려면 " * 300)[:2000],
        ("계정 아이디 비번 " * 300)[:2000],
        ("회비 계좌 " * 400)[:2000],
    ],
)
def test_rules_stay_fast_on_long_adversarial_text(text):
    # 서버는 2,000자까지만 받음. 정규식이 거꾸로 되짚기(backtracking)로 폭주하면 이 시간이 크게 는다(지금 10ms 안팎)

    from app.detection.combos import money_request, sensitive_request
    from app.detection.text_rules import analyze_text, extract_urls

    start = time.perf_counter()
    analyze_text(text)
    sensitive_request(text)
    money_request(text)
    extract_urls(text)
    assert time.perf_counter() - start < 1.0


@pytest.mark.parametrize(
    ("code", "text"),
    [
        # 평가 파일에서 한 번도 걸리지 않던 규칙: 예문으로라도 살아 있는지 봄
        ("PHOTO_LURE", "이 사진에 아는 사람 있어? 확인해 봐"),
        ("ADVANCE_FEE", "달러가 든 상자를 보낼 테니 보관만 해 주세요"),
        ("CUSTOMS_FEE", "선물이 세관에 걸렸는데 관세 때문에 200만원을 입금해야 해"),
        ("ORDER_PAID_CALL", "주문하신 노트북이 결제 완료되었습니다 본인 주문이 아니면 고객센터로 문의하세요"),
    ],
)
def test_rules_unseen_in_eval_still_fire(code, text):
    assert code in {s.code for s in text_rules.analyze_text(context.rule_view(text))}


@pytest.mark.parametrize(
    ("helper", "text"),
    [
        ("SECRET_FUNDS", "이건 비밀 자금이라 내가 직접 보낼 수가 없어"),
        ("CONSULT_ASK", "상품권 지급 대상자로 선정되셨습니다 상담이 필요합니다"),
    ],
)
def test_helpers_unseen_in_eval_still_match(helper, text):
    assert combos._HELPERS[helper].search(context.rule_view(text))


def test_reward_bait_with_consult_ask_is_a_script_combo():
    text = "상품권 지급 대상자로 선정되셨습니다 상담이 필요합니다"
    signals = text_rules.analyze_text(text)
    assert "REWARD_BAIT" in {s.code for s in signals}
    assert combos.script_combo(signals, text)


def test_every_rule_fires_on_eval_or_has_an_example():
    """새 규칙은 평가 파일의 어떤 메시지에 걸리거나, 위 예문 목록에 있어야 함
    아무도 부르지 않는 규칙은 깨져도 모름"""
    from pathlib import Path

    from app.detection.masking import mask_text

    fired: set[str] = set()
    root = Path(__file__).parents[1]
    for path in (*_eval_files(), root / "ml" / "fresh_test4.tsv"):
        for line in path.read_text(encoding="utf-8").splitlines():
            if "\t" in line and not line.startswith("#"):
                text = mask_text(line.split("\t", 1)[1].replace("\\n", "\n"))  # 서버처럼 번호를 가린 뒤 봄
                fired |= {s.code for s in text_rules.analyze_text(context.rule_view(text))}
    with_example = {
        "PHOTO_LURE",
        "ADVANCE_FEE",
        "CUSTOMS_FEE",
        "ORDER_PAID_CALL",
        "PRE_IPO_SALE",
        "COIN_COMPENSATION",
        "STOCK_TIP_ROOM",
        "FRIEND_CODE_ASK",
        "GOODS_BEFORE_PAY",
        "TICKET_ON_THE_DAY",
        "RELIEF_LOAN_AD",
        "SECRET_THREAT",
        "GAMBLING_HANGUL_HOST",
        "REVIEW_THREAT",
        "ENGLISH_ACCOUNT_LINK",
        "GAMBLING_SLANG",
        "HANGUL_HOST_AD",
        "EXCHANGE_SECURITY_LINK",
        "ADULT_AD",
    }
    with_example |= {  # tests/test_spam_ads.py
        "FOREIGN_MALL_APPROVAL", "NOTICE_VIEW_LINK", "PARCEL_ADDRESS_LURE", "LOAN_CHAT_ID", "PRIZE_CHAT_ID",
        "GAMBLING_CONTACT", "GAMBLING_ACCOUNT_BAIT", "CASH_TO_OFFICIAL", "MAIL_TO_INVESTIGATOR",
        "GIG_CHAT_ID", "GOODS_TO_INVESTIGATOR", "MEET_DEPOSIT",
    }  # fmt: skip
    assert {r.code for r in rules.RULES} - fired - with_example == set()


def test_every_script_pair_fires_on_eval_or_has_an_example():
    """조합(+30점)도 규칙처럼, 평가 파일의 메시지에 걸리거나 따로 예문 테스트가 있어야 함"""

    fired: set[int] = set()
    for path in _eval_files():
        for line in path.read_text(encoding="utf-8").splitlines():
            if "\t" not in line or line.startswith("#"):
                continue
            text = context.rule_view(line.split("\t", 1)[1])
            found = {s.code for s in text_rules.analyze_text(text)} | {
                c for c, p in combos._HELPERS.items() if p.search(text)
            }
            fired |= {i for i, (who, ask) in enumerate(combos.SCRIPT_PAIRS) if found & who and found & ask}
    with_example = {(frozenset({"REWARD_BAIT"}), frozenset({"CONSULT_ASK"}))}  # test_reward_bait_with_consult_ask_…
    missing = [pair for i, pair in enumerate(combos.SCRIPT_PAIRS) if i not in fired and pair not in with_example]
    assert missing == []


def test_one_very_long_link_is_checked_quickly(client):
    """1만 자가 넘는 라벨과 브랜드 키워드의 편집 거리를 일일이 재면 2초 넘게 걸림"""
    start = time.perf_counter()
    client.post("/v1/check/text", json={"text": "https://" + "a" * 19_000})
    assert time.perf_counter() - start < 1.0


def _docs_text() -> str:
    """README와 docs/*.md를 합친 글. 규칙·브랜드 수를 적은 곳이 문서 어디에 있어도 같이 확인함"""
    root = Path(__file__).parents[2]
    files = [root / "README.md", *sorted((root / "docs").glob("*.md"))]
    return "\n".join(f.read_text(encoding="utf-8") for f in files)


def test_readme_rule_counts_match_code():
    """docs/development.md 점수표의 '규칙 N개 중 M개'(강한 규칙)는 규칙을 더할 때마다 같이 고침"""
    import re

    m = re.search(r"규칙 (\d+)개 중 (\d+)개", _docs_text())
    assert m, "문서에 '규칙 N개 중 M개'가 없습니다"
    assert (int(m.group(1)), int(m.group(2))) == (len(rules.RULES), sum(r.strong for r in rules.RULES))


def test_readme_brand_and_shortener_counts_match_code():
    import re

    from app.detection.brands import BRANDS
    from app.detection.domain import PUBLIC_SHORTENERS

    readme = _docs_text()
    assert {int(n) for n in re.findall(r"보호 브랜드 (\d+)곳", readme)} == {len(BRANDS)}
    assert {int(n) for n in re.findall(r"단축 주소\((\d+)곳\)", readme)} == {len(PUBLIC_SHORTENERS)}


def test_split_new_tactic_gate_matches_the_combined_pattern():
    # 속도 때문에 갈래별로 나눠 검사함. 나눈 결과가 원래 하나로 묶은 정규식과 같아야 함
    assert len(combos._NEW_TACTIC_PARTS) > 50
    for path in _eval_files():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.startswith("#") or "\t" not in line:
                continue
            view = context.rule_view(line.split("\t", 1)[1])
            assert combos.new_tactic_ask(view) == bool(combos._NEW_TACTIC_ASK.search(view)), line


def test_new_tactic_gate_is_fast_on_long_input():
    import time

    text = context.rule_view(("계좌 " * 7000)[:20000])
    start = time.perf_counter()
    combos.new_tactic_ask(text)
    assert time.perf_counter() - start < 0.1


def test_no_regex_lost_its_backslash():
    # 영어 복수형 "(profit|return)s?"처럼 영문 갈래 뒤의 s?는 정상으로 봄
    # 셸(sed)로 패턴을 고치다 역슬래시가 빠지면 "\s?"가 "s?"로, "[^\n]"이 "[^n]"으로 바뀌어도
    # 정규식은 여전히 컴파일되고 대부분 맞아서 다른 테스트로는 안 잡힘
    import re

    lost = re.compile(r"(?<![\\a-zA-Z])(?<![a-zA-Z]\))[sdbwn]\?|(?<![\\a-zA-Z])[sdw]\{|\[\^n\]")
    patterns = [(r.code, r.pattern.pattern) for r in rules.RULES]
    patterns += [("_NEW_TACTIC_ASK", p.pattern) for p in combos._NEW_TACTIC_PARTS]
    patterns += [
        (name, v.pattern)
        for m in (text_rules, combos, context, rules.base)
        for name, v in vars(m).items()
        if isinstance(v, re.Pattern)
    ]
    found = [(name, p[max(0, m.start() - 15) : m.end() + 10]) for name, p in patterns for m in lost.finditer(p)]
    assert not found, found
