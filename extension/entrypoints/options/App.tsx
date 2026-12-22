/**
 * 설정 화면: 내 AI 키 연결 (선택).
 * 규칙으로 가르기 어려운 메시지만, 사용자의 키로 Gemini·Groq에 직접 물어 판정을 보탠다.
 * 키는 이 기기에만 저장하고 Scam Shield 서버로는 보내지 않는다.
 */
import { type FormEvent, useEffect, useState } from 'react';
import { browser } from 'wxt/browser';
import {
  askLlm,
  getLlmConfig,
  LlmError,
  type LlmConfig,
  type LlmProvider,
  PROVIDERS,
  saveLlmConfig,
  TEST_REQUEST,
} from '@/lib/llm';
import { getSettings } from '@/lib/settings';

type Status =
  { kind: 'idle' } | { kind: 'busy' } | { kind: 'ok'; message: string } | { kind: 'error'; message: string };

export default function App() {
  const [saved, setSaved] = useState<LlmConfig | null>(null);
  const [provider, setProvider] = useState<LlmProvider>('gemini');
  const [apiKey, setApiKey] = useState('');
  const [model, setModel] = useState('');
  const [status, setStatus] = useState<Status>({ kind: 'idle' });

  useEffect(() => {
    void getSettings().then((s) => document.body.classList.toggle('large', s.largeText));
    void getLlmConfig().then((c) => {
      setSaved(c);
      if (c) {
        setProvider(c.provider);
        setModel(c.model === PROVIDERS[c.provider].defaultModel ? '' : c.model);
      }
    });
  }, []);

  const info = PROVIDERS[provider];

  function submit(e: FormEvent) {
    e.preventDefault();
    const key = apiKey.trim() || (saved?.provider === provider ? saved.apiKey : '');
    if (!key) {
      setStatus({ kind: 'error', message: 'API 키를 붙여넣으세요.' });
      return;
    }
    const config: LlmConfig = {
      provider,
      apiKey: key,
      model: model.trim() || info.defaultModel,
    };
    // 권한 요청은 클릭 바로 다음에 불러야 크롬이 허락 창을 띄운다 (await 뒤에 부르면 거절된다)
    const granted = browser.permissions.request({ origins: [info.origin] });
    setStatus({ kind: 'busy' });
    void (async () => {
      if (!(await granted)) {
        setStatus({
          kind: 'error',
          message: `${info.label} 주소에 접근하도록 허락해야 쓸 수 있습니다.`,
        });
        return;
      }
      try {
        const verdict = await askLlm(config, TEST_REQUEST);
        if (verdict.verdict === 'unsure' && !verdict.reason) throw new Error('형식');
        await saveLlmConfig(config);
        setSaved(config);
        setApiKey('');
        setStatus({
          kind: 'ok',
          message: '연결했습니다. 애매한 메시지는 이제 내 AI 키로 한 번 더 판단합니다.',
        });
      } catch (err) {
        setStatus({
          kind: 'error',
          message:
            err instanceof LlmError
              ? err.message
              : err instanceof Error && err.message === '형식'
                ? '이 모델은 판정 형식(JSON)으로 답하지 못합니다. 다른 모델을 써 보세요.'
                : 'AI 서비스에 연결하지 못했습니다. 인터넷 연결을 확인하세요.',
        });
      }
    })();
  }

  async function disconnect() {
    const origin = saved ? PROVIDERS[saved.provider].origin : null;
    await saveLlmConfig(null);
    if (origin) await browser.permissions.remove({ origins: [origin] }).catch(() => false);
    setSaved(null);
    setApiKey('');
    setStatus({ kind: 'ok', message: '연결을 해제하고 키를 지웠습니다.' });
  }

  return (
    <main>
      <header className="hero">
        <img src="/icon/128.png" alt="" width={64} height={64} />
        <div>
          <h1>내 AI 키 연결</h1>
          <p className="lead">
            선택 기능입니다. 연결하지 않아도 규칙·위험 목록 검사는 그대로 됩니다. 연결하면 규칙만으로 가르기 어려운
            메시지를 AI가 문맥까지 보고 한 번 더 판단합니다.
          </p>
        </div>
      </header>

      <section aria-labelledby="state-title">
        <h2 id="state-title">
          지금 상태{' '}
          <span className={saved ? 'status-line on' : 'status-line'}>
            {saved ? `연결됨 · ${PROVIDERS[saved.provider].name}` : '연결 안 됨'}
          </span>
        </h2>
        <ul className="facts">
          <li>
            <strong>비용</strong>: 두 곳 모두 무료 등급이 있어 결제 수단 없이 쓸 수 있습니다. 무료 한도를 넘으면 그
            검사만 AI 판단 없이 나갑니다.
          </li>
          <li>
            <strong>보내는 내용</strong>: 애매한 메시지일 때만, 전화·계좌번호를 가린 본문을 고른 AI 회사로 직접
            보냅니다. 무료 등급은 그 회사가 보낸 글을 서비스 개선에 쓸 수 있습니다.
          </li>
          <li>
            <strong>키 보관</strong>: 이 컴퓨터의 브라우저에만 저장하고, Scam Shield 서버로는 보내지 않습니다.
          </li>
        </ul>
      </section>

      <form onSubmit={submit} aria-labelledby="form-title">
        <h2 id="form-title">{saved ? '키 바꾸기' : '연결하기'}</h2>
        <div className="card">
          <fieldset className="field">
            <legend className="sr-only">AI 서비스</legend>
            <span aria-hidden="true">AI 서비스</span>
            <div className="choices">
              {(Object.keys(PROVIDERS) as LlmProvider[]).map((p) => (
                <label key={p} className="choice">
                  <input
                    type="radio"
                    name="provider"
                    value={p}
                    checked={provider === p}
                    onChange={() => {
                      setProvider(p);
                      setStatus({ kind: 'idle' });
                    }}
                  />
                  {PROVIDERS[p].label}
                  {p === 'gemini' && <small>(추천)</small>}
                </label>
              ))}
            </div>
          </fieldset>
          <label className="field">
            <span>API 키</span>
            <input
              type="password"
              autoComplete="off"
              spellCheck={false}
              placeholder={saved?.provider === provider ? '저장된 키를 그대로 쓰려면 비워 두세요' : '여기에 붙여넣기'}
              value={apiKey}
              onChange={(e) => setApiKey(e.target.value)}
            />
            <small>
              {info.keyHint}:{' '}
              <a href={info.keyUrl} target="_blank" rel="noreferrer">
                키 만들기
              </a>
            </small>
          </label>
          <details className="field advanced">
            <summary>모델 바꾸기 (고급)</summary>
            <label className="field">
              <span>모델 이름</span>
              <input
                type="text"
                spellCheck={false}
                placeholder={info.defaultModel}
                value={model}
                onChange={(e) => setModel(e.target.value)}
              />
              <small>비워 두면 {info.defaultModel}을 씁니다.</small>
            </label>
          </details>
        </div>

        <div className="actions">
          <button type="submit" disabled={status.kind === 'busy'}>
            {status.kind === 'busy' ? '연결 시험 중…' : '저장하고 연결 시험'}
          </button>
          {saved && (
            <button type="button" className="secondary" onClick={() => void disconnect()}>
              연결 해제
            </button>
          )}
        </div>
        {status.kind === 'ok' && (
          <p className="ok" role="status">
            {status.message}
          </p>
        )}
        {status.kind === 'error' && (
          <p className="error" role="alert">
            {status.message}
          </p>
        )}
      </form>
    </main>
  );
}
