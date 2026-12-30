"""파일 검사. 파일 본문과 이름은 받지 않음: 확장이 브라우저 안에서 본 특징(코드)과 SHA-256만 받음"""

from app import services
from app.detection.scoring import risk_level, score
from app.schemas import CheckFileRequest, CheckFileResponse, Reason

# 확장이 보내는 신호 (extension/lib/file.ts). 여기 없는 코드는 무시함
FILE_SIGNALS = {
    "DISGUISED_NAME": "문서나 사진처럼 보이게 이름을 꾸민 실행 파일입니다",
    "HIDDEN_NAME": "글자 방향을 뒤집는 문자로 진짜 확장자를 숨겼습니다",
    "TYPE_MISMATCH": "이름은 문서나 사진이지만 실제로는 실행되는 파일입니다",
    "APK_FILE": "앱 마켓을 거치지 않은 안드로이드 앱 설치 파일입니다",
    "APK_READS_SMS": "설치하면 문자(인증번호)를 읽거나 보낼 수 있는 앱입니다",
    "APK_ACCESSIBILITY": "설치하면 화면을 보고 대신 누를 수 있는 앱입니다 (접근성 권한)",
    "APK_DEVICE_ADMIN": "설치하면 지우기 어렵게 만들 수 있는 앱입니다 (기기 관리자)",
    "APK_CALL_CONTROL": "전화를 가로채거나 통화 기록을 바꿀 수 있는 앱입니다",
    "APK_INSTALLS_APPS": "다른 앱을 더 설치할 수 있는 앱입니다",
    "APK_OVERLAY": "다른 앱 위에 가짜 화면을 띄울 수 있는 앱입니다",
    "APK_UNREADABLE": "앱 정보를 읽지 못했습니다. 검사를 피하려고 일부러 망가뜨린 파일일 수 있습니다",
    "SCRIPT_FILE": "열면 바로 명령이 실행되는 파일입니다",
    "EXE_FILE": "컴퓨터에서 실행되는 프로그램입니다",
    "ARCHIVE_APK": "압축 파일 안에 앱 설치 파일이 들어 있습니다",
    "ARCHIVE_RUNNABLE": "압축 파일 안에 실행되는 파일이 들어 있습니다",
    "ENCRYPTED_ARCHIVE": "암호를 걸어 백신이 안을 볼 수 없게 한 압축 파일입니다",
    "ARCHIVE_UNSEEN": "이 압축 파일은 안에 무엇이 있는지 확인하지 못했습니다",
    "OFFICE_MACRO": "열 때 명령을 실행할 수 있는 매크로가 들어 있는 문서입니다",
    "OFFICE_REMOTE": "열 때 인터넷에서 다른 문서를 몰래 불러오는 문서입니다",
    "PDF_ACTION": "열 때 명령을 실행할 수 있는 PDF입니다",
    "HTML_LOGIN": "비밀번호 입력칸이 있는 웹 문서입니다. 파일로 온 로그인 화면은 가짜일 때가 많습니다",
    "HTML_HIDDEN": "열기 전에는 볼 수 없게 내용을 숨긴 웹 문서입니다",
}

# 악성코드가 될 수 있는 형식만 외부(MalwareBazaar)에 해시를 물음. 사진 같은 개인 파일의 해시는 내보내지 않음
LOOKUP_KINDS = {"apk", "exe", "script", "archive", "office", "pdf"}

MALWARE_SUMMARY = "이미 알려진 악성 파일입니다. 열거나 설치하지 마세요"
APK_SUMMARY = "앱 마켓을 거치지 않은 설치 파일입니다. 문자·메신저로 받았다면 설치하지 마세요"
RISKY_SUMMARY = "위험한 파일에서 자주 보이는 특징이 있습니다. 보낸 사람에게 확인하기 전에는 열지 마세요"
WEAK_SUMMARY = "악성이라고 볼 근거는 부족하지만, 열면 실행될 수 있는 파일입니다. 누가 왜 보냈는지 먼저 확인하세요"
UNSEEN_SUMMARY = "압축 파일 안을 볼 수 없어 확인하지 못했습니다. 누가 왜 보냈는지 먼저 확인하세요"
WEB_SUMMARY = "가짜 로그인 화면으로 비밀번호를 빼내는 파일과 비슷합니다. 비밀번호를 입력하지 마세요"
CLEAN_SUMMARY = "위험한 특징을 찾지 못했습니다. 새 악성 파일은 놓칠 수 있으니, 모르는 사람이 보냈다면 열지 마세요"

APK_ACTIONS = [
    "설치하지 말고 지우세요. 진짜 앱은 Play 스토어·원스토어 같은 앱 마켓에서 받습니다",
    "이미 설치했다면 비행기 모드로 바꾸고 앱을 지운 뒤, 118(인터넷진흥원)이나 휴대폰 서비스센터에서 점검받으세요",
    "은행 앱을 쓰는 휴대폰이라면 다른 전화기로 은행에 연락해 계좌 지급정지를 요청하세요",
]
RUN_ACTIONS = [
    "열지 말고 지우세요. 보낸 사람에게 전화로 직접 보낸 것이 맞는지 확인하세요",
    "이미 열었다면 인터넷을 끊고 백신으로 검사한 뒤, 다른 기기에서 주요 비밀번호를 바꾸세요",
]
WEB_ACTIONS = [
    "비밀번호를 입력하지 말고 파일을 지우세요. 로그인은 주소창에 공식 주소를 직접 쳐서 하세요",
    "이미 입력했다면 다른 기기에서 그 비밀번호를 바꾸고, 같은 비밀번호를 쓰는 곳도 모두 바꾸세요",
]
LOW_ACTIONS = ["모르는 사람이 보냈거나 갑자기 온 파일이면, 열기 전에 보낸 사람에게 직접 확인하세요"]


def check_file(req: CheckFileRequest) -> CheckFileResponse:
    sent = set(req.signals)
    reasons = [Reason(code=c, message=m) for c, m in FILE_SIGNALS.items() if c in sent]
    key = services.cache.key("file", "|".join([req.sha256 or "", req.kind, *(r.code for r in reasons)]))
    if req.sha256 and (hit := services.cache.get(key)) is not None:
        return hit

    checked = False
    malware_name: str | None = None
    malicious = False
    if req.sha256 and req.kind in LOOKUP_KINDS and services.malware_bazaar:
        found = services.malware_bazaar.lookup(req.sha256)
        checked, malicious, malware_name = found.checked, found.malicious, found.name
    if malicious:
        label = f" ({malware_name})" if malware_name else ""
        reasons.insert(
            0, Reason(code="MALWARE_HASH", message=f"악성 파일 목록(MalwareBazaar)에 있는 파일입니다{label}")
        )

    value = score([r.code for r in reasons])
    risk = risk_level(value)
    is_app = bool(sent & {"APK_FILE", "ARCHIVE_APK"})
    if malicious:
        summary = MALWARE_SUMMARY
    elif risk == "low":
        summary = UNSEEN_SUMMARY if sent == {"ARCHIVE_UNSEEN"} else WEAK_SUMMARY if reasons else CLEAN_SUMMARY
    elif "HTML_LOGIN" in sent:
        summary = WEB_SUMMARY
    else:
        summary = APK_SUMMARY if is_app else RISKY_SUMMARY
    actions = (
        LOW_ACTIONS
        if risk == "low"
        else APK_ACTIONS
        if is_app
        else WEB_ACTIONS
        if "HTML_LOGIN" in sent and not malicious
        else RUN_ACTIONS
    )
    result = CheckFileResponse(
        risk=risk, score=value, summary=summary, reasons=reasons, actions=actions, hash_checked=checked
    )
    # 조회에 실패한 결과는 두지 않음: 다시 누르면 다시 묻게
    if req.sha256 and (checked or req.kind not in LOOKUP_KINDS):
        services.cache.set(key, result)
    return result
