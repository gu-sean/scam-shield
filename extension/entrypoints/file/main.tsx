import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { injectTheme } from '@/lib/theme';
import App from './App';
import '../welcome/style.css';
import './style.css';

injectTheme();
createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
