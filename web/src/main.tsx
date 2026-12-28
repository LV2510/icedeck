import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { AgentClient } from './client/agent';
import { DemoClient } from './client/demo';
import { Controller } from './state/controller';
import { storage } from './state/settings';
import { App } from './ui/App';
import { guardTouch } from './ui/touch';
import './styles.css';

const TOKEN_KEY = 'icedeck.token';

const demo = new URLSearchParams(location.search).has('demo');
const client = demo
  ? new DemoClient()
  : new AgentClient({ get: () => storage.get(TOKEN_KEY), set: (token) => storage.set(TOKEN_KEY, token) });
const controller = new Controller(client, demo ? 'icedeck.demo.settings' : 'icedeck.settings');

guardTouch();
controller.start();
createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App controller={controller} />
  </StrictMode>,
);
