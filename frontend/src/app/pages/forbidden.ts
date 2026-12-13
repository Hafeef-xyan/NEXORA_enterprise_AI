import type { NavItem } from "../navigation";

/** Thrown by a route guard when the user's permissions do not include
 * the screen; RouteError shows it as "not available for your role". */
export class ForbiddenError extends Error {
  override readonly name = "ForbiddenError";
  readonly item: NavItem;

  constructor(item: NavItem) {
    super(`${item.label} needs the ${item.permission ?? "(none)"} permission.`);
    this.item = item;
  }
}
