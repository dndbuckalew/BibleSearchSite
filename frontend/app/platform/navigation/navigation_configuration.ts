import type { NavigationItem } from "./navigation_types";

export const primaryNavigation: NavigationItem[] = [
  {
    label: "Home",
    href: "/",
    display: true,
  },
  {
    label: "Stay Connected",
    href: "/stay-connected",
    display: true,
  },
  {
    label: "About Us",
    href: "/about",
    display: true,
  },
];

export const supportingDocumentsNavigation: NavigationItem[] = [
  { label: "How BTA Works", href: "/menu/how_bta_works", display: true },
  { label: "FAQs", href: "/menu/faqs", display: true },
  { label: "AI Guide", href: "/menu/ai-guide", display: true },
  { label: "Privacy Notice", href: "/menu/privacy-notice", display: true },
];
