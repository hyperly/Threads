import { Suspense } from "react";
import RegisterView from "@/components/views/RegisterView";

export default function RegisterPage() {
  return (
    <Suspense fallback={<div className="p-6 text-sm text-muted-foreground">Loading…</div>}>
      <RegisterView />
    </Suspense>
  );
}
