import { AppShell } from "./AppShell";
import { MaterialsSubnav } from "./MaterialsSubnav";

export function MaterialsLayout() {
  return <AppShell subnav={<MaterialsSubnav />} />;
}
