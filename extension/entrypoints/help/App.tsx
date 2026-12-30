/** 이미 피해를 봤을 때 바로 할 일. 놀란 사람이 읽으므로 상황 하나를 고르면 할 일만 순서대로 보여 줌 */
import { useEffect, useRef, useState } from 'react';
import { HELP, isSituation, SITUATIONS, type Situation } from '@/lib/help';
import { getSettings } from '@/lib/settings';

const fromHash = (): Situation => {
  const hash = location.hash.slice(1);
  return isSituation(hash) ? hash : 'money';
};

export default function App() {
  const [now, setNow] = useState(fromHash);
  const steps = useRef<HTMLElement>(null);

  function choose(s: Situation) {
    history.replaceState(null, '', `#${s}`);
    setNow(s);
    // 좁은 창에서는 할 일이 화면 아래에 있어 바뀐 것을 알 수 없음
    const top = steps.current?.getBoundingClientRect().top ?? 0;
    if (top > innerHeight / 2) steps.current?.scrollIntoView();
  }

  useEffect(() => {
    void getSettings().then((s) => document.body.classList.toggle('large', s.largeText));
    const follow = () => setNow(fromHash());
    addEventListener('hashchange', follow);
    return () => removeEventListener('hashchange', follow);
  }, []);

  return (
    <main>
      <header className="hero">
        <img src="/icon/128.png" alt="" />
        <div>
          <h1>이미 피해를 봤다면</h1>
          <p className="lead">빠를수록 돈과 정보를 지킬 가능성이 큽니다. 해당하는 것을 고르고 위에서부터 하세요.</p>
        </div>
      </header>

      <section>
        <h2>어떤 일이 있었나요?</h2>
        <div className="situations">
          {SITUATIONS.map((s) => (
            <button
              key={s}
              type="button"
              className="btn"
              aria-pressed={now === s}
              onClick={() => choose(s)}
            >
              {HELP[s].label}
            </button>
          ))}
        </div>
      </section>

      <section ref={steps} aria-live="polite">
        <h2>이 순서로 하세요</h2>
        <ol className="card steps">
          {HELP[now].steps.map((step) => (
            <li key={step.title}>
              <h3>{step.title}</h3>
              <p>{step.text}</p>
              {step.calls && (
                <ul className="calls" aria-label="전화번호">
                  {step.calls.map((c) => (
                    <li key={c.number}>
                      <b>{c.number}</b> {c.name}
                    </li>
                  ))}
                </ul>
              )}
              {step.links?.map((l) => (
                <a key={l.url} className="out" href={l.url} target="_blank" rel="noopener noreferrer">
                  {l.name}
                </a>
              ))}
            </li>
          ))}
        </ol>
      </section>

      <section>
        <p className="alert notice">
          <span>
            <strong>돈을 찾아 준다는 연락은 또 다른 사기입니다.</strong> 수수료를 먼저 내라고 하거나 앱을 설치하라고 하면 바로
            끊으세요.
          </span>
        </p>
        <p className="note after">
          공공기관 안내를 바탕으로 정리했습니다. 절차가 바뀔 수 있으니 전화한 곳의 안내를 먼저 따르세요.
        </p>
      </section>
    </main>
  );
}
