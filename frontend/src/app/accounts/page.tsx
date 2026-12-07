import { permanentRedirect } from "next/navigation";

export default function LegacyAccountsRedirect() {
  permanentRedirect("/settings/accounts");
}
