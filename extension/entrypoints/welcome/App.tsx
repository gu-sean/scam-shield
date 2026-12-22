/**
 * 설치 직후 한 번 여는 안내 화면. 무엇을 보내고 보내지 않는지 먼저 알린다.
 * 무엇을 서버로 보내고 무엇을 보내지 않는지 먼저 알리고, 자동 검사와 큰 글씨를 여기서 바로 고르게 한다.
 */
import { useEffect, useState } from 'react';
import { browser } from 'wxt/browser';
import { getSettings, saveSettings, type Settings } from '@/lib/settings';

export default function App() {
  const [settings, setSettings] = useState<Settings | null>(null);
  const [done, setDone] = useState(false);

  useEffect(() => {
    void getSettings().then(setSettings);
  }, []);

  useEffect(() => {
    document.body.classList.toggle('large', settings?.largeText ?? false);
  }, [settings?.largeText]);

  async function update(patch: Partial<Settings>) {
    setSettings(await saveSettings(patch));
  }

  if (!settings) return null;
  return (
    <main>
      <header className="hero">
        <img src="/icon/128.png" alt="" width={64} height={64} />
        <div>
          <h1>Scam Shield를 설치했습니다</h1>
          <p className="lead">
            피싱 사이트, 가족·지인 사칭 메시지, 중고거래 사기를 알아보도록 돕습니다. 자동 판단이라 틀릴 수 있으니, 돈을
            보내거나 정보를 입력하기 전에는 공식 경로로 한 번 더 확인하세요.
          </p>
        </div>
      </header>

      <section>
        <h2>이렇게 씁니다</h2>
        <ol className="steps">
          <li>
            <strong>사이트 경고</strong>
            <span>위험해 보이는 사이트에 들어가면 화면 오른쪽 위에 경고가 뜹니다.</span>
          </li>
          <li>
            <strong>우클릭 검사</strong>
            <span>의심되는 문자나 채팅을 드래그한 뒤 마우스 오른쪽 버튼 → "사기 의심 검사"를 누르세요.</span>
          </li>
          <li>
            <strong>붙여넣기 검사</strong>
            <span>주소창 오른쪽 퍼즐 아이콘에서 Scam Shield를 고정하면, 방패 아이콘을 눌러 메시지를 붙여넣어 검사할 수 있습니다.</span>
          </li>
        </ol>
      </section>

      <section>
        <h2>서버로 보내는 것과 보내지 않는 것</h2>
        <div className="table">
          <table>
            <tbody>
              <tr>
                <th scope="row">사이트 자동 검사</th>
                <td>
                  확장 안의 규칙(가짜 도메인 등)에 걸린 사이트의 주소만 보냅니다. 걸리지 않은 사이트의 주소, 곧 방문
                  기록은 보내지 않습니다.
                </td>
              </tr>
              <tr>
                <th scope="row">가짜 로그인 화면 찾기 (선택)</th>
                <td>
                  켰을 때만, 로그인 화면의 제목과 입력칸 모양을 이 브라우저 안에서 봅니다. 입력한 값은 읽지 않고, 수상할
                  때만 그 주소("?" 뒤 제외)와 어떤 점이 수상한지만 보냅니다.
                </td>
              </tr>
              <tr>
                <th scope="row">메시지 검사</th>
                <td>
                  검사를 누른 글만 보냅니다. 전화번호·계좌번호·카드번호·주민등록번호·이메일은 가린 뒤 보내고, 원문은
                  서버에 저장하지 않습니다. 위험하다고 나온 글에 있던 번호·계좌만 알아볼 수 없는 값으로 바꿔 7일 동안
                  세고, 여러 사람에게서 나오면 다음 검사에 참고합니다.
                </td>
              </tr>
              <tr>
                <th scope="row">사진·녹음·파일 검사</th>
                <td>
                  고른 사진, 녹음, 파일은 이 브라우저 안에서만 읽습니다. 사진과 녹음은 읽은 글을 먼저 보여 드리고, 검사를 누르면 번호를
                  가린 글과 QR 코드 속 주소만 보냅니다. 파일은 지문(해시)과 어떤 점이 수상한지만 보냅니다.
                </td>
              </tr>
              <tr>
                <th scope="row">신고</th>
                <td>"판정이 틀렸어요", "번호 신고"를 누를 때만 보냅니다. 번호는 해시로만 보냅니다.</td>
              </tr>
              <tr>
                <th scope="row">내 AI 키 (선택)</th>
                <td>
                  연결했을 때만, 규칙으로 가르기 어려운 메시지의 가린 본문을 고른 AI 회사로 직접 보냅니다. 키는 이
                  컴퓨터에만 저장합니다.{' '}
                  <button type="button" className="inline-link" onClick={() => void browser.runtime.openOptionsPage()}>
                    연결하기
                  </button>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>

      <section>
        <h2>설정</h2>
        <div className="card">
          <label className="switch">
            <span>
              방문하는 사이트 자동 검사
              <small>끄면 사이트 주소를 전혀 보내지 않습니다</small>
            </span>
            <input
              type="checkbox"
              role="switch"
              checked={settings.autoCheck}
              onChange={() => void update({ autoCheck: !settings.autoCheck })}
            />
          </label>
          {settings.autoCheck && (
            <label className="switch">
              <span>
                가짜 로그인 화면 찾기
                <small>
                  해킹된 정상 사이트에 숨긴 가짜 로그인 화면을 찾습니다. 켜면 로그인 화면의 내용을 이 브라우저 안에서
                  살펴봅니다
                </small>
              </span>
              <input
                type="checkbox"
                role="switch"
                checked={settings.pageCheck}
                onChange={() => void update({ pageCheck: !settings.pageCheck })}
              />
            </label>
          )}
          <label className="switch">
            <span>
              큰 글씨로 보기
              <small>경고창과 검사 결과를 크게 보여 줍니다</small>
            </span>
            <input
              type="checkbox"
              role="switch"
              checked={settings.largeText}
              onChange={() => void update({ largeText: !settings.largeText })}
            />
          </label>
        </div>
        <p className="hint">언제든 방패 아이콘(퍼즐 아이콘 안)을 눌러 바꿀 수 있습니다.</p>
      </section>

      {done ? (
        <p className="ok" role="status">
          설정을 저장했습니다. 이 탭은 닫아도 됩니다.
        </p>
      ) : (
        <button type="button" onClick={() => setDone(true)}>
          확인했습니다
        </button>
      )}
    </main>
  );
}
