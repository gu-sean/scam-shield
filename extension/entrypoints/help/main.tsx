import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import '@/assets/theme.css';
import '@/assets/ui.css';
import '@/assets/page.css';
import './style.css';
import App from './App';

document.body.classList.add('ss');
createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
