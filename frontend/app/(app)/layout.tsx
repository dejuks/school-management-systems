import { Suspense, type ReactNode } from "react";
import { SessionFrame } from "@/components/session";

export default function AppLayout({ children }: { children: ReactNode }) {
  return (
    <Suspense>
      <SessionFrame>
        <Suspense>{children}</Suspense>
      </SessionFrame>
    </Suspense>
  );
}
