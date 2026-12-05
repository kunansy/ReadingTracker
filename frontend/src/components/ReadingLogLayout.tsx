import { AppShell } from "./AppShell";
import { ReadingLogSubnav } from "./ReadingLogSubnav";

export function ReadingLogLayout() {
  return <AppShell subnav={<ReadingLogSubnav />} />;
}
