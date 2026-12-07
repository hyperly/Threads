import { permanentRedirect } from "next/navigation";

export default function LegacyCasesRedirect() {
  permanentRedirect("/library/cases");
}
