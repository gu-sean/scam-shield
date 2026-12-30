/**
 * 서버 멈춤 메일 알림 (Google Apps Script, 무료)
 *
 * - 구글 서버가 5분마다 /health를 확인함. VM이 통째로 꺼져도 알림이 옴
 * - 두 번 이어서 실패하면 한 번, 다시 살아나면 한 번만 메일을 보냄
 * - 메일은 이 스크립트를 만든 계정이 자기에게 보내고, 'Scam Shield' 라벨을 붙임
 *
 * 설치: https://script.google.com → 새 프로젝트 → 이 파일을 통째로 붙여넣기 → setup 실행 → 권한 허용
 * 끄기: stop 실행
 */
const HEALTH_URL = 'https://138-2-45-136.sslip.io/health';
const LABEL = 'Scam Shield';
const FAILS_BEFORE_MAIL = 2; // 잠깐 끊긴 것(배포로 다시 켜지는 동안 등)은 알리지 않음

/** 처음 한 번 실행: 5분마다 확인을 걸고, 메일과 라벨이 되는지 시험 메일을 보냄 */
function setup() {
  stop();
  PropertiesService.getScriptProperties().deleteAllProperties();
  ScriptApp.newTrigger('check').timeBased().everyMinutes(5).create();
  const problem = findProblem();
  notify('알림을 켰습니다', `5분마다 서버를 확인합니다.\n지금 상태: ${problem || '정상'}`);
}

/** 확인을 멈춤 */
function stop() {
  for (const t of ScriptApp.getProjectTriggers()) ScriptApp.deleteTrigger(t);
}

/** 5분마다 저절로 실행됨 */
function check() {
  const store = PropertiesService.getScriptProperties();
  const fails = Number(store.getProperty('fails') || 0);
  const problem = findProblem();
  if (problem) {
    if (fails === 0) store.setProperty('since', now());
    // 메일을 보내지 못하면 횟수를 올리지 않아 다음 번에 다시 보냄
    if (fails + 1 === FAILS_BEFORE_MAIL) {
      notify('서버가 응답하지 않습니다', `처음 실패: ${store.getProperty('since')}\n까닭: ${problem}\n주소: ${HEALTH_URL}`);
    }
    store.setProperty('fails', String(Math.min(fails + 1, FAILS_BEFORE_MAIL)));
    return;
  }
  if (fails >= FAILS_BEFORE_MAIL) {
    notify('서버가 다시 살아났습니다', `멈춘 때: ${store.getProperty('since')}\n살아난 때: ${now()}`);
  }
  if (fails > 0) store.setProperty('fails', '0');
}

/** 정상이면 빈 글자, 아니면 까닭 */
function findProblem() {
  try {
    const res = UrlFetchApp.fetch(HEALTH_URL, { muteHttpExceptions: true });
    const code = res.getResponseCode();
    return code === 200 ? '' : `HTTP ${code}`;
  } catch (e) {
    return String(e.message || e).slice(0, 200);
  }
}

/** 나에게 메일을 보내고 라벨을 붙임 */
function notify(title, body) {
  const me = Session.getEffectiveUser().getEmail();
  // 초안을 만들어 보내면 메일 묶음을 바로 돌려받아, 메일함을 뒤지지 않고 라벨을 붙일 수 있음
  const thread = GmailApp.createDraft(me, `[Scam Shield] ${title}`, body).send().getThread();
  const label = GmailApp.getUserLabelByName(LABEL) || GmailApp.createLabel(LABEL);
  thread.addLabel(label);
  thread.moveToInbox();
}

function now() {
  return Utilities.formatDate(new Date(), 'Asia/Seoul', 'yyyy-MM-dd HH:mm');
}
