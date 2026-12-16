/**
 * 설치 직후 한 번 여는 안내 화면. 무엇을 보내고 보내지 않는지 먼저 알린다.
 * 무엇을 서버로 보내고 무엇을 보내지 않는지 먼저 알리고, 자동 검사와 큰 글씨를 여기서 바로 고르게 한다.
 */
import { useEffect, useState } from 'react';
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
            <span>도구 모음의 방패 아이콘을 누르면 메시지를 붙여넣어 검사할 수 있습니다.</span>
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
                <th scope="row">메시지 검사</th>
                <td>
                  검사를 누른 글만 보냅니다. 전화번호·계좌번호·카드번호·주민등록번호·이메일은 가린 뒤 보내고, 원문은
                  서버에 저장하지 않습니다.
                </td>
              </tr>
              <tr>
                <th scope="row">신고</th>
                <td>"판정이 틀렸어요", "번호 신고"를 누를 때만 보냅니다. 번호는 해시로만 보냅니다.</td>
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
        <p className="hint">언제든 도구 모음의 방패 아이콘을 눌러 바꿀 수 있습니다.</p>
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
