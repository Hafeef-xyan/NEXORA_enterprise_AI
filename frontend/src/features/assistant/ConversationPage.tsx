import { Link, useNavigate, useParams } from "@tanstack/react-router";
import { Ellipsis, MessageSquareOff, Pencil, Trash2 } from "lucide-react";
import { useEffect, useId, useRef, useState, type FormEvent } from "react";

import { DottieBeside, DottieEmptyState } from "@/features/dottie/DottieSpots";
import { useListening } from "@/features/voice/listening";
import { stopSpeaking, useSpeaking } from "@/features/voice/speech";
import { ApiError } from "@/lib/api/errors";
import { useMediaQuery } from "@/lib/useMediaQuery";
import {
  Button,
  buttonClass,
  Dialog,
  DialogClose,
  DialogContent,
  Field,
  IconButton,
  Input,
  Menu,
  MenuContent,
  MenuItem,
  MenuTrigger,
  Notice,
  Skeleton,
  SkeletonText,
  useToast,
} from "@/ui";

import { AssistantLine } from "./AssistantLine";
import { chatStore } from "./chat-store";
import { ScopeNote } from "./ScopeNote";
import { Composer, type ComposerHandle } from "./Composer";
import { ComposerNotice } from "./ComposerNotice";
import { moodFor, runningAgents } from "./dottie-mood";
import {
  useConversations,
  useDeleteConversation,
  useMessages,
  useRenameConversation,
  useResume,
  useThread,
} from "./queries";
import { RunTrace } from "./RunTrace";
import { isSettled, isSmallTalk, type Turn } from "./turn";
import { TurnView, type Interrupt } from "./TurnView";
import { useAskFlow } from "./useAskFlow";

/** Wide enough for the run trace beside the thread (Tailwind xl). */
const WIDE = "(min-width: 80rem)";
/** Follow a streaming answer only when the reader is this close to the end. */
const FOLLOW_SLACK_PX = 160;

/** /conversations/$conversationId: keyed by id, so the composer's draft
 * and the selected trace never carry over to another conversation. */
export function ConversationRoute() {
  const { conversationId } = useParams({ strict: false }) as { conversationId: string };
  return <ConversationScreen key={conversationId} conversationId={conversationId} />;
}

const isClarification = (turn: Turn | undefined) =>
  turn?.answer?.interrupt?.type === "clarification";

/** Turns with something to show in the run trace: not small talk or a
 * bare clarifying question, which ran no agents. */
const hasRunTrace = (turn: Turn) =>
  (turn.live || turn.strategy !== null) &&
  !isSmallTalk(turn) &&
  !(isClarification(turn) && turn.lanes.length === 0);

function nearBottom(): boolean {
  const { scrollTop, scrollHeight, clientHeight } = document.documentElement;
  return scrollHeight - (scrollTop + clientHeight) < FOLLOW_SLACK_PX;
}

function ConversationScreen({ conversationId }: { conversationId: string }) {
  const messages = useMessages(conversationId);
  const conversations = useConversations();
  const thread = useThread(conversationId, messages.data);
  const { draft, setDraft, send, rejection, notice, dismiss, waitSeconds } =
    useAskFlow(conversationId);
  const resume = useResume();
  const wide = useMediaQuery(WIDE);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const composerRef = useRef<ComposerHandle | null>(null);

  const title =
    conversations.data?.find((entry) => entry.id === conversationId)?.title ??
    thread?.[0]?.question ??
    "Conversation";
  const runningTurn = thread?.find((turn) => turn.live && !isSettled(turn));
  const traced = thread?.filter(hasRunTrace) ?? [];
  const selected = traced.find((turn) => turn.id === selectedId) ?? traced.at(-1);

  // Follow the newest turn: jump to it when it is asked, and keep the
  // streaming answer in view while the reader stays at the end.
  const last = thread?.at(-1);
  const lastId = last?.id;
  // The server refused the next message because the last question waits
  // on a contact-details choice this tab never saw (asked elsewhere, or
  // before a reload).
  const awaiting: Interrupt | null =
    rejection?.code === "conflict"
      ? { type: "confirm_sensitive", message: rejection.message }
      : null;
  const replyExpected = last?.phase === "paused" && isClarification(last);
  // Changes whenever the newest turn grows or moves on: a pause card
  // can appear with the same text length as the draft it replaces.
  const lastShape = `${last?.phase}:${
    (last?.draft.length ?? 0) + (last?.answer?.answer.length ?? 0) + (last?.lanes.length ?? 0)
  }`;
  const following = useRef(true);
  useEffect(() => {
    following.current = true;
    window.scrollTo({ top: document.documentElement.scrollHeight });
  }, [lastId]);
  useEffect(() => {
    const onScroll = () => {
      following.current = nearBottom();
    };
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);
  useEffect(() => {
    if (following.current) window.scrollTo({ top: document.documentElement.scrollHeight });
  }, [lastShape]);

  // While a turn runs she follows it, even if it is not the last one.
  const scene = runningTurn ?? last;
  const speaking = useSpeaking() !== null;
  const hearing = useListening();
  // A new question gets silence.
  const runningId = runningTurn?.id;
  useEffect(() => {
    if (runningId) stopSpeaking();
  }, [runningId]);
  const mood = moodFor({
    turn: scene,
    draft,
    notice,
    waitSeconds,
    awaitingChoice: awaiting !== null,
    speaking,
    hearing,
  });

  function submit(question: string) {
    send(question);
    setSelectedId(null);
  }

  function retry(question: string) {
    send(question, { retry: true });
    setSelectedId(null);
  }

  function decide(turn: Turn, approve: boolean) {
    dismiss();
    resume(turn, approve);
  }

  if (messages.isError) {
    return <ConversationError error={messages.error} onRetry={() => void messages.refetch()} />;
  }

  return (
    <div className="flex min-h-[calc(100dvh-3.5rem)] lg:min-h-dvh">
      <title>{`${title} · NEXORA`}</title>
      <div className="flex min-w-0 flex-1 flex-col">
        <div className="mx-auto w-full max-w-3xl flex-1 px-5 pt-8 pb-10 sm:px-8 lg:px-10">
          <header className="flex items-start justify-between gap-4 border-b border-rule pb-4">
            {thread ? (
              <h1 className="min-w-0 text-label font-medium text-ink-3 [overflow-wrap:anywhere]">
                {title}
              </h1>
            ) : (
              <Skeleton className="h-4 w-1/2" />
            )}
            <ConversationActions conversationId={conversationId} title={title} />
          </header>

          {!thread ? (
            <div aria-busy="true" className="mt-8 flex flex-col gap-4">
              <span className="sr-only">Loading the conversation</span>
              <Skeleton className="h-6 w-3/4" />
              <SkeletonText lines={4} />
            </div>
          ) : thread.length === 0 ? (
            <p className="mt-8 text-ui text-ink-3">No questions yet. Ask one below.</p>
          ) : (
            <ol className="mt-8 flex flex-col gap-12">
              {thread.map((turn, index) => (
                <li key={turn.id}>
                  <TurnView
                    turn={turn}
                    sidePanel={wide}
                    selected={selected?.id === turn.id}
                    onSelect={() => setSelectedId(turn.id)}
                    latest={index === thread.length - 1}
                    isReply={isClarification(thread[index - 1])}
                    awaiting={awaiting}
                    onRetry={runningTurn ? undefined : () => retry(turn.question)}
                    onDecide={(approve) => decide(turn, approve)}
                    onReply={() => composerRef.current?.focus()}
                  />
                </li>
              ))}
            </ol>
          )}
        </div>

        <div className="sticky bottom-0 border-t border-rule bg-bg/95 backdrop-blur-sm">
          <div className="mx-auto flex w-full max-w-3xl flex-col gap-3 px-5 py-3 sm:px-8 lg:px-10">
            {notice && (
              <ComposerNotice error={notice} waitSeconds={waitSeconds} onDismiss={dismiss} />
            )}
            <DottieBeside
              mood={mood}
              agents={runningAgents(scene)}
              errand={scene?.live ? scene : undefined}
              says={
                <AssistantLine
                  thread={thread}
                  turn={scene}
                  draft={draft}
                  blocked={notice !== null || awaiting !== null || speaking || hearing}
                />
              }
            >
              <Composer
                ref={composerRef}
                value={draft}
                onChange={setDraft}
                onSubmit={submit}
                running={Boolean(runningTurn)}
                onStop={() => runningTurn && chatStore.stop(runningTurn.id)}
                waitSeconds={waitSeconds}
                placeholder={replyExpected ? "Your reply…" : undefined}
                autoFocus
              />
            </DottieBeside>
            <ScopeNote />
          </div>
        </div>
      </div>

      {wide && (
        <aside
          aria-label="Run trace panel"
          className="sticky top-0 h-dvh w-80 shrink-0 overflow-y-auto border-l border-rule bg-bg px-5 py-8"
        >
          {selected ? (
            <TracePanel turn={selected} />
          ) : (
            <p className="text-label text-ink-3">
              The run trace shows which agents answered each question, how long they took and the
              documents cited.
            </p>
          )}
        </aside>
      )}
    </div>
  );
}

function TracePanel({ turn }: { turn: Turn }) {
  return (
    <div className="flex flex-col gap-3">
      <p className="line-clamp-3 text-label text-ink-3">{turn.question}</p>
      <RunTrace turn={turn} />
    </div>
  );
}

const TITLE_MAX = 200;

function ConversationActions({ conversationId, title }: { conversationId: string; title: string }) {
  const [confirming, setConfirming] = useState(false);
  const [renaming, setRenaming] = useState(false);
  const formId = useId();
  const [draft, setDraft] = useState(title);
  const rename = useRenameConversation();
  const remove = useDeleteConversation();
  const navigate = useNavigate();
  const toast = useToast();

  function confirmDelete() {
    remove.mutate(conversationId, {
      onSuccess: () => {
        setConfirming(false);
        toast({ title: "Conversation deleted", tone: "good" });
        void navigate({ to: "/" });
      },
      onError: (error) =>
        toast({
          title: "Couldn’t delete the conversation",
          description: error.message,
          tone: "trouble",
        }),
    });
  }

  const tidy = draft.split(/\s+/).filter(Boolean).join(" ");

  function saveTitle(event: FormEvent) {
    event.preventDefault();
    if (!tidy || tidy === title) {
      setRenaming(false);
      return;
    }
    rename.mutate(
      { conversationId, title: tidy },
      {
        onSuccess: () => {
          setRenaming(false);
          toast({ title: "Conversation renamed", tone: "good" });
        },
        onError: (error) =>
          toast({
            title: "Couldn’t rename the conversation",
            description: error.message,
            tone: "trouble",
          }),
      },
    );
  }

  return (
    <>
      <Menu>
        <MenuTrigger asChild>
          <IconButton
            label="Conversation actions"
            size="sm"
            icon={<Ellipsis aria-hidden="true" className="size-4" />}
          />
        </MenuTrigger>
        <MenuContent align="end">
          <MenuItem
            icon={<Pencil aria-hidden="true" className="size-4" />}
            onSelect={() => {
              setDraft(title);
              setRenaming(true);
            }}
          >
            Rename
          </MenuItem>
          <MenuItem
            icon={<Trash2 aria-hidden="true" className="size-4" />}
            onSelect={() => setConfirming(true)}
            tone="trouble"
          >
            Delete conversation
          </MenuItem>
        </MenuContent>
      </Menu>

      <Dialog open={renaming} onOpenChange={setRenaming}>
        <DialogContent
          title="Rename conversation"
          description="The new name shows in your conversation list. Only you see it."
          footer={
            <>
              <DialogClose asChild>
                <Button>Cancel</Button>
              </DialogClose>
              <Button
                type="submit"
                form={formId}
                variant="primary"
                loading={rename.isPending}
                disabled={!tidy}
              >
                Save
              </Button>
            </>
          }
        >
          <form id={formId} onSubmit={saveTitle} className="pt-1 pb-2">
            <Field label="Name" error={tidy ? undefined : "Give the conversation a name."}>
              <Input
                value={draft}
                onChange={(event) => setDraft(event.target.value)}
                maxLength={TITLE_MAX}
                autoFocus
                onFocus={(event) => event.currentTarget.select()}
              />
            </Field>
          </form>
        </DialogContent>
      </Dialog>

      <Dialog open={confirming} onOpenChange={setConfirming}>
        <DialogContent
          title="Delete this conversation?"
          description={`“${title}” and its answers will be removed. This can’t be undone. Ratings you gave stay with the administrators.`}
          footer={
            <>
              <DialogClose asChild>
                <Button>Cancel</Button>
              </DialogClose>
              <Button variant="danger" loading={remove.isPending} onClick={confirmDelete}>
                Delete conversation
              </Button>
            </>
          }
        />
      </Dialog>
    </>
  );
}

function ConversationError({ error, onRetry }: { error: Error; onRetry: () => void }) {
  const notFound = error instanceof ApiError && error.code === "not_found";
  return (
    <div className="mx-auto w-full max-w-3xl px-5 py-10 sm:px-8 lg:px-10">
      <title>{`${notFound ? "Conversation not found" : "Conversation"} · NEXORA`}</title>
      {notFound ? (
        <DottieEmptyState
          mood="curious"
          icon={<MessageSquareOff aria-hidden="true" />}
          title="This conversation doesn’t exist"
          description="It may have been deleted, or it belongs to another account."
          action={
            <Link to="/" className={buttonClass({ variant: "primary" })}>
              Start a new conversation
            </Link>
          }
        />
      ) : (
        <Notice
          tone="trouble"
          title="Couldn’t load this conversation"
          requestId={error instanceof ApiError ? error.requestId : null}
          action={
            <Button size="sm" onClick={onRetry}>
              Try again
            </Button>
          }
        >
          {error.message}
        </Notice>
      )}
    </div>
  );
}
