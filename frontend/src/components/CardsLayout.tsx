import { AppShell } from "./AppShell";
import { CardsSubnav } from "./CardsSubnav";

export function CardsLayout() {
  return <AppShell subnav={<CardsSubnav />} />;
}
