import { z } from "zod";

/**
 * Validate without compiling code at run time. Zod's fast path builds
 * parsers with `new Function`, which the Content-Security-Policy
 * (script-src 'self', no 'unsafe-eval') forbids; even zod's probe for it
 * is reported as a violation. Imported first in main.tsx, before any
 * schema parses.
 */
z.config({ jitless: true });
