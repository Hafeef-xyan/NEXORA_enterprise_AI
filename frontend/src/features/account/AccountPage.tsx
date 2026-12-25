import { Check, LogOut, MapPin, Minus } from "lucide-react";
import { useId, useState, type ReactNode } from "react";

import { branchName, heldBack, levelSummary } from "@/features/auth/branch-scope";
import { describedPermissions, roleLabel } from "@/features/auth/permissions";
import { session } from "@/features/auth/session";
import { useUser } from "@/features/auth/useSession";
import { useSignOut } from "@/features/auth/useSignOut";
import { DottieSetting } from "@/features/dottie/DottieSetting";
import { ReplayTour } from "@/features/tour/WelcomeTour";
import { ReadAloudSetting } from "@/features/voice/ReadAloudSetting";
import { toApiError } from "@/lib/api/errors";
import {
  Badge,
  Button,
  Dialog,
  DialogClose,
  DialogContent,
  DialogTrigger,
  Page,
  PageHeader,
  ThemeSwitcher,
  useToast,
} from "@/ui";

import { ChangePasswordForm } from "./ChangePasswordForm";

export function AccountPage() {
  const user = useUser();
  const permissions = describedPermissions(user);

  return (
    <Page title="Account">
      <PageHeader
        title="Account"
        description="Your profile, what your role allows, and your sessions."
      />

      <div className="mt-10">
        <Section
          title="Profile"
          description="From the company ERP. Ask an administrator to change it."
        >
          <dl className="grid grid-cols-[7rem_1fr] gap-x-6 gap-y-3 text-ui sm:grid-cols-[9rem_1fr]">
            <Row label="Username">{user.username}</Row>
            <Row label="Email">{user.email}</Row>
            <Row label="Role">
              {roleLabel(user.role)}{" "}
              <span className="font-mono text-caption text-ink-3">{user.role}</span>
            </Row>
            <Row label="Department">{user.department ?? "Not set"}</Row>
            <Row label="Branch">
              {user.branch_id === null
                ? "Not set"
                : (user.branch?.name ??
                  branchName(user.access, user.branch_id) ??
                  `Branch ${user.branch_id}`)}
            </Row>
          </dl>
        </Section>

        <Section
          title="What your role allows"
          description="The server checks every request against these, whatever the app shows."
        >
          {permissions.length === 0 ? (
            <p className="text-ui text-ink-2">Your account has no permissions yet.</p>
          ) : (
            <ul className="flex flex-col gap-3">
              {permissions.map(({ permission, description }) => {
                const limited = heldBack(user.access, permission);
                return (
                  <li
                    key={permission}
                    className={`flex gap-2.5 text-ui ${limited ? "text-ink-2" : "text-ink"}`}
                  >
                    {limited ? (
                      <Minus aria-hidden="true" className="mt-0.5 size-4 shrink-0 text-ink-3" />
                    ) : (
                      <Check aria-hidden="true" className="mt-0.5 size-4 shrink-0 text-brand" />
                    )}
                    <span>
                      {description}{" "}
                      <span className="font-mono text-caption whitespace-nowrap text-ink-3">
                        {permission}
                      </span>
                      {limited && (
                        <span className="block text-label text-ink-3">
                          Needs access to every branch, so it’s off for you.
                        </span>
                      )}
                    </span>
                  </li>
                );
              })}
            </ul>
          )}
        </Section>

        <Section
          title="Branch access"
          description="Answers and figures cover only these branches. The server applies this to every request."
        >
          <BranchAccessDetails />
        </Section>

        <Section title="Appearance" description="Saved in this browser.">
          <ThemeSwitcher />
        </Section>

        <Section
          title="Dottie"
          description="NEXORA’s character, the drop of ink. Saved in this browser."
        >
          <DottieSetting />
          <ReplayTour />
        </Section>

        <Section
          title="Read aloud"
          description="Uses only voices on your device, so answers are not sent anywhere to be read. Saved in this browser."
        >
          <ReadAloudSetting />
        </Section>

        <Section
          title="Password"
          description="Changing it signs you out everywhere, including here. Then sign in with the new one."
        >
          <ChangePasswordForm />
        </Section>

        <Section title="Sessions" description="Each browser or device you sign in on is a session.">
          <SessionActions />
        </Section>
      </div>
    </Page>
  );
}

function BranchAccessDetails() {
  const { access } = useUser();

  return (
    <div className="flex flex-col gap-4">
      <p className="text-ui text-ink">
        <span className="font-medium">{levelSummary(access)}</span>
        <span className="text-ink-3">
          {" "}
          ·{" "}
          {access.all_branches
            ? "every branch"
            : `${access.branches.length} ${access.branches.length === 1 ? "branch" : "branches"}`}
        </span>
      </p>
      {access.branches.length === 0 ? (
        <p className="text-ui text-ink-2">
          No branch is assigned yet, so questions about orders, stock or finance will find nothing.
          Ask an administrator to assign your branches.
        </p>
      ) : (
        <ul aria-label="Your branches" className="flex flex-wrap gap-2">
          {access.branches.map((branch) => (
            <li key={branch.id}>
              <Badge icon={<MapPin aria-hidden="true" />}>{branch.name}</Badge>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function Section({
  title,
  description,
  children,
}: {
  title: string;
  description?: string;
  children: ReactNode;
}) {
  const id = useId();
  return (
    <section
      aria-labelledby={id}
      className="grid gap-x-10 gap-y-4 border-t border-rule py-8 md:grid-cols-[13rem_1fr]"
    >
      <div>
        <h2 id={id} className="text-lead font-semibold text-ink">
          {title}
        </h2>
        {description && <p className="mt-1 text-label text-ink-3">{description}</p>}
      </div>
      <div className="min-w-0">{children}</div>
    </section>
  );
}

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <>
      <dt className="text-ink-3">{label}</dt>
      <dd className="min-w-0 break-words text-ink">{children}</dd>
    </>
  );
}

function SessionActions() {
  const signOut = useSignOut();
  const toast = useToast();
  const [signingOut, setSigningOut] = useState(false);
  const [endingAll, setEndingAll] = useState(false);

  async function signOutHere() {
    setSigningOut(true);
    await signOut();
    setSigningOut(false);
  }

  async function signOutEverywhere() {
    setEndingAll(true);
    try {
      // On success the session ends and the router leaves this page.
      await session.signOutEverywhere();
    } catch (error) {
      setEndingAll(false);
      toast({
        tone: "trouble",
        title: "Couldn’t sign out every device",
        description: toApiError(error).message,
      });
    }
  }

  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-ui text-ink-2">Sign out of NEXORA in this browser.</p>
        <Button
          icon={<LogOut aria-hidden="true" className="size-4" />}
          loading={signingOut}
          onClick={signOutHere}
        >
          Sign out
        </Button>
      </div>
      <div className="flex flex-wrap items-center justify-between gap-3 border-t border-rule pt-5">
        <p className="max-w-md text-ui text-ink-2">
          Lost a device, or signed in somewhere you shouldn’t have? End every session, this one
          included.
        </p>
        <Dialog>
          <DialogTrigger asChild>
            <Button variant="danger">Sign out every device</Button>
          </DialogTrigger>
          <DialogContent
            title="Sign out every device?"
            description="This ends every NEXORA session for your account, including this one. You’ll need to sign in again on each device."
            footer={
              <>
                <DialogClose asChild>
                  <Button>Cancel</Button>
                </DialogClose>
                <Button variant="danger" loading={endingAll} onClick={signOutEverywhere}>
                  Sign out every device
                </Button>
              </>
            }
          />
        </Dialog>
      </div>
    </div>
  );
}
