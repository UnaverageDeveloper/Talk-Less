/*
 * Talk-Less Vitest Test Setup
 * Copyright (C) 2026 Talk-Less Contributors
 * Licensed under AGPL-3.0-or-later
 */

import '@testing-library/jest-dom/vitest';
import { cleanup } from '@testing-library/react';
import { afterEach } from 'vitest';

if (typeof window !== 'undefined') {
  window.scrollTo = () => {};
}

afterEach(() => {
  cleanup();
});
