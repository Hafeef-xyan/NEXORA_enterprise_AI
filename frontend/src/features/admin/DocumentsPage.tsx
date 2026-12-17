import { FileStack, FileText, FileUp, Trash2, Upload } from "lucide-react";
import { useId, useRef, useState, type DragEvent, type FormEvent } from "react";

import { ApiError } from "@/lib/api/errors";
import { cx } from "@/lib/cx";
import {
  Badge,
  Button,
  Dialog,
  DialogClose,
  DialogContent,
  EmptyState,
  Field,
  IconButton,
  Notice,
  Page,
  PageHeader,
  SegmentedControl,
  Select,
  Skeleton,
  TBody,
  THead,
  Table,
  Td,
  Th,
  Tr,
  useToast,
} from "@/ui";

import { formatEventTime, formatFullTime } from "./audit";
import {
  fileProblem,
  folderLabel,
  formatBytes,
  readersLabel,
  useDocumentLibrary,
  useRemoveDocument,
  useUploadDocument,
  type DocumentFolder,
  type LibraryDocument,
} from "./documents";

type Shown = "all" | "upload" | "library";

export function DocumentsPage() {
  const library = useDocumentLibrary();
  const [shown, setShown] = useState<Shown>("all");
  const documents = library.data?.documents ?? [];
  const uploaded = documents.filter((d) => d.origin === "upload").length;
  const visible = shown === "all" ? documents : documents.filter((d) => d.origin === shown);

  return (
    <Page title="Documents" width="wide">
      <PageHeader
        eyebrow="Admin"
        title="Documents"
        description="Everything document search and the assistant read from. An uploaded PDF is searchable as soon as it’s added; its folder decides who can read it."
        actions={
          library.data && (
            <UploadDialog folders={library.data.folders} maxMb={library.data.max_upload_mb} />
          )
        }
      />

      {library.isPending ? (
        <LoadingTable />
      ) : library.isError ? (
        <Notice
          className="mt-8"
          tone="trouble"
          title="Documents didn’t load"
          requestId={library.error.requestId}
          action={
            <Button size="sm" onClick={() => void library.refetch()}>
              Try again
            </Button>
          }
        >
          {library.error.message}
        </Notice>
      ) : documents.length === 0 ? (
        <EmptyState
          className="mt-8 rounded-lg border border-dashed border-rule-strong"
          icon={<FileStack aria-hidden="true" />}
          title="No documents yet"
          description="Upload a policy or procedure as a PDF, or provision the document library, and it will appear here."
        />
      ) : (
        <>
          <div className="mt-8 flex flex-wrap items-center justify-between gap-3">
            <SegmentedControl
              label="Documents shown"
              value={shown}
              onChange={setShown}
              options={[
                { value: "all", label: "All" },
                { value: "upload", label: "Uploaded" },
                { value: "library", label: "Library" },
              ]}
            />
            <p className="text-label text-ink-3">
              {documents.length} {documents.length === 1 ? "document" : "documents"} · {uploaded}{" "}
              uploaded here
            </p>
          </div>
          <div className="mt-4">
            {visible.length === 0 ? (
              <p className="rounded-lg border border-dashed border-rule-strong px-4 py-8 text-center text-ui text-ink-3">
                {shown === "upload"
                  ? "Nothing has been uploaded here yet."
                  : "The provisioned library is empty."}
              </p>
            ) : (
              <DocumentTable documents={visible} />
            )}
          </div>
        </>
      )}
    </Page>
  );
}

function DocumentTable({ documents }: { documents: LibraryDocument[] }) {
  return (
    <Table density="compact" caption="Documents, by folder">
      <THead>
        <Tr>
          <Th>Document</Th>
          <Th className="hidden w-64 md:table-cell">Who can read it</Th>
          <Th className="hidden w-56 sm:table-cell">Added</Th>
          <Th className="w-12">
            <span className="sr-only">Actions</span>
          </Th>
        </Tr>
      </THead>
      <TBody>
        {documents.map((document) => (
          <Tr key={document.source_path}>
            <Td className="max-w-0">
              <span className="flex min-w-0 items-center gap-2">
                <FileText aria-hidden="true" className="size-4 shrink-0 text-ink-3" />
                <span className="truncate font-medium text-ink">{document.document_name}</span>
              </span>
              <span className="mt-0.5 block truncate pl-6 text-label text-ink-3">
                {folderLabel(document.folder)}
                {document.pages
                  ? ` · ${document.pages} ${document.pages === 1 ? "page" : "pages"}`
                  : ""}
                {document.size_bytes ? ` · ${formatBytes(document.size_bytes)}` : ""}
                <span className="md:hidden"> · {readersLabel(document.required_permission)}</span>
              </span>
              <span className="mt-0.5 block truncate pl-6 text-label text-ink-3 sm:hidden">
                {document.origin === "upload"
                  ? `Uploaded by ${document.uploaded_by ?? "an administrator"}`
                  : "Library"}
              </span>
            </Td>
            <Td className="hidden max-w-0 md:table-cell">
              <span className="block truncate text-ink-2">
                {readersLabel(document.required_permission)}
              </span>
            </Td>
            <Td className="hidden max-w-0 sm:table-cell">
              {document.origin === "upload" ? (
                <>
                  <Badge tone="brand">Uploaded</Badge>
                  {document.uploaded_at && (
                    <span
                      className="mt-1 hidden truncate text-label text-ink-3 sm:block"
                      title={formatFullTime(document.uploaded_at)}
                    >
                      {document.uploaded_by} · {formatEventTime(document.uploaded_at)}
                    </span>
                  )}
                </>
              ) : (
                <>
                  <Badge>Library</Badge>
                  <span className="mt-1 hidden truncate text-label text-ink-3 sm:block">
                    From the secure folder
                  </span>
                </>
              )}
            </Td>
            <Td className="text-right">
              {document.origin === "upload" && <RemoveDocument document={document} />}
            </Td>
          </Tr>
        ))}
      </TBody>
    </Table>
  );
}

function RemoveDocument({ document }: { document: LibraryDocument }) {
  const [open, setOpen] = useState(false);
  const remove = useRemoveDocument();
  const toast = useToast();

  function confirm() {
    remove.mutate(document.source_path, {
      onSuccess: () => {
        setOpen(false);
        toast({ tone: "good", title: `${document.document_name} removed` });
      },
    });
  }

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        setOpen(next);
        if (!next) remove.reset();
      }}
    >
      <IconButton
        label={`Remove ${document.document_name}`}
        size="sm"
        icon={<Trash2 aria-hidden="true" />}
        onClick={() => setOpen(true)}
      />
      <DialogContent
        title="Remove this document?"
        description={`${document.document_name} will no longer be searched or used in answers, and the uploaded file is deleted. Answers already given keep their text.`}
        footer={
          <>
            <DialogClose asChild>
              <Button>Cancel</Button>
            </DialogClose>
            <Button variant="danger" loading={remove.isPending} onClick={confirm}>
              Remove document
            </Button>
          </>
        }
      >
        {remove.isError && (
          <Notice tone="trouble" title="It wasn’t removed" requestId={remove.error.requestId}>
            {remove.error.message}
          </Notice>
        )}
      </DialogContent>
    </Dialog>
  );
}

function UploadDialog({ folders, maxMb }: { folders: DocumentFolder[]; maxMb: number }) {
  const [open, setOpen] = useState(false);
  const [file, setFile] = useState<File | null>(null);
  const [folder, setFolder] = useState("");
  const [dragging, setDragging] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const formId = useId();
  const upload = useUploadDocument();
  const toast = useToast();

  const problem = file ? fileProblem(file, maxMb) : null;
  const clash = upload.error instanceof ApiError && upload.error.status === 409;
  const chosen = folders.find((entry) => entry.folder === folder);

  function reset() {
    setFile(null);
    setFolder("");
    upload.reset();
  }

  function choose(files: FileList | null) {
    setFile(files?.[0] ?? null);
    upload.reset();
  }

  function send(replace: boolean) {
    if (!file || problem || !folder) return;
    upload.mutate(
      { file, folder, replace },
      {
        onSuccess: (document) => {
          setOpen(false);
          reset();
          toast({
            tone: "good",
            title: `${document.document_name} is searchable`,
            description: `${folderLabel(document.folder)} · ${document.pages} ${document.pages === 1 ? "page" : "pages"}`,
          });
        },
      },
    );
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    send(false);
  }

  function drop(event: DragEvent) {
    event.preventDefault();
    setDragging(false);
    choose(event.dataTransfer.files);
  }

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (upload.isPending) return;
        setOpen(next);
        if (!next) reset();
      }}
    >
      <Button variant="primary" icon={<Upload aria-hidden="true" />} onClick={() => setOpen(true)}>
        Upload document
      </Button>
      <DialogContent
        title="Upload a document"
        description="A PDF with selectable text. It’s indexed straight away, which takes a few seconds."
        footer={
          <>
            <DialogClose asChild>
              <Button disabled={upload.isPending}>Cancel</Button>
            </DialogClose>
            <Button
              type="submit"
              form={formId}
              variant="primary"
              loading={upload.isPending}
              disabled={!file || Boolean(problem) || !folder || clash}
            >
              {upload.isPending ? "Uploading and indexing" : "Upload"}
            </Button>
          </>
        }
      >
        <form id={formId} onSubmit={submit} className="flex flex-col gap-4">
          <div>
            <input
              ref={input}
              type="file"
              accept="application/pdf,.pdf"
              className="sr-only"
              aria-label="PDF file"
              tabIndex={-1}
              onChange={(event) => choose(event.target.files)}
            />
            <button
              type="button"
              onClick={() => input.current?.click()}
              onDragOver={(event) => {
                event.preventDefault();
                setDragging(true);
              }}
              onDragLeave={() => setDragging(false)}
              onDrop={drop}
              className={cx(
                "flex w-full flex-col items-center gap-1.5 rounded-lg border border-dashed px-4 py-6 text-center transition-colors",
                "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand",
                dragging
                  ? "border-brand bg-brand-soft"
                  : problem
                    ? "border-trouble"
                    : "border-rule-strong hover:border-brand hover:bg-sunken",
              )}
            >
              <FileUp aria-hidden="true" className="size-5 text-ink-3" />
              {file ? (
                <>
                  <span className="max-w-full truncate text-ui font-medium text-ink">
                    {file.name}
                  </span>
                  <span className="text-label text-ink-3">
                    {formatBytes(file.size)} · Choose another file
                  </span>
                </>
              ) : (
                <>
                  <span className="text-ui font-medium text-ink">Choose a PDF</span>
                  <span className="text-label text-ink-3">or drop it here · up to {maxMb} MB</span>
                </>
              )}
            </button>
            {problem && (
              <p role="alert" className="mt-1.5 text-label text-trouble">
                {problem}
              </p>
            )}
          </div>

          <Field
            label="Folder"
            hint={
              chosen
                ? `${readersLabel(chosen.required_permission)} will be able to read it.`
                : "The folder decides who can read the document."
            }
          >
            <Select
              value={folder}
              onChange={(event) => {
                setFolder(event.target.value);
                upload.reset();
              }}
            >
              <option value="" disabled>
                Choose a folder
              </option>
              {folders.map((entry) => (
                <option key={entry.folder} value={entry.folder}>
                  {folderLabel(entry.folder)}
                </option>
              ))}
            </Select>
          </Field>

          {clash && (
            <Notice
              tone="attention"
              title="A document with this name is already there"
              action={
                <Button size="sm" loading={upload.isPending} onClick={() => send(true)}>
                  Replace it
                </Button>
              }
            >
              Replacing it re-indexes the new version; the old one stops being searched. Or rename
              your file and upload it again.
            </Notice>
          )}
          {upload.isError && !clash && (
            <Notice tone="trouble" title="It wasn’t uploaded" requestId={upload.error.requestId}>
              {upload.error.message}
            </Notice>
          )}
        </form>
      </DialogContent>
    </Dialog>
  );
}

function LoadingTable() {
  return (
    <div role="status" className="mt-8 rounded-lg border border-rule bg-surface">
      <span className="sr-only">Loading documents</span>
      {Array.from({ length: 6 }, (_, index) => (
        <div
          key={index}
          className="flex items-center gap-6 border-b border-rule px-3 py-3.5 last:border-b-0"
        >
          <div className="flex flex-1 flex-col gap-1.5">
            <Skeleton className="h-3.5 w-48" />
            <Skeleton className="h-3 w-32" />
          </div>
          <Skeleton className="hidden h-3.5 w-40 md:block" />
          <Skeleton className="h-5 w-20 rounded-full" />
        </div>
      ))}
    </div>
  );
}
