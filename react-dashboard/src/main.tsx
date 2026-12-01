import {StrictMode, useState} from 'react';
import {createRoot} from 'react-dom/client';
import '@astryxdesign/core/reset.css';
import '@astryxdesign/core/astryx.css';
import {Theme} from '@astryxdesign/core/theme';
import {ToastViewport} from '@astryxdesign/core/Toast';
import {themes, defaultThemeSlug} from './astryx-themes';
import App from './App.tsx';

function Root() {
  const [colorMode, setColorMode] = useState<'light' | 'dark'>('light');

  return (
    <Theme theme={themes[defaultThemeSlug]} mode={colorMode}>
      <App
        colorMode={colorMode}
        onToggleColorMode={() =>
          setColorMode(prev => (prev === 'light' ? 'dark' : 'light'))
        }
      />
      <ToastViewport position="bottomEnd" />
    </Theme>
  );
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <Root />
  </StrictMode>,
);
