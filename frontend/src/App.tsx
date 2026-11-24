import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useState } from "react";
import { createBrowserRouter, Outlet, RouterProvider, type RouteObject } from "react-router";

import { ApiError } from "@/api/errors";
import { AuthProvider } from "@/auth/AuthProvider";
import { RequireAuth } from "@/auth/guards";
import { PublicShell } from "@/components/layout/PublicShell";
import { AccountPage } from "@/features/account/AccountPage";
import { LoginPage } from "@/features/account/LoginPage";
import { ForgotPasswordPage, RegisterPage } from "@/features/account/RegisterPages";
import { adminRoutes } from "@/features/admin/routes";
import { creatorRoutes } from "@/features/creator/routes";
import { BrowsePage } from "@/features/discovery/BrowsePage";
import { HomePage } from "@/features/discovery/HomePage";
import { AboutPage, ForbiddenPage, NotFoundPage } from "@/features/misc/StaticPages";
import { MyResponsesPage } from "@/features/participation/MyResponsesPage";
import { QuestionnairePage } from "@/features/participation/QuestionnairePage";
import { SurveyDetailPage } from "@/features/surveys/SurveyDetailPage";

export function createQueryClient() {
  return new QueryClient({
    defaultOptions: {
      queries: {
        staleTime: 15_000,
        // Retry only reads that failed for transient reasons; never 4xx answers.
        retry: (count, error) => !(error instanceof ApiError && error.status < 500) && count < 2,
        refetchOnWindowFocus: false,
      },
      mutations: { retry: false },
    },
  });
}

export const routes: RouteObject[] = [
  {
    element: (
      <AuthProvider>
        <Outlet />
      </AuthProvider>
    ),
    children: [
      {
        element: <PublicShell />,
        children: [
          { index: true, element: <HomePage /> },
          { path: "browse", element: <BrowsePage /> },
          { path: "about", element: <AboutPage /> },
          { path: "login", element: <LoginPage /> },
          { path: "register", element: <RegisterPage /> },
          { path: "forgot-password", element: <ForgotPasswordPage /> },
          { path: "surveys/:id", element: <SurveyDetailPage /> },
          {
            path: "surveys/:id/answer",
            element: (
              <RequireAuth>
                <QuestionnairePage mode="answer" />
              </RequireAuth>
            ),
          },
          {
            path: "surveys/:id/revise",
            element: (
              <RequireAuth>
                <QuestionnairePage mode="revise" />
              </RequireAuth>
            ),
          },
          {
            path: "my-responses",
            element: (
              <RequireAuth>
                <MyResponsesPage />
              </RequireAuth>
            ),
          },
          {
            path: "account",
            element: (
              <RequireAuth>
                <AccountPage />
              </RequireAuth>
            ),
          },
          { path: "forbidden", element: <ForbiddenPage /> },
          { path: "*", element: <NotFoundPage /> },
        ],
      },
      creatorRoutes,
      adminRoutes,
    ],
  },
];

export function App({ queryClient = createQueryClient() }: { queryClient?: QueryClient }) {
  const [router] = useState(() => createBrowserRouter(routes));
  return (
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>
  );
}
