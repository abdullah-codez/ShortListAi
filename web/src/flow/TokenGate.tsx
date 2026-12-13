import { ArrowRight, KeyRound } from "lucide-react";
import { useState } from "react";
import { setToken } from "../api/http";
import { Badge, Button, Card, Marker, Page } from "./ui";

/** Until Supabase sign-in lands (M5) the app takes a pasted token (`make dev-token`). */
export function TokenGate({ onSignedIn }: { onSignedIn: () => void }) {
  const [value, setValue] = useState("");
  return (
    <Page
      title="Sign in"
      lead={
        <>
          ShortListAI rewrites your resume for <Marker>one job at a time</Marker> and keeps the look
          of your PDF.
        </>
      }
    >
      <Card>
        <Badge tone="accent" icon={<KeyRound aria-hidden="true" className="h-3.5 w-3.5" />}>
          Development sign-in
        </Badge>
        <label className="mt-4 mb-1 block text-sm font-semibold" htmlFor="token">
          Sign-in token
        </label>
        <textarea
          id="token"
          spellCheck={false}
          aria-describedby="token-help"
          className="field h-28 w-full font-mono text-xs"
          value={value}
          onChange={(e) => {
            setValue(e.target.value);
          }}
        />
        <p id="token-help" className="mb-4 text-sm text-muted">
          On a development machine, run <code className="font-mono text-ink">make dev-token</code>{" "}
          and paste the line it prints.
        </p>
        <Button
          disabled={value.trim() === ""}
          onClick={() => {
            setToken(value.trim());
            onSignedIn();
          }}
        >
          Continue
          <ArrowRight aria-hidden="true" className="h-4 w-4" />
        </Button>
      </Card>
    </Page>
  );
}
