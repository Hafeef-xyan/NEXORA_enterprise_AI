import { act, fireEvent, screen, waitFor } from "@testing-library/react";
import { http, HttpResponse } from "msw";

import { axeViolations } from "@/test/axe";
import { apiError, fakeBackend } from "@/test/fake-backend";
import { userWithRole } from "@/test/fixtures";
import { renderApp } from "@/test/render-app";
import { server } from "@/test/server";

import { startRecording } from "./recorder";

vi.mock("./recorder", () => ({ startRecording: vi.fn() }));

const cancel = vi.fn();
const finish = vi.fn();
const sent = vi.fn();
const mood = () => document.querySelector<SVGSVGElement>("svg.dottie")?.dataset.mood;
const box = () => screen.getByRole<HTMLTextAreaElement>("textbox", { name: "Ask NEXORA" });

/** The home screen, on a server that hears `text`. */
async function home({ text = "Revenue in Kochi?", available = true } = {}) {
  vi.stubGlobal("MediaRecorder", class {});
  Object.defineProperty(navigator, "mediaDevices", {
    configurable: true,
    value: { getUserMedia: vi.fn() },
  });
  fakeBackend({ signedInAs: userWithRole("admin") });
  server.use(
    http.get("*/api/v1/speech", () => HttpResponse.json({ available, max_seconds: 30 })),
    http.post("*/api/v1/speech/transcribe", ({ request }) => {
      sent(request.headers.get("Content-Type"));
      return HttpResponse.json({ text });
    }),
  );
  const app = renderApp("/");
  await screen.findByRole("textbox", { name: "Ask NEXORA" });
  return app;
}

const talk = () => screen.findByRole("button", { name: "Hold to talk" });
const stop = () => screen.findByRole("button", { name: "Stop listening" });

beforeEach(() => {
  vi.mocked(startRecording).mockReset().mockResolvedValue({ finish, cancel });
  finish.mockReset().mockResolvedValue("RIFF");
  cancel.mockReset();
  sent.mockReset();
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  Reflect.deleteProperty(navigator, "mediaDevices");
});

/** Time passes for the button without waiting for it. */
function later(ms: number) {
  const now = Date.now();
  vi.spyOn(Date, "now").mockReturnValue(now + ms);
}

describe("hold to talk", () => {
  it("puts what was said in the question box, and sends nothing", async () => {
    const { user, router } = await home();
    await user.type(box(), "Please:");
    const button = await talk();

    fireEvent.pointerDown(button, { button: 0 });
    await stop();
    expect(mood()).toBe("listening");
    expect(screen.getByText(/^Listening\./)).toBeInTheDocument();
    expect(await axeViolations()).toEqual([]);

    later(1000);
    fireEvent.pointerUp(button);
    await waitFor(() => expect(box()).toHaveValue("Please: Revenue in Kochi?"));
    expect(box()).toHaveFocus();
    expect(sent).toHaveBeenCalledExactlyOnceWith("audio/wav");
    expect(router.state.location.pathname).toBe("/");
    await talk();
  });

  it("listens after a tap until the next one", async () => {
    await home();
    const button = await talk();
    fireEvent.pointerDown(button, { button: 0 });
    fireEvent.pointerUp(button);
    fireEvent.click(button);
    await stop();
    expect(finish).not.toHaveBeenCalled();

    fireEvent.pointerDown(button, { button: 0 });
    fireEvent.pointerUp(button);
    fireEvent.click(button);
    await waitFor(() => expect(box()).toHaveValue("Revenue in Kochi?"));
    expect(startRecording).toHaveBeenCalledOnce();
  });

  it("works from the keyboard and for a plain click", async () => {
    await home();
    const button = await talk();
    fireEvent.keyDown(button, { key: " " });
    await stop();
    fireEvent.keyDown(button, { key: " ", repeat: true });
    later(1000);
    fireEvent.keyUp(button, { key: " " });
    await waitFor(() => expect(box()).toHaveValue("Revenue in Kochi?"));

    fireEvent.click(await talk());
    await stop();
    fireEvent.click(button);
    await waitFor(() => expect(finish).toHaveBeenCalledTimes(2));
  });

  it.each([
    ["Escape", (button: HTMLElement) => fireEvent.keyDown(button, { key: "Escape" })],
    ["an interrupted touch", (button: HTMLElement) => fireEvent.pointerCancel(button)],
    [
      "a hidden tab",
      () => {
        vi.spyOn(document, "hidden", "get").mockReturnValue(true);
        fireEvent(document, new Event("visibilitychange"));
      },
    ],
  ])("forgets the recording on %s", async (_name, interrupt) => {
    await home();
    const button = await talk();
    fireEvent.pointerDown(button, { button: 0 });
    await stop();
    interrupt(button);
    await talk();
    expect(cancel).toHaveBeenCalledOnce();
    expect(sent).not.toHaveBeenCalled();
    expect(mood()).toBe("hello");
  });

  it("turns the microphone off when the person leaves", async () => {
    const { router } = await home();
    fireEvent.pointerDown(await talk(), { button: 0 });
    await stop();
    await act(() => router.navigate({ to: "/account" }));
    expect(cancel).toHaveBeenCalledOnce();
  });

  it("stops by itself at the longest recording", async () => {
    await home();
    fireEvent.pointerDown(await talk(), { button: 0 });
    await stop();
    later(29_600);
    await waitFor(() => expect(finish).toHaveBeenCalledOnce());
  });

  it("says what is wrong when it can't listen", async () => {
    vi.mocked(startRecording).mockRejectedValue(new DOMException("", "NotAllowedError"));
    await home();
    fireEvent.pointerDown(await talk(), { button: 0 });
    expect((await screen.findAllByText(/The microphone is blocked/)).length).toBeGreaterThan(0);
    await talk();
  });

  it("says so when nothing was heard, or the server can't help", async () => {
    await home({ text: "" });
    const button = await talk();
    const say = async () => {
      fireEvent.click(await talk());
      await stop();
      fireEvent.click(button);
    };
    await say();
    expect((await screen.findAllByText(/Nothing heard/)).length).toBeGreaterThan(0);

    server.use(
      http.post("*/api/v1/speech/transcribe", () => apiError(503, "unavailable", "Type instead.")),
    );
    await say();
    expect((await screen.findAllByText(/Type instead\./)).length).toBeGreaterThan(0);
    expect(box()).toHaveValue("");
  });

  it("isn't offered when the server has no speech model", async () => {
    await home({ available: false });
    await act(() => new Promise((resolve) => setTimeout(resolve, 50)));
    expect(screen.queryByRole("button", { name: "Hold to talk" })).toBeNull();
  });
});
