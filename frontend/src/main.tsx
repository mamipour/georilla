import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { createBrowserRouter, Navigate, RouterProvider } from "react-router";
import { LoginPage } from "@/features/auth/LoginPage";
import { ConversationPage, NewConversation } from "@/features/conversation/ConversationPage";
import { ConversationsPage } from "@/features/conversation/ConversationsPage";
import { WorldPage } from "@/features/worlds/WorldPage";
import { WorldsPage } from "@/features/worlds/WorldsPage";
import { ProjectList } from "@/features/projects/ProjectHome";
import { installAppearance } from "@/features/shell/appearance";
import { Shell } from "@/features/shell/Shell";
import "./index.css";

installAppearance();

const router = createBrowserRouter([
  { path: "/login", element: <LoginPage /> },
  {
    path: "/",
    element: <Shell />,
    children: [
      { index: true, element: <ProjectList /> },
      { path: "projects/:projectId", element: <NewConversation /> },
      { path: "projects/:projectId/conversations", element: <ConversationsPage /> },
      { path: "projects/:projectId/conversations/:conversationId", element: <ConversationPage /> },
      { path: "projects/:projectId/worlds", element: <WorldsPage /> },
      { path: "projects/:projectId/worlds/:worldId", element: <WorldPage /> },
      { path: "*", element: <Navigate to="/" replace /> },
    ],
  },
]);

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={new QueryClient()}>
      <RouterProvider router={router} />
    </QueryClientProvider>
  </StrictMode>,
);
