import { useState } from "react";
import { getToken } from "./api/http";
import { Home } from "./flow/Home";
import { JdForm } from "./flow/JdForm";
import { Progress } from "./flow/Progress";
import { ReviewScreen } from "./flow/Review";
import { TokenGate } from "./flow/TokenGate";
import { useRoute } from "./state/route";
import { Studio } from "./studio/Studio";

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
      return <Studio id={route.id} go={go} />;
  }
}
