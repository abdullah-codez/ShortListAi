import { Suspense, lazy, useState } from "react";
import { getToken } from "./api/http";
import { Home } from "./flow/Home";
import { JdForm } from "./flow/JdForm";
import { Progress } from "./flow/Progress";
import { ReviewScreen } from "./flow/Review";
import { TokenGate } from "./flow/TokenGate";
import { AppHeader, Skeleton } from "./flow/ui";
import { useRoute } from "./state/route";

// The studio (pdf.js, the editor) loads only when a document opens.
const Studio = lazy(() => import("./studio/Studio").then((m) => ({ default: m.Studio })));

export function App() {
  const [signedIn, setSignedIn] = useState(() => getToken() !== null);
  const [route, go] = useRoute();
  if (!signedIn)
    return (
      <TokenGate
        onSignedIn={() => {
          setSignedIn(true);
        }}
      />
    );
  switch (route.page) {
    case "home":
      return <Home go={go} />;
    case "review":
      return <ReviewScreen id={route.id} go={go} />;
    case "jd":
      return <JdForm id={route.id} go={go} />;
    case "run":
      return <Progress id={route.id} go={go} />;
    case "doc":
      return (
        <Suspense
          fallback={
            <div className="min-h-[100dvh]">
              <AppHeader step={4} />
              <div className="max-w-md p-6">
                <p className="mb-3 text-sm text-muted">Opening the studio…</p>
                <Skeleton />
              </div>
            </div>
          }
        >
          <Studio id={route.id} />
        </Suspense>
      );
  }
}
