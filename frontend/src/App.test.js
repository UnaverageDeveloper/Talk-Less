import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import App from './App';

let container = null;
let root = null;

beforeEach(() => {
  globalThis.IS_REACT_ACT_ENVIRONMENT = true;
  container = document.createElement('div');
  document.body.appendChild(container);
  global.fetch = jest.fn(() =>
    Promise.resolve({
      ok: true,
      json: () => Promise.resolve({ summaries: [], total: 0 }),
    })
  );
});

afterEach(async () => {
  await act(async () => {
    if (root) {
      root.unmount();
      root = null;
    }
  });
  container.remove();
  container = null;
  jest.restoreAllMocks();
});

test('renders Talk-Less navigation and empty state cleanly', async () => {
  await act(async () => {
    root = createRoot(container);
    root.render(<App />);
  });

  expect(container.textContent).toContain('Talk-Less');
  expect(container.textContent).toContain('No Summaries Available');
});
