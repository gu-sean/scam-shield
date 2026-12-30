import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import '@/assets/theme.css';
import '@/assets/ui.css';
import './style.css';
import App from './App';

document.body.classList.add('ss');
createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);

/** 화면이 낮거나 확대해서 쓰면 팝업이 600px보다 낮게(폭은 800px까지만) 열림. 크기가 멈춘 뒤에도 내용이 넘치면 그 크기에 맞춰, 머리와 탭까지 함께 밀리는 두 겹 스크롤을 막음 */
function fitRoom(): void {
  const root = document.documentElement;
  let timer: number | undefined;
  const fit = () => {
    clearTimeout(timer);
    timer = window.setTimeout(() => {
      if (innerHeight < 200) return; // 크롬이 아직 크기를 정하는 중
      if (root.scrollHeight > innerHeight + 1) root.style.setProperty('--room', `${innerHeight}px`);
      if (root.scrollWidth > innerWidth) root.style.setProperty('--room-width', `${innerWidth}px`);
    }, 300);
  };
  window.addEventListener('resize', () => {
    if (innerHeight > parseFloat(root.style.getPropertyValue('--room'))) root.style.removeProperty('--room');
    if (innerWidth > parseFloat(root.style.getPropertyValue('--room-width'))) root.style.removeProperty('--room-width');
    fit();
  });
  new ResizeObserver(fit).observe(document.body);
}

fitRoom();
