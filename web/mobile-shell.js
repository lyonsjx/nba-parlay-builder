// Compatibility entry point; one adaptive desktop/mobile shell implementation.
import {setupCourtsideShell} from './md-shell.js';
export const setupMobileShell=config=>setupCourtsideShell(config);
