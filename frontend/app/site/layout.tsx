import { Suspense, type ReactNode } from "react";
import { SiteFrame } from "@/components/site";

export default function SiteLayout({ children }: { children: ReactNode }) {
  return <Suspense><SiteFrame>{children}</SiteFrame></Suspense>;
}
