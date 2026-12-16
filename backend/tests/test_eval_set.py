"""평가셋 회귀 테스트: 규칙을 바꿨을 때 정상 메시지 오탐이 생기거나 재현율이 크게 떨어지면 실패한다.

기준값은 2026-12-06 규칙(유사 사례·LLM 없음) 결과보다 조금 낮게 잡았다. 결과가 좋아지면 함께 올린다.
"""

from pathlib import Path

import pytest

from app.jobs.evaluate import EVAL_FILE, load, metrics, run

HOLDOUT_FILE = Path(EVAL_FILE).with_name("holdout.tsv")
HOLDOUT2_FILE = Path(EVAL_FILE).with_name("holdout2.tsv")
HOLDOUT3_FILE = Path(EVAL_FILE).with_name("holdout3.tsv")

HOLDOUT4_FILE = Path(EVAL_FILE).with_name("holdout4.tsv")  # 사기와 낱말이 겹치는 정상 메시지 위주
HOLDOUT5_FILE = Path(EVAL_FILE).with_name("holdout5.tsv")  # 처음 잰 재현율 63.3%, 규칙 보강 뒤 90.0%
HOLDOUT6_FILE = Path(EVAL_FILE).with_name("holdout6.tsv")  # 돌려 말하는 사기·투자·부업. 처음 11.1%
HOLDOUT7_FILE = Path(EVAL_FILE).with_name("holdout7.tsv")  # 시즌 문자·가짜 송장·결제금 묶임. 처음 53.6%
HOLDOUT8_FILE = Path(EVAL_FILE).with_name("holdout8.tsv")  # 통관·공모주·BEC·전세·영어 로맨스. 처음 21.7%
HOLDOUT9_FILE = Path(EVAL_FILE).with_name("holdout9.tsv")  # 납치·몸캠 협박, 노쇼 대리 구매, QR, 경품. 처음 30.0%
HOLDOUT10_FILE = Path(EVAL_FILE).with_name("holdout10.tsv")  # 숙소·분양·작업 부업·대포통장·전월세. 처음 15.0%
HOLDOUT11_FILE = Path(EVAL_FILE).with_name("holdout11.tsv")  # "송.금", "안 전 결 제" 같은 비튼 글자. 처음 60.0%
HOLDOUT12_FILE = Path(EVAL_FILE).with_name("holdout12.tsv")  # 통째로 붙여 넣은 대화. 처음 95.0% (오탐 5.0%)
HOLDOUT13_FILE = Path(EVAL_FILE).with_name("holdout13.tsv")  # 연말 시즌 수법. 처음 60.0% (오탐 10.0%)
HOLDOUT14_FILE = Path(EVAL_FILE).with_name("holdout14.tsv")  # 사기 낱말을 쓰는 정상 30건. 처음 80.0% (오탐 0%)
HOLDOUT15_FILE = Path(EVAL_FILE).with_name("holdout15.tsv")  # 판매자를 노리는 구매자 쪽 사기. 처음 40.0% (오탐 0%)
HOLDOUT16_FILE = Path(EVAL_FILE).with_name("holdout16.tsv")  # SNS DM 수법. 처음 20.0% (오탐 0%)
HOLDOUT17_FILE = Path(EVAL_FILE).with_name("holdout17.tsv")  # 해외 취업·대리입금·명의 대여. 처음 30.0%
HOLDOUT18_FILE = Path(EVAL_FILE).with_name("holdout18.tsv")  # 받은 메시지를 붙여 넣으며 묻는 말. 처음 100%
HOLDOUT19_FILE = Path(EVAL_FILE).with_name("holdout19.tsv")  # 어르신을 노리는 수법. 처음 60.0%
HOLDOUT20_FILE = Path(EVAL_FILE).with_name("holdout20.tsv")  # 영어·한영 섞인 메시지. 처음 50.0%
HOLDOUT21_FILE = Path(EVAL_FILE).with_name("holdout21.tsv")  # 데이팅·대행·중고차 매입·이사. 처음 40.0%
HOLDOUT22_FILE = Path(EVAL_FILE).with_name("holdout22.tsv")  # 본인이 아니면 연락하라·원격 앱·인증번호. 처음 40.0%
HOLDOUT23_FILE = Path(EVAL_FILE).with_name("holdout23.tsv")  # 피해 회복 2차 사기·재난 성금·채용 사기. 처음 20.0%
HOLDOUT24_FILE = Path(EVAL_FILE).with_name("holdout24.tsv")  # 출금 수수료·합의금·폐업 세일몰·대리 결제. 처음 0.0%
HOLDOUT25_FILE = Path(EVAL_FILE).with_name("holdout25.tsv")  # 15~24번째 수법을 다른 말로. 처음 35.0%
HOLDOUT26_FILE = Path(EVAL_FILE).with_name("holdout26.tsv")  # 짧고 돌려 말하는 말투. 처음 15.0%
HOLDOUT27_FILE = Path(EVAL_FILE).with_name("holdout27.tsv")  # 진짜 기관 안내 꼴과 흉내. 처음 60.0%, 오탐 5%
HOLDOUT28_FILE = Path(EVAL_FILE).with_name("holdout28.tsv")  # 중고거래 채팅. 처음 60.0%
HOLDOUT29_FILE = Path(EVAL_FILE).with_name("holdout29.tsv")  # 티켓·상품권 핀번호·게임 아이템. 처음 26.7%
HOLDOUT30_FILE = Path(EVAL_FILE).with_name("holdout30.tsv")  # 보험·증권·항공·포인트·경품. 처음 40.0%
HOLDOUT31_FILE = Path(EVAL_FILE).with_name("holdout31.tsv")  # 26~30번째 수법을 다른 말로. 처음 40.0%
HOLDOUT32_FILE = Path(EVAL_FILE).with_name("holdout32.tsv")  # 돈 이야기 많은 정상 대화만. 처음 오탐 5%
HOLDOUT33_FILE = Path(EVAL_FILE).with_name("holdout33.tsv")  # 진짜 인증번호·로그인·보안 알림만. 처음 오탐 2.5%
HOLDOUT34_FILE = Path(EVAL_FILE).with_name("holdout34.tsv")  # 진짜 광고 문자만. 처음부터 오탐 0%
HOLDOUT35_FILE = Path(EVAL_FILE).with_name("holdout35.tsv")  # 광고로 꾸민 사기. 처음 50.0%
HOLDOUT36_FILE = Path(EVAL_FILE).with_name("holdout36.tsv")  # 받은 전화를 옮겨 묻는 말. 처음 26.7%
HOLDOUT37_FILE = Path(EVAL_FILE).with_name("holdout37.tsv")  # 36번을 다른 말투로. 처음 26.7%
HOLDOUT38_FILE = Path(EVAL_FILE).with_name("holdout38.tsv")  # 부고·청첩장·과태료 미끼. 처음 80.0%
HOLDOUT39_FILE = Path(EVAL_FILE).with_name("holdout39.tsv")  # 전월세·숙소 계약 사기. 처음 6.7%
HOLDOUT40_FILE = Path(EVAL_FILE).with_name(
    "holdout40.tsv"
)  # 2026년 하반기 신종 수법 (주민센터 사칭·유출 2차 피해·렌탈 대출). 처음 20%
EVERYDAY_FILE = Path(EVAL_FILE).with_name("everyday.tsv")  # 규칙을 넓힐 때 오탐을 본 일상·조언 문장 189건
HOLDOUT41_FILE = Path(EVAL_FILE).with_name("holdout41.tsv")  # 40번 수법을 말만 바꿔 씀. 처음 6.7%, LLM에 넘긴다
HOLDOUT42_FILE = Path(EVAL_FILE).with_name("holdout42.tsv")  # 딥페이크·큐싱·메신저 계정 탈취. 처음 33.3%
HOLDOUT43_FILE = Path(EVAL_FILE).with_name("holdout43.tsv")  # 42번 수법을 말만 바꿔 씀. 처음 16.7%, LLM에 넘긴다
HOLDOUT44_FILE = Path(EVAL_FILE).with_name("holdout44.tsv")  # 중고거래 새 변형. 처음 50%
HOLDOUT45_FILE = Path(EVAL_FILE).with_name("holdout45.tsv")  # 44번 수법을 말만 바꿔 씀. 처음 0%, LLM에 넘긴다
HOLDOUT46_FILE = Path(EVAL_FILE).with_name("holdout46.tsv")  # 이메일 피싱. 처음 25%
HOLDOUT47_FILE = Path(EVAL_FILE).with_name("holdout47.tsv")  # 46번 수법을 말만 바꿔 씀. 처음 10%, LLM에 넘긴다
HOLDOUT48_FILE = Path(EVAL_FILE).with_name("holdout48.tsv")  # 정상 업무·서비스 메일만. 오탐 0%
HOLDOUT49_FILE = Path(EVAL_FILE).with_name("holdout49.tsv")  # 정상 중고거래 채팅만. 오탐 0%
HOLDOUT50_FILE = Path(EVAL_FILE).with_name("holdout50.tsv")  # 정상 가족·지인 메신저 대화만. 오탐 0%
HOLDOUT51_FILE = Path(EVAL_FILE).with_name("holdout51.tsv")  # 로맨스·투자·부업 사기. 처음 33.3%
HOLDOUT52_FILE = Path(EVAL_FILE).with_name("holdout52.tsv")  # 51번 수법을 말만 바꿔 씀. 처음 9.1%, LLM에 넘긴다
HOLDOUT53_FILE = Path(EVAL_FILE).with_name("holdout53.tsv")  # 정부 지원금·환급금 사칭. 처음 50%
HOLDOUT54_FILE = Path(EVAL_FILE).with_name("holdout54.tsv")  # 53번 수법을 말만 바꿔 씀. 처음 25%, LLM에 넘긴다
HOLDOUT55_FILE = Path(EVAL_FILE).with_name("holdout55.tsv")  # 개인정보 유출 보상·해킹 협박. 처음 12.5%
HOLDOUT56_FILE = Path(EVAL_FILE).with_name("holdout56.tsv")  # 55번 수법을 말만 바꿔 씀. 처음 0%, LLM에 넘긴다
HOLDOUT57_FILE = Path(EVAL_FILE).with_name("holdout57.tsv")  # 의료 사칭. 처음 25%
HOLDOUT58_FILE = Path(EVAL_FILE).with_name("holdout58.tsv")  # 57번 수법을 말만 바꿔 씀. 처음 25%, LLM에 넘긴다
HOLDOUT59_FILE = Path(EVAL_FILE).with_name("holdout59.tsv")  # 반려동물 분양 사기. 처음 42.9%
HOLDOUT60_FILE = Path(EVAL_FILE).with_name("holdout60.tsv")  # 59번 수법을 말만 바꿔 씀. 처음 42.9%
HOLDOUT61_FILE = Path(EVAL_FILE).with_name("holdout61.tsv")  # 차량 관련 사기. 처음 42.9%
HOLDOUT62_FILE = Path(EVAL_FILE).with_name("holdout62.tsv")  # 61번 수법을 말만 바꿔 씀. 처음 14.3%, LLM에 넘긴다
HOLDOUT63_FILE = Path(EVAL_FILE).with_name("holdout63.tsv")  # 교육·자격증 사칭. 처음 14.3%
HOLDOUT64_FILE = Path(EVAL_FILE).with_name("holdout64.tsv")  # 63번 수법을 말만 바꿔 씀. 처음 16.7%, LLM에 넘긴다
HOLDOUT65_FILE = Path(EVAL_FILE).with_name("holdout65.tsv")  # 해외직구·통관·관세 사칭. 처음 66.7%
HOLDOUT66_FILE = Path(EVAL_FILE).with_name("holdout66.tsv")  # 65번 수법을 말만 바꿔 씀. 처음 33.3%
HOLDOUT67_FILE = Path(EVAL_FILE).with_name("holdout67.tsv")  # 통신사·휴대폰 사칭. 처음 83.3%
HOLDOUT68_FILE = Path(EVAL_FILE).with_name("holdout68.tsv")  # 67번 수법을 말만 바꿔 씀. 처음 16.7%, LLM에 넘긴다
HOLDOUT69_FILE = Path(EVAL_FILE).with_name("holdout69.tsv")  # 게임 계정·아이템 거래 사기. 처음 33.3%
HOLDOUT70_FILE = Path(EVAL_FILE).with_name("holdout70.tsv")  # 69번 수법을 말만 바꿔 씀. 처음 0%, LLM에 넘긴다
HOLDOUT71_FILE = Path(EVAL_FILE).with_name("holdout71.tsv")  # 기부·후원 사칭. 처음 16.7%
HOLDOUT72_FILE = Path(EVAL_FILE).with_name("holdout72.tsv")  # 71번 수법을 말만 바꿔 씀. 처음 0%
ADVERSARIAL_SUFFIX_FILE = Path(EVAL_FILE).with_name(
    "adversarial_suffix.tsv"
)  # 끝에 당부·안심 말을 붙인 사기와 옮겨 말하는 경고
HOLDOUT73_FILE = Path(EVAL_FILE).with_name("holdout73.tsv")  # 구독·자동결제 사칭. 처음 33.3%
HOLDOUT74_FILE = Path(EVAL_FILE).with_name("holdout74.tsv")  # 73번 수법을 말만 바꿔 씀. 처음 0%, LLM에 넘긴다
HOLDOUT75_FILE = Path(EVAL_FILE).with_name("holdout75.tsv")  # 학교·학원·학부모 사칭. 처음 33.3%
HOLDOUT76_FILE = Path(EVAL_FILE).with_name("holdout76.tsv")  # 75번 수법을 말만 바꿔 씀. 처음 0%, LLM에 넘긴다
HOLDOUT77_FILE = Path(EVAL_FILE).with_name("holdout77.tsv")  # 기획부동산·경매·로또. 처음 66.7%
HOLDOUT78_FILE = Path(EVAL_FILE).with_name("holdout78.tsv")  # 77번 수법을 말만 바꿔 씀. 처음 0%, LLM에 넘긴다
HOLDOUT79_FILE = Path(EVAL_FILE).with_name("holdout79.tsv")  # 생활 서비스 사칭. 처음 50%
HOLDOUT80_FILE = Path(EVAL_FILE).with_name("holdout80.tsv")  # 79번 수법을 말만 바꿔 씀. 처음 16.7%, LLM에 넘긴다
HOLDOUT81_FILE = Path(EVAL_FILE).with_name("holdout81.tsv")  # 유학·환전·비자 사기. 처음 16.7%
HOLDOUT82_FILE = Path(EVAL_FILE).with_name("holdout82.tsv")  # 81번 수법을 말만 바꿔 씀. 처음 0%, LLM에 넘긴다
HOLDOUT83_FILE = Path(EVAL_FILE).with_name("holdout83.tsv")  # 집 출입·가족 정보 사기. 처음 16.7%
HOLDOUT84_FILE = Path(EVAL_FILE).with_name("holdout84.tsv")  # 83번 수법을 말만 바꿔 씀. 처음 16.7%, LLM에 넘긴다
HOLDOUT85_FILE = Path(EVAL_FILE).with_name("holdout85.tsv")  # 코인 지갑 사기. 처음 50%
HOLDOUT86_FILE = Path(EVAL_FILE).with_name("holdout86.tsv")  # 85번 수법을 말만 바꿔 씀. 처음 0%, LLM에 넘긴다
HOLDOUT87_FILE = Path(EVAL_FILE).with_name("holdout87.tsv")  # 크리에이터·SNS 계정 사기. 처음 66.7%
HOLDOUT88_FILE = Path(EVAL_FILE).with_name("holdout88.tsv")  # 87번 수법을 말만 바꿔 씀. 처음 16.7%, LLM에 넘긴다
HOLDOUT89_FILE = Path(EVAL_FILE).with_name("holdout89.tsv")  # 공공요금·세금 체납 사칭. 처음 16.7%
HOLDOUT90_FILE = Path(EVAL_FILE).with_name("holdout90.tsv")  # 89번 수법을 말만 바꿔 씀. 처음 0%, LLM에 넘긴다
HOLDOUT91_FILE = Path(EVAL_FILE).with_name("holdout91.tsv")  # 차량 리스·할부 승계 사기. 처음 16.7%
HOLDOUT92_FILE = Path(EVAL_FILE).with_name("holdout92.tsv")  # 91번 수법을 말만 바꿔 씀. 처음 0%, LLM에 넘긴다
HOLDOUT93_FILE = Path(EVAL_FILE).with_name("holdout93.tsv")  # 웨딩·상조 사기. 처음 50%
HOLDOUT94_FILE = Path(EVAL_FILE).with_name("holdout94.tsv")  # 93번 수법을 말만 바꿔 씀. 처음 0%, LLM에 넘긴다
HOLDOUT95_FILE = Path(EVAL_FILE).with_name("holdout95.tsv")  # 명품 리셀·무료 샘플 사기. 처음 0%
HOLDOUT96_FILE = Path(EVAL_FILE).with_name("holdout96.tsv")  # 95번 수법을 말만 바꿔 씀. 처음 16.7%, LLM에 넘긴다
HOLDOUT97_FILE = Path(EVAL_FILE).with_name("holdout97.tsv")  # 집 수리·설치 사기. 처음 0%
HOLDOUT98_FILE = Path(EVAL_FILE).with_name("holdout98.tsv")  # 97번 수법을 말만 바꿔 씀. 처음 0%, LLM에 넘긴다
HOLDOUT99_FILE = Path(EVAL_FILE).with_name("holdout99.tsv")  # 설문·공공 사칭. 처음 66.7%
HOLDOUT100_FILE = Path(EVAL_FILE).with_name("holdout100.tsv")  # 99번 수법을 말만 바꿔 씀. 처음 16.7%
HOLDOUT101_FILE = Path(EVAL_FILE).with_name("holdout101.tsv")  # 접촉 사고·운전. 처음 33.3%
HOLDOUT102_FILE = Path(EVAL_FILE).with_name("holdout102.tsv")  # 101번 수법을 말만 바꿔 씀. 처음 0%
HOLDOUT103_FILE = Path(EVAL_FILE).with_name("holdout103.tsv")  # 정상만: 이미 끝난 일을 전하는 말. 오탐 0%
HOLDOUT104_FILE = Path(EVAL_FILE).with_name("holdout104.tsv")  # 산지 직송 먹거리. 처음 16.7%
HOLDOUT105_FILE = Path(EVAL_FILE).with_name("holdout105.tsv")  # 104번 수법을 말만 바꿔 씀. 처음 0%
HOLDOUT106_FILE = Path(EVAL_FILE).with_name("holdout106.tsv")  # 여가·클래스 예약. 처음 0%
HOLDOUT107_FILE = Path(EVAL_FILE).with_name("holdout107.tsv")  # 106번 수법을 말만 바꿔 씀. 처음 16.7%
HOLDOUT108_FILE = Path(EVAL_FILE).with_name("holdout108.tsv")  # 휴대폰 수리·매입·복구. 처음 33.3%
HOLDOUT109_FILE = Path(EVAL_FILE).with_name("holdout109.tsv")  # 108번 수법을 말만 바꿔 씀. 처음 16.7%
HOLDOUT110_FILE = Path(EVAL_FILE).with_name("holdout110.tsv")  # 외국인 주민 대상. 처음 33.3%
HOLDOUT111_FILE = Path(EVAL_FILE).with_name("holdout111.tsv")  # 110번 수법을 말만 바꿔 씀. 처음 16.7%
HOLDOUT112_FILE = Path(EVAL_FILE).with_name("holdout112.tsv")  # 소상공인 사장님 대상. 처음 16.7%
HOLDOUT113_FILE = Path(EVAL_FILE).with_name("holdout113.tsv")  # 112번 수법을 말만 바꿔 씀. 처음 33.3%
HOLDOUT114_FILE = Path(EVAL_FILE).with_name("holdout114.tsv")  # 2026년 소비자경보 갈래. 처음 50%
HOLDOUT115_FILE = Path(EVAL_FILE).with_name("holdout115.tsv")  # 114번 수법을 말만 바꿔 씀. 처음 33.3%
HOLDOUT116_FILE = Path(EVAL_FILE).with_name("holdout116.tsv")  # 팬 활동·굿즈 사기. 처음 33.3%
HOLDOUT117_FILE = Path(EVAL_FILE).with_name("holdout117.tsv")  # 116번 수법을 말만 바꿔 씀. 처음 33.3%
HOLDOUT118_FILE = Path(EVAL_FILE).with_name("holdout118.tsv")  # 간병·요양 사기. 처음 50%
HOLDOUT119_FILE = Path(EVAL_FILE).with_name("holdout119.tsv")  # 118번 수법을 말만 바꿔 씀. 처음 66.7%
HOLDOUT120_FILE = Path(EVAL_FILE).with_name("holdout120.tsv")  # 무속·운세 공포 마케팅. 처음 0%
HOLDOUT121_FILE = Path(EVAL_FILE).with_name("holdout121.tsv")  # 120번 수법을 말만 바꿔 씀. 처음 0%
HOLDOUT122_FILE = Path(EVAL_FILE).with_name("holdout122.tsv")  # 경매·공매 사기. 처음 50%
HOLDOUT123_FILE = Path(EVAL_FILE).with_name("holdout123.tsv")  # 122번 수법을 말만 바꿔 씀. 처음 33.3%
HOLDOUT124_FILE = Path(EVAL_FILE).with_name("holdout124.tsv")  # 실업급여·구직자·병역 사칭. 처음 50%
HOLDOUT125_FILE = Path(EVAL_FILE).with_name("holdout125.tsv")  # 124번 수법을 말만 바꿔 씀. 처음 66.7%
HOLDOUT126_FILE = Path(EVAL_FILE).with_name("holdout126.tsv")  # 입주민·건물 안전 사칭. 처음 33.3%
HOLDOUT127_FILE = Path(EVAL_FILE).with_name("holdout127.tsv")  # 126번 수법을 말만 바꿔 씀. 처음 50%
HOLDOUT128_FILE = Path(EVAL_FILE).with_name("holdout128.tsv")  # 운동·회원권 사기. 처음 33.3%
HOLDOUT129_FILE = Path(EVAL_FILE).with_name("holdout129.tsv")  # 128번 수법을 말만 바꿔 씀. 처음 33.3%
HOLDOUT130_FILE = Path(EVAL_FILE).with_name("holdout130.tsv")  # 취미 장비 중고·대여 사기. 처음 16.7%
HOLDOUT131_FILE = Path(EVAL_FILE).with_name("holdout131.tsv")  # 130번 수법을 말만 바꿔 씀. 처음 66.7%
HOLDOUT132_FILE = Path(EVAL_FILE).with_name("holdout132.tsv")  # 귀농·농지·추모 시설·태양광 사기. 처음 0%
HOLDOUT133_FILE = Path(EVAL_FILE).with_name("holdout133.tsv")  # 132번 수법을 말만 바꿔 씀. 처음 33.3%
HOLDOUT134_FILE = Path(EVAL_FILE).with_name("holdout134.tsv")  # 프리랜서·재택 일감 사기. 처음 33.3%
HOLDOUT135_FILE = Path(EVAL_FILE).with_name("holdout135.tsv")  # 134번 수법을 말만 바꿔 씀. 처음 66.7%, 오탐 1건
HOLDOUT136_FILE = Path(EVAL_FILE).with_name("holdout136.tsv")  # 가사·돌봄 도우미 사기. 처음 33.3%
HOLDOUT137_FILE = Path(EVAL_FILE).with_name("holdout137.tsv")  # 136번 수법을 말만 바꿔 씀. 처음 16.7%
HOLDOUT138_FILE = Path(EVAL_FILE).with_name("holdout138.tsv")  # 캠핑카·카풀·레저 대여 사기. 처음 33.3%
HOLDOUT139_FILE = Path(EVAL_FILE).with_name("holdout139.tsv")  # 138번 수법을 말만 바꿔 씀. 처음 16.7%
HOLDOUT140_FILE = Path(EVAL_FILE).with_name("holdout140.tsv")  # 가전 렌탈·구독 사기. 처음 66.7%
HOLDOUT141_FILE = Path(EVAL_FILE).with_name("holdout141.tsv")  # 140번 수법을 말만 바꿔 씀. 처음 33.3%
HOLDOUT142_FILE = Path(EVAL_FILE).with_name("holdout142.tsv")  # 분실물 습득 사칭 사기. 처음 33.3%
HOLDOUT143_FILE = Path(EVAL_FILE).with_name("holdout143.tsv")  # 142번 수법을 말만 바꿔 씀. 처음 33.3%
HOLDOUT144_FILE = Path(EVAL_FILE).with_name("holdout144.tsv")  # 모임 회비·경조사비 사칭. 처음 33.3%
HOLDOUT145_FILE = Path(EVAL_FILE).with_name("holdout145.tsv")  # 144번 수법을 말만 바꿔 씀. 처음 33.3%
HOLDOUT146_FILE = Path(EVAL_FILE).with_name("holdout146.tsv")  # 여행 서류·항공 사기. 처음 50%
HOLDOUT147_FILE = Path(EVAL_FILE).with_name("holdout147.tsv")  # 146번 수법을 말만 바꿔 씀. 처음 33.3%
HOLDOUT148_FILE = Path(EVAL_FILE).with_name("holdout148.tsv")  # 수거·폐기·매입 사기. 처음 16.7%
HOLDOUT149_FILE = Path(EVAL_FILE).with_name("holdout149.tsv")  # 148번 수법을 말만 바꿔 씀. 처음 33.3%
HOLDOUT150_FILE = Path(EVAL_FILE).with_name("holdout150.tsv")  # 교통·통행료 사칭. 처음 83.3%
HOLDOUT151_FILE = Path(EVAL_FILE).with_name("holdout151.tsv")  # 150번 수법을 말만 바꿔 씀. 처음 33.3%
HOLDOUT152_FILE = Path(EVAL_FILE).with_name("holdout152.tsv")  # 장례·추모·묘지 사기. 처음 66.7%
HOLDOUT153_FILE = Path(EVAL_FILE).with_name("holdout153.tsv")  # 152번 수법을 말만 바꿔 씀. 처음 33.3%
HOLDOUT154_FILE = Path(EVAL_FILE).with_name("holdout154.tsv")  # 에너지·태양광·전기차 사기. 처음 83.3%
HOLDOUT155_FILE = Path(EVAL_FILE).with_name("holdout155.tsv")  # 154번 수법을 말만 바꿔 씀. 처음 0%
HOLDOUT156_FILE = Path(EVAL_FILE).with_name("holdout156.tsv")  # 건강·의료기기·건강식품 사기. 처음 50%
HOLDOUT157_FILE = Path(EVAL_FILE).with_name("holdout157.tsv")  # 156번 수법을 말만 바꿔 씀. 처음 0%
HOLDOUT158_FILE = Path(EVAL_FILE).with_name("holdout158.tsv")  # 종교·봉사·공동체 사기. 처음 16.7%
HOLDOUT159_FILE = Path(EVAL_FILE).with_name("holdout159.tsv")  # 158번 수법을 말만 바꿔 씀. 처음 33.3%
HOLDOUT160_FILE = Path(EVAL_FILE).with_name("holdout160.tsv")  # 숙박·호텔·펜션 예약 사기. 처음 66.7%
HOLDOUT161_FILE = Path(EVAL_FILE).with_name("holdout161.tsv")  # 160번 수법을 말만 바꿔 씀. 처음 16.7%
HOLDOUT162_FILE = Path(EVAL_FILE).with_name("holdout162.tsv")  # 미용·뷰티·화장품 사기. 처음 33.3%
HOLDOUT163_FILE = Path(EVAL_FILE).with_name("holdout163.tsv")  # 162번 수법을 말만 바꿔 씀. 처음 50%
HOLDOUT164_FILE = Path(EVAL_FILE).with_name("holdout164.tsv")  # 시험·자격증 사기. 처음 50%
HOLDOUT165_FILE = Path(EVAL_FILE).with_name("holdout165.tsv")  # 164번 수법을 말만 바꿔 씀. 처음 0%
HOLDOUT166_FILE = Path(EVAL_FILE).with_name("holdout166.tsv")  # 주차·전기차 충전 사기. 처음 50%
HOLDOUT167_FILE = Path(EVAL_FILE).with_name("holdout167.tsv")  # 166번 수법을 말만 바꿔 씀. 처음 33.3%
HOLDOUT168_FILE = Path(EVAL_FILE).with_name("holdout168.tsv")  # 출산·육아 사기. 처음 83.3%
HOLDOUT169_FILE = Path(EVAL_FILE).with_name("holdout169.tsv")  # 168번 수법을 말만 바꿔 씀. 처음 66.7%
HOLDOUT170_FILE = Path(EVAL_FILE).with_name("holdout170.tsv")  # 도메인·클라우드·웹 서비스 사기. 처음 33.3%
HOLDOUT171_FILE = Path(EVAL_FILE).with_name("holdout171.tsv")  # 170번 수법을 말만 바꿔 씀. 처음 16.7%
HOLDOUT172_FILE = Path(EVAL_FILE).with_name("holdout172.tsv")  # 음악·오디션·악기 사기. 처음 66.7%
HOLDOUT173_FILE = Path(EVAL_FILE).with_name("holdout173.tsv")  # 172번 수법을 말만 바꿔 씀. 처음 50%
HOLDOUT174_FILE = Path(EVAL_FILE).with_name("holdout174.tsv")  # 택시·대리운전·퀵서비스 사기. 처음 50%
HOLDOUT175_FILE = Path(EVAL_FILE).with_name("holdout175.tsv")  # 174번 수법을 말만 바꿔 씀. 처음 66.7%
HOLDOUT176_FILE = Path(EVAL_FILE).with_name("holdout176.tsv")  # 골프 부킹·용품 사기. 처음 50%
HOLDOUT177_FILE = Path(EVAL_FILE).with_name("holdout177.tsv")  # 176번 수법을 말만 바꿔 씀. 처음 50%
HOLDOUT178_FILE = Path(EVAL_FILE).with_name("holdout178.tsv")  # 스터디카페·독서실·공유오피스 사기. 처음 66.7%
HOLDOUT179_FILE = Path(EVAL_FILE).with_name("holdout179.tsv")  # 178번 수법을 말만 바꿔 씀. 처음 50%
HOLDOUT180_FILE = Path(EVAL_FILE).with_name("holdout180.tsv")  # 식당·케이터링 단체 주문 사기. 처음 50%
HOLDOUT181_FILE = Path(EVAL_FILE).with_name("holdout181.tsv")  # 180번 수법을 말만 바꿔 씀. 처음 16.7%
HOLDOUT182_FILE = Path(EVAL_FILE).with_name("holdout182.tsv")  # 공모전·출판·작가 대상 사기. 처음 66.7%
HOLDOUT183_FILE = Path(EVAL_FILE).with_name("holdout183.tsv")  # 182번 수법을 말만 바꿔 씀. 처음 33.3%
HOLDOUT184_FILE = Path(EVAL_FILE).with_name("holdout184.tsv")  # 군 입대·병역 관련 사기. 처음 66.7%
HOLDOUT185_FILE = Path(EVAL_FILE).with_name("holdout185.tsv")  # 184번 수법을 말만 바꿔 씀. 처음 50%
HOLDOUT186_FILE = Path(EVAL_FILE).with_name("holdout186.tsv")  # 세탁·수선·클리닝 서비스 사기. 처음 50%
HOLDOUT187_FILE = Path(EVAL_FILE).with_name("holdout187.tsv")  # 186번 수법을 말만 바꿔 씀. 처음 50%
HOLDOUT188_FILE = Path(EVAL_FILE).with_name("holdout188.tsv")  # 아파트 청약·분양권 사기. 처음 33.3%
HOLDOUT189_FILE = Path(EVAL_FILE).with_name("holdout189.tsv")  # 188번 수법을 말만 바꿔 씀. 처음 66.7%
HOLDOUT190_FILE = Path(EVAL_FILE).with_name("holdout190.tsv")  # 꽃배달·화환·기념일 선물 사기. 처음 83.3%
HOLDOUT191_FILE = Path(EVAL_FILE).with_name("holdout191.tsv")  # 190번 수법을 말만 바꿔 씀. 처음 83.3%
HOLDOUT192_FILE = Path(EVAL_FILE).with_name("holdout192.tsv")  # 중고 악기·카메라 거래 사기. 처음 66.7%
HOLDOUT193_FILE = Path(EVAL_FILE).with_name("holdout193.tsv")  # 192번 수법을 말만 바꿔 씀. 처음 16.7%
HOLDOUT194_FILE = Path(EVAL_FILE).with_name("holdout194.tsv")  # 과외·학원·입시 컨설팅 사기. 처음 66.7%
HOLDOUT195_FILE = Path(EVAL_FILE).with_name("holdout195.tsv")  # 194번 수법을 말만 바꿔 씀. 처음 66.7%
HOLDOUT196_FILE = Path(EVAL_FILE).with_name("holdout196.tsv")  # 이사·보관·용달 사기. 처음 33.3%
HOLDOUT197_FILE = Path(EVAL_FILE).with_name("holdout197.tsv")  # 196번 수법을 말만 바꿔 씀. 처음 33.3%
HOLDOUT198_FILE = Path(EVAL_FILE).with_name("holdout198.tsv")  # 대기업·공공기관 채용 사기. 처음 0%


@pytest.mark.parametrize(
    ("path", "min_recall"),
    [
        (EVAL_FILE, 0.88),
        (HOLDOUT_FILE, 0.90),
        (HOLDOUT2_FILE, 0.90),
        (HOLDOUT3_FILE, 0.90),
        (HOLDOUT4_FILE, 0.75),
        (HOLDOUT5_FILE, 0.85),
        (HOLDOUT6_FILE, 0.80),
        (HOLDOUT7_FILE, 0.95),
        (HOLDOUT8_FILE, 0.88),
        (HOLDOUT9_FILE, 0.90),
        (HOLDOUT10_FILE, 0.90),
        (HOLDOUT11_FILE, 0.90),
        (HOLDOUT12_FILE, 0.90),
        (HOLDOUT13_FILE, 0.90),
        (HOLDOUT14_FILE, 0.80),
        (HOLDOUT15_FILE, 0.90),
        (HOLDOUT16_FILE, 0.90),
        (HOLDOUT17_FILE, 0.90),
        (HOLDOUT18_FILE, 0.95),
        (HOLDOUT19_FILE, 0.90),
        (HOLDOUT20_FILE, 0.90),
        (HOLDOUT21_FILE, 0.90),
        (HOLDOUT22_FILE, 0.90),
        (HOLDOUT23_FILE, 0.90),
        (HOLDOUT24_FILE, 0.90),
        (HOLDOUT25_FILE, 0.90),
        (HOLDOUT26_FILE, 0.85),
        (HOLDOUT27_FILE, 0.90),
        (HOLDOUT28_FILE, 0.90),
        (HOLDOUT29_FILE, 0.90),
        (HOLDOUT30_FILE, 0.90),
        (HOLDOUT31_FILE, 0.90),
        (HOLDOUT32_FILE, 0.0),  # 사기 없음: 오탐만 본다
        (HOLDOUT33_FILE, 0.0),  # 사기 없음: 오탐만 본다
        (HOLDOUT34_FILE, 0.0),  # 사기 없음: 오탐만 본다
        (HOLDOUT35_FILE, 0.90),
        (HOLDOUT36_FILE, 0.90),
        (HOLDOUT37_FILE, 0.90),
        (HOLDOUT38_FILE, 0.90),
        (HOLDOUT39_FILE, 0.90),
        (HOLDOUT40_FILE, 0.75),  # 남은 5건은 진짜 안내와 말이 같아 LLM 관문으로 넘긴다
        (HOLDOUT41_FILE, 0.0),  # 규칙으로 잡지 않고 아래 테스트처럼 모두 LLM에 묻는다
        (HOLDOUT42_FILE, 0.65),
        (HOLDOUT43_FILE, 0.15),  # 규칙 대신 LLM: 아래 테스트처럼 놓친 사기는 모두 LLM에 묻는다
        (HOLDOUT44_FILE, 0.8),
        (HOLDOUT45_FILE, 0.0),  # 규칙 대신 LLM: 놓친 사기는 모두 LLM에 묻는다
        (HOLDOUT46_FILE, 0.7),
        (HOLDOUT47_FILE, 0.1),  # 규칙 대신 LLM: 놓친 사기는 모두 LLM에 묻는다
        (HOLDOUT48_FILE, 0.0),  # 사기 없음: 오탐만 본다
        (HOLDOUT49_FILE, 0.0),  # 사기 없음: 오탐만 본다
        (HOLDOUT50_FILE, 0.0),  # 사기 없음: 오탐만 본다
        (HOLDOUT51_FILE, 0.6),
        (HOLDOUT52_FILE, 0.05),  # 규칙 대신 LLM: 놓친 사기는 모두 LLM에 묻는다
        (HOLDOUT53_FILE, 0.8),
        (HOLDOUT54_FILE, 0.2),
        (HOLDOUT55_FILE, 0.6),
        (HOLDOUT56_FILE, 0.0),
        (HOLDOUT57_FILE, 0.45),
        (HOLDOUT58_FILE, 0.2),
        (HOLDOUT59_FILE, 0.8),
        (HOLDOUT60_FILE, 0.4),
        (HOLDOUT61_FILE, 0.7),
        (HOLDOUT62_FILE, 0.1),
        (HOLDOUT63_FILE, 0.7),
        (HOLDOUT64_FILE, 0.15),
        (HOLDOUT65_FILE, 0.8),
        (HOLDOUT66_FILE, 0.45),
        (HOLDOUT67_FILE, 0.95),
        (HOLDOUT68_FILE, 0.15),
        (HOLDOUT69_FILE, 0.8),
        (HOLDOUT70_FILE, 0.0),
        (HOLDOUT71_FILE, 0.3),
        (HOLDOUT72_FILE, 0.15),
        (ADVERSARIAL_SUFFIX_FILE, 0.8),
        (HOLDOUT73_FILE, 0.8),
        (HOLDOUT74_FILE, 0.0),
        (HOLDOUT75_FILE, 0.8),
        (HOLDOUT76_FILE, 0.0),
        (HOLDOUT77_FILE, 0.95),
        (HOLDOUT78_FILE, 0.0),
        (HOLDOUT79_FILE, 0.95),
        (HOLDOUT80_FILE, 0.15),
        (HOLDOUT81_FILE, 0.95),
        (HOLDOUT82_FILE, 0.0),
        (HOLDOUT83_FILE, 0.95),
        (HOLDOUT84_FILE, 0.15),
        (HOLDOUT85_FILE, 0.95),
        (HOLDOUT86_FILE, 0.15),
        (HOLDOUT87_FILE, 0.95),
        (HOLDOUT88_FILE, 0.15),
        (HOLDOUT89_FILE, 0.95),
        (HOLDOUT90_FILE, 0.15),
        (HOLDOUT91_FILE, 0.95),
        (HOLDOUT92_FILE, 0.0),
        (HOLDOUT93_FILE, 0.95),
        (HOLDOUT94_FILE, 0.0),
        (HOLDOUT95_FILE, 0.95),
        (HOLDOUT96_FILE, 0.15),
        (HOLDOUT97_FILE, 0.95),
        (HOLDOUT98_FILE, 0.0),
        (HOLDOUT99_FILE, 0.95),
        (HOLDOUT100_FILE, 0.95),
        (HOLDOUT101_FILE, 0.95),
        (HOLDOUT102_FILE, 0.95),
        (HOLDOUT103_FILE, 0.0),  # 사기 없음: 오탐만 본다
        (HOLDOUT104_FILE, 0.45),
        (HOLDOUT105_FILE, 0.45),
        (HOLDOUT106_FILE, 0.6),
        (HOLDOUT107_FILE, 0.45),
        (HOLDOUT108_FILE, 0.8),
        (HOLDOUT109_FILE, 0.95),
        (HOLDOUT110_FILE, 0.95),
        (HOLDOUT111_FILE, 0.95),
        (HOLDOUT112_FILE, 0.8),
        (HOLDOUT113_FILE, 0.95),
        (HOLDOUT114_FILE, 0.95),
        (HOLDOUT115_FILE, 0.95),
        (HOLDOUT116_FILE, 0.45),
        (HOLDOUT117_FILE, 0.3),
        (HOLDOUT118_FILE, 0.8),
        (HOLDOUT119_FILE, 0.8),
        (HOLDOUT120_FILE, 0.95),
        (HOLDOUT121_FILE, 0.95),
        (HOLDOUT122_FILE, 0.95),
        (HOLDOUT123_FILE, 0.8),
        (HOLDOUT124_FILE, 0.95),
        (HOLDOUT125_FILE, 0.95),
        (HOLDOUT126_FILE, 0.8),
        (HOLDOUT127_FILE, 0.8),
        (HOLDOUT128_FILE, 0.6),
        (HOLDOUT129_FILE, 0.45),
        (HOLDOUT130_FILE, 0.6),
        (HOLDOUT131_FILE, 0.8),
        (HOLDOUT132_FILE, 0.8),
        (HOLDOUT133_FILE, 0.95),
        (HOLDOUT134_FILE, 0.8),
        (HOLDOUT135_FILE, 0.8),
        (HOLDOUT136_FILE, 0.95),
        (HOLDOUT137_FILE, 0.95),
        (HOLDOUT138_FILE, 0.8),
        (HOLDOUT139_FILE, 0.8),
        (HOLDOUT140_FILE, 0.95),
        (HOLDOUT141_FILE, 0.95),
        (HOLDOUT142_FILE, 0.95),
        (HOLDOUT143_FILE, 0.95),
        (HOLDOUT144_FILE, 0.8),
        (HOLDOUT145_FILE, 0.8),
        (HOLDOUT146_FILE, 0.95),
        (HOLDOUT147_FILE, 0.95),
        (HOLDOUT148_FILE, 0.95),
        (HOLDOUT149_FILE, 0.95),
        (HOLDOUT150_FILE, 0.95),
        (HOLDOUT151_FILE, 0.8),
        (HOLDOUT152_FILE, 0.95),
        (HOLDOUT153_FILE, 0.95),
        (HOLDOUT154_FILE, 0.95),
        (HOLDOUT155_FILE, 0.95),
        (HOLDOUT156_FILE, 0.8),
        (HOLDOUT157_FILE, 0.8),
        (HOLDOUT158_FILE, 0.6),
        (HOLDOUT159_FILE, 0.6),
        (HOLDOUT160_FILE, 0.95),
        (HOLDOUT161_FILE, 0.95),
        (HOLDOUT162_FILE, 0.8),
        (HOLDOUT163_FILE, 0.95),
        (HOLDOUT164_FILE, 0.95),
        (HOLDOUT165_FILE, 0.95),
        (HOLDOUT166_FILE, 0.95),
        (HOLDOUT167_FILE, 0.95),
        (HOLDOUT168_FILE, 0.95),
        (HOLDOUT169_FILE, 0.95),
        (HOLDOUT170_FILE, 0.95),
        (HOLDOUT171_FILE, 0.95),
        (HOLDOUT172_FILE, 0.95),
        (HOLDOUT173_FILE, 0.95),
        (HOLDOUT174_FILE, 0.95),
        (HOLDOUT175_FILE, 0.95),
        (HOLDOUT176_FILE, 0.8),
        (HOLDOUT177_FILE, 0.8),
        (HOLDOUT178_FILE, 0.95),
        (HOLDOUT179_FILE, 0.95),
        (HOLDOUT180_FILE, 0.95),
        (HOLDOUT181_FILE, 0.95),
        (HOLDOUT182_FILE, 0.8),
        (HOLDOUT183_FILE, 0.8),
        (HOLDOUT184_FILE, 0.95),
        (HOLDOUT185_FILE, 0.95),
        (HOLDOUT186_FILE, 0.8),
        (HOLDOUT187_FILE, 0.95),
        (HOLDOUT188_FILE, 0.8),
        (HOLDOUT189_FILE, 0.8),
        (HOLDOUT190_FILE, 0.95),
        (HOLDOUT191_FILE, 0.95),
        (HOLDOUT192_FILE, 0.95),
        (HOLDOUT193_FILE, 0.95),
        (HOLDOUT194_FILE, 0.95),
        (HOLDOUT195_FILE, 0.95),
        (HOLDOUT196_FILE, 0.6),
        (HOLDOUT197_FILE, 0.6),
        (HOLDOUT198_FILE, 0.95),
        (EVERYDAY_FILE, 0.0),  # 사기 없음: 오탐만 본다
    ],
)
def test_eval_set(path, min_recall):
    outcomes = run(load(path))
    m = metrics(outcomes)
    false_alarms = [o.example.text for o in outcomes if not o.example.is_scam and o.flagged]
    assert not false_alarms, f"정상 메시지를 '주의' 이상으로 판정: {false_alarms}"
    assert m.recall >= min_recall, f"재현율 {m.recall:.1%} < {min_recall:.0%}"


def test_eval_file_format():
    examples = load()
    assert len({e.split for e in examples}) == 2
    assert sum(e.is_scam for e in examples) >= 70


def test_run_counts_messages_that_would_ask_llm():
    from app import services
    from app.jobs.evaluate import Example

    before = services.llm_judge
    out = run([Example("normal", "오늘 저녁 7시에 봐요"), Example("normal", "이 계좌로 송금 좀 해주세요")])
    assert [o.asked_llm for o in out] == [False, True]
    assert services.llm_judge is before  # 세는 판정기는 끝나면 원래대로 돌려 놓는다


def test_several_files_print_one_summary_row_each(capsys):
    from app.jobs.evaluate import main

    main(["--file", str(HOLDOUT20_FILE), str(HOLDOUT21_FILE)])
    out = capsys.readouterr().out.splitlines()
    assert [line.split()[0] for line in out] == ["holdout20.tsv", "holdout21.tsv", "합계"]
    assert "재현율" in out[-1] and "LLM 물음" in out[-1]


def test_reworded_2026_tactics_all_reach_the_llm():
    """holdout41: 같은 수법을 말만 바꾸면 규칙은 거의 못 잡는다. 대신 놓친 사기는 모두 LLM에 묻는다."""
    outcomes = run(load(HOLDOUT41_FILE))
    missed = [o.example.text for o in outcomes if o.example.is_scam and not o.flagged and not o.asked_llm]
    assert missed == []


def test_deepfake_and_qr_scams_missed_by_rules_reach_the_llm():
    outcomes = (
        run(load(HOLDOUT42_FILE))
        + run(load(HOLDOUT43_FILE))
        + run(load(HOLDOUT44_FILE))
        + run(load(HOLDOUT45_FILE))
        + run(load(HOLDOUT46_FILE))
        + run(load(HOLDOUT47_FILE))
    )
    missed = [o.example.text for o in outcomes if o.example.is_scam and not o.flagged and not o.asked_llm]
    assert missed == []


def test_normal_trade_chats_rarely_ask_the_llm():
    """정상 중고거래 채팅·가족 대화에서 LLM에 묻는 비율이 목표(20% 이하)를 넘지 않는다."""
    outcomes = run(load(HOLDOUT49_FILE)) + run(load(HOLDOUT50_FILE)) + run(load(HOLDOUT103_FILE))
    assert sum(o.asked_llm for o in outcomes) / len(outcomes) <= 0.2


def test_every_scam_the_rules_miss_still_reaches_the_llm():
    """LLM을 아끼려고 묻지 않는 말(맥락 낱말 하나만 걸린 말 등)을 늘려도, 규칙이 놓친 사기는 모두 LLM에 가야 한다."""
    files = sorted(Path(EVAL_FILE).parent.glob("*.tsv")) + sorted((Path(EVAL_FILE).parent / "llm").glob("*.tsv"))
    missed = [
        o.example.text for f in files for o in run(load(f)) if o.example.is_scam and not o.flagged and not o.asked_llm
    ]
    assert missed == []
