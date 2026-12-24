import { act, screen, waitFor, within } from "@testing-library/react";

import { axeViolations } from "@/test/axe";
import { fakeBackend } from "@/test/fake-backend";
import { answerEvent, fakeChat } from "@/test/fake-chat";
import { DEVICE_VOICE, fakeSpeech, ONLINE_VOICE } from "@/test/fake-speech";
import { userWithRole } from "@/test/fixtures";
import { renderApp } from "@/test/render-app";

import { READ_ALOUD_STORAGE_KEY } from "./preference";
import { deviceVoice, stopSpeaking } from "./speech";

const mood = () => document.querySelector<SVGSVGElement>("svg.dottie")?.dataset.mood;

/** Ask one question, answered by one agent. */
async function answered(agent = "sales") {
  fakeBackend({ signedInAs: userWithRole("admin") });
  fakeChat({
    replies: [
      {
        frames: [
          { event: "conversation", data: { conversation_id: "c-new" } },
          { event: "plan", data: { strategy: "single", agents: [agent], execution_order: [] } },
          answerEvent({ answer: "Kochi sold **1,240** units.", agents: [agent] }),
        ],
      },
      { frames: [{ event: "conversation", data: { conversation_id: "c-new" } }], hold: true },
    ],
  });
  const app = renderApp("/");
  await app.user.type(await screen.findByRole("textbox", { name: "Ask NEXORA" }), "Sales?{Enter}");
  await screen.findByRole("button", { name: "Copy" });
  return app;
}

const turnOn = () => localStorage.setItem(READ_ALOUD_STORAGE_KEY, "on");
const button = (name: string | RegExp) => screen.findByRole("button", { name });

afterEach(() => {
  act(() => stopSpeaking());
  vi.unstubAllGlobals();
});

describe("reading an answer aloud", () => {
  it("is off until the person turns it on", async () => {
    fakeSpeech([DEVICE_VOICE]);
    await answered();
    expect(screen.queryByRole("button", { name: "Read aloud" })).toBeNull();
  });

  it("reads the answer when pressed, and never before", async () => {
    turnOn();
    const speech = fakeSpeech([ONLINE_VOICE, DEVICE_VOICE]);
    const { user } = await answered();
    expect(speech.queue).toEqual([]);

    await user.click(await button("Read aloud"));
    expect(speech.said()).toEqual(["Kochi sold 1240 units."]);
    expect(speech.queue[0]!.voice).toBe(DEVICE_VOICE);
    expect(mood()).toBe("speaking");
    expect(document.querySelector(".dottie-bubble")).toBeNull();
    expect(await axeViolations()).toEqual([]);

    await user.click(await button("Stop reading"));
    expect(speech.queue).toEqual([]);
    expect(mood()).toBe("delighted");

    await user.click(await button("Read aloud"));
    act(() => speech.finish());
    await button("Read aloud");
  });

  it("never uses a voice that sends the text away", async () => {
    turnOn();
    fakeSpeech([ONLINE_VOICE]);
    expect(deviceVoice()).toBeNull();
    await answered();
    expect(screen.queryByRole("button", { name: "Read aloud" })).toBeNull();
  });

  it("asks first when the answer is about people", async () => {
    turnOn();
    const speech = fakeSpeech([DEVICE_VOICE]);
    const { user } = await answered("hr");
    await user.click(await button("Read aloud"));
    expect(speech.queue).toEqual([]);
    expect(screen.getByText(/Others may hear it/)).toBeInTheDocument();

    await user.click(await button(/Read it\?/));
    expect(speech.queue).toHaveLength(1);
  });

  it("stops for a new question, and when the person leaves", async () => {
    turnOn();
    const speech = fakeSpeech([DEVICE_VOICE]);
    const { user, router } = await answered();
    await user.click(await button("Read aloud"));
    await user.type(screen.getByRole("textbox", { name: "Ask NEXORA" }), "And stock?{Enter}");
    await waitFor(() => expect(speech.queue).toEqual([]));

    await user.click(await button("Read aloud"));
    expect(speech.queue).toHaveLength(1);
    await act(() => router.navigate({ to: "/account" }));
    expect(speech.queue).toEqual([]);
  });

  it("says so when the voice fails", async () => {
    turnOn();
    const speech = fakeSpeech([DEVICE_VOICE]);
    const { user } = await answered();
    await user.click(await button("Read aloud"));
    act(() => speech.fail());
    expect((await screen.findAllByText(/Couldn’t read the answer aloud/)).length).toBeGreaterThan(
      0,
    );
    await button("Read aloud");
  });
});

describe("the Read aloud setting", () => {
  it("turns the button on, with a sample of the voice", async () => {
    const speech = fakeSpeech([DEVICE_VOICE]);
    fakeBackend({ signedInAs: userWithRole("admin") });
    const { user } = renderApp("/account");
    const setting = within(await screen.findByRole("region", { name: "Read aloud" }));
    expect(setting.getByRole("radio", { name: "Off" })).toBeChecked();

    await user.click(setting.getByRole("radio", { name: "On" }));
    expect(localStorage.getItem(READ_ALOUD_STORAGE_KEY)).toBe("on");
    await user.click(setting.getByRole("button", { name: "Hear the voice" }));
    expect(speech.queue.length).toBeGreaterThan(0);
    expect(await axeViolations()).toEqual([]);

    await user.click(setting.getByRole("radio", { name: "Off" }));
    expect(speech.queue).toEqual([]);
  });

  it("says when this browser has no voice of its own", async () => {
    turnOn();
    fakeSpeech([ONLINE_VOICE]);
    fakeBackend({ signedInAs: userWithRole("admin") });
    renderApp("/account");
    expect(await screen.findByText(/no English voice that works on your device/)).toBeVisible();
    expect(screen.queryByRole("button", { name: "Hear the voice" })).toBeNull();
  });
});
