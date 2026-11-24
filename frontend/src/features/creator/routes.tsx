import { BarChart3, Building2, FilePlus2, LayoutDashboard, ListChecks } from "lucide-react";
import type { RouteObject } from "react-router";

import { RequireAuth } from "@/auth/guards";
import { DashboardShell, type NavItem } from "@/components/layout/DashboardShell";
import { NotFoundPage } from "@/features/misc/StaticPages";

/** Route-level code splitting: dashboard pages load only when visited. */
function page<M extends Record<string, unknown>>(load: () => Promise<M>, name: keyof M & string) {
  return async () => ({ Component: (await load())[name] as React.ComponentType });
}

const nav: NavItem[] = [
  { to: "/creator", label: "Dashboard", icon: <LayoutDashboard />, end: true },
  { to: "/creator/surveys", label: "My Surveys", icon: <ListChecks />, end: true },
  { to: "/creator/surveys/new", label: "Create Survey", icon: <FilePlus2 />, end: true },
  { to: "/creator/results", label: "Analytics", icon: <BarChart3 /> },
  { to: "/creator/organization", label: "Organization", icon: <Building2 /> },
];

export const creatorRoutes: RouteObject = {
  path: "creator",
  element: (
    <RequireAuth need="creator">
      <DashboardShell nav={nav} title="Surveyor workspace" />
    </RequireAuth>
  ),
  children: [
    { index: true, lazy: page(() => import("./CreatorPages"), "CreatorDashboardPage") },
    { path: "surveys", lazy: page(() => import("./CreatorPages"), "CreatorSurveyListPage") },
    { path: "surveys/new", lazy: page(() => import("./CreateSurveyPage"), "CreateSurveyPage") },
    { path: "surveys/:id", lazy: page(() => import("./SurveyBuilderPage"), "SurveyBuilderPage") },
    { path: "surveys/:id/results", lazy: page(() => import("./CreatorResultsPage"), "CreatorResultsPage") },
    { path: "results", lazy: page(() => import("./CreatorPages"), "CreatorResultsIndexPage") },
    { path: "organization", lazy: page(() => import("./OrganizationPage"), "OrganizationPage") },
    { path: "*", element: <NotFoundPage /> },
  ],
};
