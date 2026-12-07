import { Suspense } from "react";
import { RunView } from "@/components/RunView";

export default function RunPage() {
  return (
    <Suspense fallback={<main className="mx-auto max-w-[1240px] px-5 py-10 text-graphite sm:px-8">Loading research run</main>}>
      <RunView />
    </Suspense>
  );
}
