import { AppShell } from "./AppShell";
import { SystemSubnav } from "./SystemSubnav";

export function SystemLayout() {
  return <AppShell subnav={<SystemSubnav />} />;
}
