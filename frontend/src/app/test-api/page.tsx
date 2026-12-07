import { permanentRedirect } from "next/navigation";

export default function LegacyTestApiRedirect() {
  permanentRedirect("/settings/integrations");
}
