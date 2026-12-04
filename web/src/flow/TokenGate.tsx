import { useState } from "react";
import { setToken } from "../api/http";
import { Button, Page } from "./ui";

/** Until Supabase sign-in lands (M5) the app takes a pasted token (`make dev-token`). */
export function TokenGate({ onSignedIn }: { onSignedIn: () => void }) {
  const [value, setValue] = useState("");
  return (
    <Page title="Sign in">
      <p className="mb-3 text-sm text-slate-700">
        Paste your sign-in token. On a development machine, run <code>make dev-token</code> to get
        one.
      </p>
      <textarea
        aria-label="Sign-in token"
        className="mb-3 h-24 w-full rounded-md border border-slate-300 p-2 font-mono text-xs"
        value={value}
        onChange={(e) => {
          setValue(e.target.value);
        }}
      />
      <Button
        disabled={value.trim() === ""}
        onClick={() => {
          setToken(value.trim());
          onSignedIn();
        }}
      >
        Continue
      </Button>
    </Page>
  );
}
