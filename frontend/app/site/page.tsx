"use client";

import { SiteHomePage } from "@/components/site-view";
import { useSite } from "@/components/site";

export default function SiteHome() {
  return <SiteHomePage site={useSite()} />;
}
