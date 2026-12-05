import { AppShell } from "./AppShell";
import { NotesSubnav } from "./NotesSubnav";

export function NotesLayout() {
  return <AppShell subnav={<NotesSubnav />} />;
}
