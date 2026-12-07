import { permanentRedirect } from "next/navigation";

export default function LegacyBrandsRedirect() {
  permanentRedirect("/brand");
}
