import { setupServer } from "msw/node";

/** The mocked network for every test. Tests add handlers with
 * server.use(); they are cleared after each test. A request no handler
 * answers fails the test, so nothing reaches a real server. */
export const server = setupServer();
