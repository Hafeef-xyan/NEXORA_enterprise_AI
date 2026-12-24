import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";

import { axeViolations } from "@/test/axe";
import { fakeBackend } from "@/test/fake-backend";
import { answerEvent, fakeChat, type Frame } from "@/test/fake-chat";
import { userWithRole } from "@/test/fixtures";
import { renderApp } from "@/test/render-app";

import { DottieBeside } from "./DottieSpots";
import { LINES } from "./lines";
import { DOTTIE_STORAGE_KEY } from "./preference";

const dotties = () => [...document.querySelectorAll<SVGSVGElement>("svg.dottie")];
const moods = () => dotties().map((svg) => svg.dataset.mood);

const START: Frame[] = [
  { event: "conversation", data: { conversation_id: "c-new" } },
  { event: "plan", data: { strategy: "single", agents: ["sales"], execution_order: [] } },
];

async function ask() {
  const app = renderApp("/");
  await app.user.type(await screen.findByRole("textbox", { name: "Ask NEXORA" }), "Top sellers?");
  return app;
}

describe("Dottie on the assistant's screens", () => {
  it("greets, listens, then follows the answer beside the question box", async () => {
    fakeBackend({ signedInAs: userWithRole("admin") });
    fakeChat({ replies: [{ frames: START, hold: true }] });
    const { user } = renderApp("/");
    const composer = await screen.findByRole("textbox", { name: "Ask NEXORA" });
    expect(moods()).toEqual(["hello"]);

    await user.type(composer, "Top sellers?");
    expect(moods()).toEqual(["listening"]);

    await user.keyboard("{Enter}");
    await screen.findByRole("heading", { name: "Top sellers?", level: 2 });
    await waitFor(() => expect(moods()).toEqual(["working"]));
    // What she acts out is also there in words.
    expect(screen.getAllByText(/Sales is working/).length).toBeGreaterThan(0);
  });

  it("is delighted with a finished answer", async () => {
    fakeBackend({ signedInAs: userWithRole("admin") });
    fakeChat({ replies: [{ frames: [...START, answerEvent({ agents: ["sales"] })] }] });
    const { user } = await ask();
    await user.keyboard("{Enter}");
    await screen.findByText("Done.");
    await waitFor(() => expect(moods()).toEqual(["delighted"]));
  });

  it("waves back at small talk, which shows no run trace or rating", async () => {
    fakeBackend({ signedInAs: userWithRole("admin") });
    const reply = answerEvent({ answer: "Hello to you.", strategy: "small_talk" });
    fakeChat({ replies: [{ frames: [START[0]!, reply] }] });
    const { user } = await ask();
    await user.keyboard("{Enter}");
    const article = (await screen.findByText("Hello to you.")).closest("article")!;
    await waitFor(() => expect(moods()).toEqual(["hello"]));
    expect(within(article).queryByRole("button")).toBeNull();
  });

  it("shows only a still face when quiet", async () => {
    localStorage.setItem(DOTTIE_STORAGE_KEY, "quiet");
    fakeBackend({ signedInAs: userWithRole("admin") });
    fakeChat();
    renderApp("/");
    await screen.findByRole("textbox", { name: "Ask NEXORA" });
    expect(dotties()).toHaveLength(1);
    expect(dotties()[0]).toHaveAttribute("data-size", "peek");
    expect(dotties()[0]).toHaveAttribute("data-still");
  });

  it("is firm where the role stops, and the page keeps its icon without her", async () => {
    fakeBackend({ signedInAs: userWithRole("sales") });
    const { unmount } = renderApp("/admin/audit");
    await screen.findByRole("heading", { name: /isn’t available for your role/ });
    expect(moods()).toEqual(["firm"]);
    unmount();

    localStorage.setItem(DOTTIE_STORAGE_KEY, "off");
    renderApp("/admin/audit");
    const title = await screen.findByRole("heading", { name: /isn’t available for your role/ });
    expect(dotties()).toHaveLength(0);
    expect(title.parentElement!.querySelector("svg")).toBeInTheDocument();
  });
});

describe("Dottie's lines", () => {
  const bubble = () => document.querySelector(".dottie-bubble");

  /** A screen wide enough for all of her. */
  function wide() {
    const real = window.matchMedia;
    vi.spyOn(window, "matchMedia").mockImplementation((query) => ({
      ...real(query),
      matches: query === "(min-width: 40rem)",
    }));
  }
  afterEach(() => vi.restoreAllMocks());

  it("speaks beside the question box, outside the answer and unheard by screen readers", async () => {
    wide();
    fakeBackend({ signedInAs: userWithRole("admin") });
    fakeChat({ replies: [{ frames: [...START, answerEvent({ agents: ["sales"] })] }] });
    const { user } = await ask();
    expect(bubble()).toHaveClass("invisible"); // her hello, while typing
    await user.keyboard("{Enter}");

    const answer = (await screen.findByText("Done.")).closest("article")!;
    await waitFor(() => expect(LINES.done).toContain(bubble()?.textContent));
    expect(bubble()).toHaveAttribute("aria-hidden", "true");
    expect(answer).not.toContainElement(bubble() as HTMLElement);
    expect(await axeViolations()).toEqual([]);
  });

  it("says nothing beside an HR answer", async () => {
    wide();
    fakeBackend({ signedInAs: userWithRole("admin") });
    const plan = { strategy: "single", agents: ["hr"], execution_order: [] };
    fakeChat({
      replies: [
        { frames: [START[0]!, { event: "plan", data: plan }, answerEvent({ agents: ["hr"] })] },
      ],
    });
    const { user } = await ask();
    await user.keyboard("{Enter}");
    await screen.findByText("Done.");
    await waitFor(() => expect(moods()).toEqual(["listening"]));
    expect(bubble()).toBeNull();
  });

  it.each(["quiet", "off"])("says nothing when %s", async (mode) => {
    wide();
    localStorage.setItem(DOTTIE_STORAGE_KEY, mode);
    fakeBackend({ signedInAs: userWithRole("admin") });
    fakeChat({ replies: [{ frames: START, hold: true }] });
    const { user } = await ask();
    expect(bubble()).toBeNull();
    await user.keyboard("{Enter}");
    await screen.findAllByText(/Sales is working/);
    expect(bubble()).toBeNull();
  });
});

describe("the Dottie setting", () => {
  it("is on the account page, is remembered, and Off removes her", async () => {
    fakeBackend({ signedInAs: userWithRole("admin") });
    fakeChat();
    const { user, router } = renderApp("/account");
    const setting = within(await screen.findByRole("region", { name: "Dottie" }));
    expect(setting.getByRole("radio", { name: "Full" })).toBeChecked();

    await user.click(setting.getByRole("radio", { name: "Off" }));
    expect(setting.getByText(/She doesn’t appear/)).toBeInTheDocument();
    expect(localStorage.getItem(DOTTIE_STORAGE_KEY)).toBe("off");
    expect(await axeViolations()).toEqual([]);

    await act(() => router.navigate({ to: "/" }));
    await screen.findByRole("textbox", { name: "Ask NEXORA" });
    expect(dotties()).toHaveLength(0);
  });
});

describe("dozing", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("nods off when nothing happens, and any key wakes her", () => {
    render(<DottieBeside mood="delighted">box</DottieBeside>);
    act(() => vi.advanceTimersByTime(3 * 60_000));
    expect(moods()).toEqual(["dozing"]);
    fireEvent.keyDown(window, { key: "a" });
    expect(moods()).toEqual(["delighted"]);
  });

  it("stays awake while an answer waits on the person", () => {
    render(<DottieBeside mood="curious">box</DottieBeside>);
    act(() => vi.advanceTimersByTime(10 * 60_000));
    expect(moods()).toEqual(["curious"]);
  });
});
