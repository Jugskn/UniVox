import { useQuery } from "@tanstack/react-query";
import {
  BarChart3,
  Building2,
  FileText,
  GraduationCap,
  IdCard,
  LayoutDashboard,
  MessageSquareWarning,
  ShieldCheck,
  Users,
} from "lucide-react";
import type { RouteObject } from "react-router";

import { adminApi } from "@/api/endpoints";
import { useAuth } from "@/auth/AuthProvider";
import { RequireAuth } from "@/auth/guards";
import { DashboardShell, type NavItem } from "@/components/layout/DashboardShell";
import { NotFoundPage } from "@/features/misc/StaticPages";

/** Route-level code splitting: dashboard pages load only when visited. */
function page<M extends Record<string, unknown>>(load: () => Promise<M>, name: keyof M & string) {
  return async () => ({ Component: (await load())[name] as React.ComponentType });
}

function AdminShell() {
  const { viewerKey } = useAuth();
  const pending = useQuery({
    queryKey: ["admin-count", viewerKey, "accreditation"],
    queryFn: () => adminApi.accreditationRequests({ status: "PENDING", page_size: 1 }),
  });
  const moderation = useQuery({
    queryKey: ["admin-count", viewerKey, "moderation"],
    queryFn: () => adminApi.moderation({ status: "PENDING", page_size: 1 }),
  });
  const nav: NavItem[] = [
    { to: "/admin", label: "Dashboard", icon: <LayoutDashboard />, end: true },
    { to: "/admin/surveys", label: "Surveys", icon: <BarChart3 /> },
    { to: "/admin/organizations", label: "Organizations", icon: <Building2 /> },
    {
      to: "/admin/accreditations",
      label: "Accreditations",
      icon: <ShieldCheck />,
      badge: pending.data?.count,
    },
    {
      to: "/admin/moderation",
      label: "Moderation",
      icon: <MessageSquareWarning />,
      badge: moderation.data?.count,
    },
    { to: "/admin/memberships", label: "Memberships", icon: <IdCard /> },
    { to: "/admin/users", label: "Users", icon: <Users /> },
    { to: "/admin/colleges", label: "Colleges", icon: <GraduationCap /> },
    { to: "/admin/logs", label: "Reports & Logs", icon: <FileText /> },
  ];
  return <DashboardShell nav={nav} title="Administration" />;
}

export const adminRoutes: RouteObject = {
  path: "admin",
  element: (
    <RequireAuth need="admin">
      <AdminShell />
    </RequireAuth>
  ),
  children: [
    { index: true, lazy: page(() => import("./AdminDashboardPage"), "AdminDashboardPage") },
    { path: "surveys", lazy: page(() => import("./AdminSurveysPages"), "AdminSurveysPage") },
    { path: "surveys/:id", lazy: page(() => import("./AdminSurveysPages"), "AdminSurveyDetailPage") },
    { path: "organizations", lazy: page(() => import("./AdminOrgPages"), "OrganizationsPage") },
    { path: "organizations/:id", lazy: page(() => import("./AdminOrgPages"), "OrganizationDetailPage") },
    { path: "accreditations", lazy: page(() => import("./AdminOrgPages"), "AccreditationRequestsPage") },
    { path: "moderation", lazy: page(() => import("./ModerationPage"), "ModerationPage") },
    { path: "memberships", lazy: page(() => import("./AdminPeoplePages"), "MembershipsPage") },
    { path: "users", lazy: page(() => import("./AdminPeoplePages"), "UsersPage") },
    { path: "colleges", lazy: page(() => import("./AdminPeoplePages"), "CollegesPage") },
    { path: "logs", lazy: page(() => import("./ReportsPage"), "ReportsPage") },
    { path: "*", element: <NotFoundPage /> },
  ],
};
