import { fireEvent, screen, waitFor, within } from "@testing-library/react";

import { axeViolations } from "@/test/axe";
import { fakeBackend } from "@/test/fake-backend";
import { fakeDocuments, libraryDocument } from "@/test/fake-documents";
import { userWithRole } from "@/test/fixtures";
import { renderApp } from "@/test/render-app";

const admin = userWithRole("admin");

// jsdom's FormData and File can't travel through Node's fetch, so an
// upload would fail before reaching the fake API. Node's own classes do,
// as a browser's would: its FormData is the class its fetch returns, its
// File comes from node:buffer (named at run time: the app's types don't
// include Node's).
beforeAll(async () => {
  const form = await new Response("a=1", {
    headers: { "content-type": "application/x-www-form-urlencoded" },
  }).formData();
  const buffer = "node:buffer";
  const { File: NodeFile } = (await import(/* @vite-ignore */ buffer)) as { File: typeof File };
  vi.stubGlobal("FormData", form.constructor);
  vi.stubGlobal("File", NodeFile);
});
afterAll(() => vi.unstubAllGlobals());

const pdf = (name: string, body = "%PDF-1.7 a policy") =>
  new File([body], name, { type: "application/pdf" });

const UPLOADED = libraryDocument("Travel Policy.pdf", {
  source_path: "uploads/company/Travel Policy.pdf",
  folder: "company",
  origin: "upload",
  size_bytes: 48_000,
  uploaded_by: "nikhil.nair.7",
  uploaded_at: "2026-12-16T10:00:00Z",
});

async function openDocuments(documents = [libraryDocument("Leave_Policy.pdf"), UPLOADED]) {
  fakeBackend({ signedInAs: admin });
  const fake = fakeDocuments({ documents });
  const view = renderApp("/admin/documents");
  await screen.findByRole("table", { name: "Documents, by folder" });
  return { ...view, fake };
}

function rows() {
  const table = screen.getByRole("table", { name: "Documents, by folder" });
  return within(table).getAllByRole("row").slice(1);
}

describe("the Documents screen", () => {
  it("lists library and uploaded documents with who can read them", async () => {
    const { container } = await openDocuments();

    expect(rows()).toHaveLength(2);
    const [library, uploaded] = rows();
    expect(library).toHaveTextContent("Leave_Policy.pdf");
    expect(library).toHaveTextContent("Library");
    expect(library).toHaveTextContent("Everyone who can search documents");
    // Library documents are managed in the secure folder, not here.
    expect(within(library!).queryByRole("button")).not.toBeInTheDocument();
    expect(uploaded).toHaveTextContent("Uploaded");
    expect(uploaded).toHaveTextContent("47 KB");
    expect(screen.getByText(/2 documents · 1 uploaded here/)).toBeInTheDocument();
    expect(await axeViolations(container)).toEqual([]);
  });

  it("filters to uploaded documents", async () => {
    const { user } = await openDocuments();

    await user.click(screen.getByRole("radio", { name: "Uploaded" }));

    expect(rows()).toHaveLength(1);
    expect(rows()[0]).toHaveTextContent("Travel Policy.pdf");
  });

  it("uploads a PDF into a folder and says who can read it", async () => {
    const { user, fake } = await openDocuments();

    await user.click(screen.getByRole("button", { name: "Upload document" }));
    const dialog = await screen.findByRole("dialog", { name: "Upload a document" });
    const upload = within(dialog).getByRole("button", { name: "Upload" });
    expect(upload).toBeDisabled();

    await user.upload(within(dialog).getByLabelText("PDF file"), pdf("Claims SOP.pdf"));
    await user.selectOptions(within(dialog).getByRole("combobox", { name: "Folder" }), "finance");
    expect(
      within(dialog).getByText("People with finance access will be able to read it."),
    ).toBeInTheDocument();
    await user.click(upload);

    expect(await screen.findByText("Claims SOP.pdf is searchable")).toBeInTheDocument();
    expect(fake.calls.uploads).toEqual([
      { name: "Claims SOP.pdf", folder: "finance", replace: false },
    ]);
    await waitFor(() => expect(rows()).toHaveLength(3));
  });

  it("refuses a file that isn't a PDF before sending it", async () => {
    const { user, fake } = await openDocuments();

    await user.click(screen.getByRole("button", { name: "Upload document" }));
    const dialog = await screen.findByRole("dialog", { name: "Upload a document" });
    // Past the picker's accept filter, as a drop would be.
    fireEvent.change(within(dialog).getByLabelText("PDF file"), {
      target: { files: [new File(["hello"], "notes.txt", { type: "text/plain" })] },
    });

    expect(within(dialog).getByRole("alert")).toHaveTextContent("Only PDF files can be uploaded.");
    expect(within(dialog).getByRole("button", { name: "Upload" })).toBeDisabled();
    expect(fake.calls.uploads).toEqual([]);
  });

  it("offers to replace a document with the same name", async () => {
    const { user, fake } = await openDocuments();

    await user.click(screen.getByRole("button", { name: "Upload document" }));
    const dialog = await screen.findByRole("dialog", { name: "Upload a document" });
    await user.upload(within(dialog).getByLabelText("PDF file"), pdf("Travel Policy.pdf"));
    await user.selectOptions(within(dialog).getByRole("combobox", { name: "Folder" }), "company");
    await user.click(within(dialog).getByRole("button", { name: "Upload" }));

    expect(
      await within(dialog).findByText("A document with this name is already there"),
    ).toBeInTheDocument();
    await user.click(within(dialog).getByRole("button", { name: "Replace it" }));

    expect(await screen.findByText("Travel Policy.pdf is searchable")).toBeInTheDocument();
    expect(fake.calls.uploads.map((u) => u.replace)).toEqual([false, true]);
  });

  it("shows the server's reason when a file is refused", async () => {
    const { user } = await openDocuments();

    await user.click(screen.getByRole("button", { name: "Upload document" }));
    const dialog = await screen.findByRole("dialog", { name: "Upload a document" });
    await user.upload(within(dialog).getByLabelText("PDF file"), pdf("Fake.pdf", "<html>"));
    await user.selectOptions(within(dialog).getByRole("combobox", { name: "Folder" }), "hr");
    await user.click(within(dialog).getByRole("button", { name: "Upload" }));

    expect(await within(dialog).findByText("It wasn’t uploaded")).toBeInTheDocument();
    expect(within(dialog).getByText("This file isn’t a PDF.")).toBeInTheDocument();
  });

  it("removes an uploaded document after confirming", async () => {
    const { user } = await openDocuments();

    await user.click(screen.getByRole("button", { name: "Remove Travel Policy.pdf" }));
    const dialog = await screen.findByRole("dialog", { name: "Remove this document?" });
    await user.click(within(dialog).getByRole("button", { name: "Remove document" }));

    expect(await screen.findByText("Travel Policy.pdf removed")).toBeInTheDocument();
    await waitFor(() => expect(rows()).toHaveLength(1));
  });

  it("says when there are no documents", async () => {
    fakeBackend({ signedInAs: admin });
    fakeDocuments();
    renderApp("/admin/documents");

    expect(await screen.findByRole("heading", { name: "No documents yet" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Upload document" })).toBeInTheDocument();
  });

  it("isn't offered to people who can't manage documents", async () => {
    fakeBackend({ signedInAs: userWithRole("hr") });
    renderApp("/admin/documents");

    expect(
      await screen.findByRole("heading", { name: /isn’t available for your role/ }),
    ).toBeInTheDocument();
  });
});
