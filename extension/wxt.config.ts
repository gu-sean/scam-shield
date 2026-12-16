import { defineConfig } from 'wxt';

export default defineConfig({
  modules: ['@wxt-dev/module-react'],
  // 함수로 둬야 .env 파일(.env.production 등)을 읽은 뒤에 만들어진다. lib/api.ts의 API_BASE와 같은 값을 쓴다
  manifest: () => {
    const apiBase = import.meta.env.VITE_API_BASE ?? 'http://localhost:8000';
    return {
      name: 'Scam Shield - 사기 탐지',
      description: '피싱 사이트, 메신저 사칭, 중고거래 사기를 실제 사례와 비교해 알려줍니다.',
      // contextMenus: 우클릭 "사기 의심 검사", storage: 설정·설치 ID·목록 캐시, alarms: 목록 주기적 갱신
      permissions: ['storage', 'contextMenus', 'activeTab', 'alarms'],
      // 백그라운드가 분석 API를 CORS 없이 호출하기 위한 권한
      host_permissions: [`${new URL(apiBase).origin}/*`],
    };
  },
});
