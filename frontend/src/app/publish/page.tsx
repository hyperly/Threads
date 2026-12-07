import { permanentRedirect } from "next/navigation";

export default function LegacyPublishRedirect() {
  permanentRedirect("/schedule");
}
