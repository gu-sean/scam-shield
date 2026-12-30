/** 설치 직후 여는 안내 화면: 쓰는 방법, 보내는 정보, 첫 설정 */
import { type ReactNode, useEffect, useState } from 'react';
import { browser } from 'wxt/browser';
import { HelpLink, Icon, Switch } from '@/components/ui';
import { ICONS } from '@/lib/view/icons';
import { getSettings, saveSettings, type Settings } from '@/lib/settings';
import { setLargeText, showSampleWarning } from '@/lib/view/ui';

const USES = [
  {
    icon: ICONS.globe,
    title: '위험한 사이트',
    how: '자동',
    text: '가짜로 보이는 사이트에 들어가면 경고가 뜹니다. 많이 위험하면 화면을 가립니다.',
  },
  {
    icon: ICONS.text,
    title: '문자·채팅',
    how: '누를 때만',
    text: '글을 드래그해 우클릭하거나, 방패 아이콘을 눌러 붙여넣으세요. 링크도 누르기 전에 우클릭해 검사할 수 있습니다.',
  },
  {
    icon: ICONS.image,
    title: '사진·녹음·파일',
    how: '누를 때만',
    text: '방패 아이콘을 눌러 사진, 녹음, 파일 가운데 하나를 고르세요. 이 컴퓨터 안에서만 읽습니다.',
  },
  {
    icon: ICONS.cart,
    title: '중고거래 글',
    how: '누를 때만',
    text: '중고나라·번개장터·당근 게시글에서 "이 거래 검사" 버튼을 누르세요.',
  },
];

/** 팝업에서 사용법으로 열었는지 (아니면 설치 직후) */
const GUIDE = location.hash === '#guide';
if (GUIDE) document.title = 'Scam Shield 사용법';

export default function App() {
  const [settings, setSettings] = useState<Settings | null>(null);
  const [done, setDone] = useState(false);

  useEffect(() => {
    void getSettings().then(setSettings);
  }, []);

  useEffect(() => {
    document.body.classList.toggle('large', settings?.largeText ?? false);
  }, [settings?.largeText]);

  const update = async (patch: Partial<Settings>) => setSettings(await saveSettings(patch));

  if (!settings) return null;
  return (
    <main>
      <header>
        <h1>{GUIDE ? 'Scam Shield 사용법' : 'Scam Shield를 설치했습니다'}</h1>
        <p className="lead">
          피싱 사이트, 가족·지인 사칭, 중고거래 사기를 알아보도록 돕습니다. 자동 판단이라 틀릴&nbsp;수&nbsp;있으니 돈을 보내기
          전에는 공식 경로로 한&nbsp;번&nbsp;더 확인하세요.
        </p>
      </header>

      <section>
        <h2>먼저 두 가지만 해 두세요</h2>
        <p className="pin">
          <Icon svg={ICONS.logo} />
          <span>
            <strong>방패 아이콘을 꺼내 두세요.</strong> 주소창 오른쪽 퍼즐 아이콘을 누르고 Scam Shield 옆의 핀을 누르면 늘
            보입니다.
          </span>
        </p>
        <div className="sample">
          <span>
            <strong>경고는 이렇게 뜹니다.</strong> 미리 봐 두면 진짜 경고와 광고 창을 구별하기 쉽습니다. 경고한
            사이트에서는 방패 아이콘에도 <b>!</b>가 붙습니다.
          </span>
          <button
            type="button"
            className="btn"
            onClick={() => {
              setLargeText(settings.largeText);
              showSampleWarning();
            }}
          >
            경고 미리 보기
          </button>
        </div>
      </section>

      <section>
        <h2>이런 것을 검사합니다</h2>
        <ul className="uses">
          {USES.map((u) => (
            <li key={u.title}>
              <Icon svg={u.icon} />
              <div>
                <strong>{u.title}</strong> <span className="how">{u.how}</span>
                <p>{u.text}</p>
              </div>
            </li>
          ))}
        </ul>
        <p className="helped">
          돈을 보냈거나 정보를 알려 준 뒤에도 할 수 있는 일이 있습니다. <HelpLink />
        </p>
      </section>

      <section>
        <h2>설정</h2>
        <div className="card">
          <Switch
            checked={settings.autoCheck}
            hint="끄면 사이트 주소를 전혀 보내지 않습니다"
            onChange={() => void update({ autoCheck: !settings.autoCheck })}
          >
            위험한 사이트 경고
          </Switch>
          {settings.autoCheck && (
            <Switch
              checked={settings.pageCheck}
              hint="해킹된 정상 사이트에 숨긴 가짜 로그인 화면을 찾습니다. 화면은 이 브라우저 안에서만 봅니다"
              onChange={() => void update({ pageCheck: !settings.pageCheck })}
            >
              가짜 로그인 화면 찾기
            </Switch>
          )}
          <Switch
            checked={settings.largeText}
            hint="결과와 경고를 더 크게 보여 줍니다"
            onChange={() => void update({ largeText: !settings.largeText })}
          >
            큰 글씨
          </Switch>
          <Switch
            checked={settings.tradeButton}
            hint="번개장터·중고나라·당근 글에 띄웁니다"
            onChange={() => void update({ tradeButton: !settings.tradeButton })}
          >
            중고거래 검사 버튼
          </Switch>
          <div className="setting-row">
            <span>
              내 AI 키 연결
              <small>내 AI 키를 연결하면 애매한 글을 한&nbsp;번&nbsp;더 판단합니다</small>
            </span>
            <button type="button" className="btn small" onClick={() => void browser.runtime.openOptionsPage()}>
              연결하기
            </button>
          </div>
        </div>
      </section>

      <section>
        <h2>서버로 보내는 정보</h2>
        <p className="kept">
          <strong>평소 방문 기록, 사진·녹음·파일, 가리지 않은 번호는 보내지 않습니다.</strong> 기능마다 보내는 것은 아래와 같습니다.
        </p>
        <div className="table">
          <table>
            <thead>
              <tr>
                <td />
                <th scope="col">보냅니다</th>
                <th scope="col">보내지 않습니다</th>
              </tr>
            </thead>
            <tbody>
              <Row
                name="위험한 사이트 경고"
                sent="가짜 주소 규칙 등에 걸린 사이트의 주소"
                kept="걸리지 않은 사이트의 주소(방문 기록)"
              />
              <Row
                name="가짜 로그인 화면 찾기"
                note="켰을 때만"
                sent={'수상한 로그인 화면의 주소("?" 뒤 제외)와 수상한 점'}
                kept="화면 내용, 입력한 값"
              />
              <Row
                name="링크 검사"
                note="누를 때만"
                sent={'우클릭하거나 붙여넣은 링크의 주소("#" 뒤 제외)'}
                kept="링크가 있던 페이지의 주소와 내용"
              />
              <Row
                name="글 검사"
                note="누를 때만"
                sent="전화·계좌·카드·주민등록번호와 이메일을 가린 글과 전화·계좌번호를 바꾼 값(해시). 위험한 글에 있던 번호는 바꾼 값을 7일 동안 세어 다음 검사에 참고합니다"
                kept="가리기 전의 글. 보낸 글도 저장하지 않습니다"
              />
              <Row
                name="사진·녹음·파일 검사"
                note="고를 때만"
                sent="검사를 누른 글(번호 가림)과 QR 속 주소, 파일을 바꾼 값(해시)과 수상한 점"
                kept="사진, 녹음, 파일"
              />
              <Row name="신고" note="누를 때만" sent="신고한 글(번호 가림)이나 사이트 주소, 번호를 바꾼 값(해시)" kept="번호 자체" />
              <Row
                name="내 AI 키"
                note="연결했을 때만"
                sent="판단이 애매한 글(번호 가림)을 고른 AI 회사로 직접 보냅니다"
                kept="AI 키. 이 컴퓨터에만 저장합니다"
              />
            </tbody>
          </table>
        </div>
      </section>

      <div aria-live="polite" hidden={GUIDE}>
        {done ? (
          <p className="alert ok">준비가 끝났습니다. 이 탭은 닫아도 되고, 설정은 방패 아이콘에서 바꿀 수 있습니다.</p>
        ) : (
          <button type="button" className="btn primary" onClick={() => setDone(true)}>
            확인했습니다
          </button>
        )}
      </div>
    </main>
  );
}

function Row({ name, note, sent, kept }: { name: string; note?: string; sent: ReactNode; kept: ReactNode }) {
  return (
    <tr>
      <th scope="row">
        {name}
        {note && <small>{note}</small>}
      </th>
      <td data-label="보냅니다">{sent}</td>
      <td data-label="보내지 않습니다">{kept}</td>
    </tr>
  );
}
