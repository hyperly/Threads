import { permanentRedirect } from "next/navigation";

export default function LegacyOverviewRedirect() {
  permanentRedirect("/");
}
