import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { trackInputModality } from "@/lib/inputModality";
import { createBrowserRouter, Navigate, RouterProvider } from "react-router";
import { LoginPage } from "@/features/auth/LoginPage";
import { ConversationPage, NewConversation } from "@/features/conversation/ConversationPage";
import { ConversationsPage } from "@/features/conversation/ConversationsPage";
import { PathwayPage } from "@/features/bridge/PathwayPage";
import { PathwaysPage } from "@/features/bridge/PathwaysPage";
import { DesignSheet } from "@/features/design/DesignSheet";
import { DiscoverPage } from "@/features/discover/DiscoverPage";
import { ExperimentPage } from "@/features/experiments/ExperimentPage";
import { ExperimentSetup } from "@/features/experiments/ExperimentSetup";
import { ExperimentsPage } from "@/features/experiments/ExperimentsPage";
import { QuestionsPage } from "@/features/experiments/QuestionsPage";
import { HomePage } from "@/features/observe/HomePage";
import { QuestionPage } from "@/features/observe/QuestionPage";
import { SourcesPage } from "@/features/observe/SourcesPage";
import { ProjectSettings } from "@/features/projects/ProjectSettings";
import { OutcomePage } from "@/features/validate/OutcomePage";
import { OutcomesPage } from "@/features/validate/OutcomesPage";
import { SharedPage } from "@/features/validate/SharedPage";
import { ChangePage, WorldRedirect, WorldsRedirect } from "@/features/changes/ChangePage";
import { ProjectList } from "@/features/projects/ProjectHome";
import { installAppearance } from "@/features/shell/appearance";
import { Shell } from "@/features/shell/Shell";
import "./index.css";

installAppearance();

const router = createBrowserRouter([
  { path: "/login", element: <LoginPage /> },
  // Read-only, outside the app: no account, no navigation.
  { path: "/shared", element: <SharedPage /> },
  {
    path: "/",
    element: <Shell />,
    children: [
      { index: true, element: <ProjectList /> },
      { path: "design", element: <DesignSheet /> },
      { path: "projects/:projectId", element: <HomePage /> },
      { path: "projects/:projectId/discover", element: <DiscoverPage /> },
      { path: "projects/:projectId/pathways", element: <PathwaysPage /> },
      { path: "projects/:projectId/pathways/:pathwayId", element: <PathwayPage /> },
      { path: "projects/:projectId/sources", element: <SourcesPage /> },
      { path: "projects/:projectId/questions", element: <QuestionsPage /> },
      { path: "projects/:projectId/questions/:questionId", element: <QuestionPage /> },
      { path: "projects/:projectId/experiments", element: <ExperimentsPage /> },
      { path: "projects/:projectId/experiments/new", element: <ExperimentSetup /> },
      { path: "projects/:projectId/experiments/:experimentId", element: <ExperimentPage /> },
      { path: "projects/:projectId/outcomes", element: <OutcomesPage /> },
      { path: "projects/:projectId/outcomes/:experimentId", element: <OutcomePage /> },
      { path: "projects/:projectId/explore", element: <NewConversation /> },
      { path: "projects/:projectId/settings", element: <ProjectSettings /> },
      { path: "projects/:projectId/conversations", element: <ConversationsPage /> },
      { path: "projects/:projectId/conversations/:conversationId", element: <ConversationPage /> },
      { path: "projects/:projectId/changes/:worldId", element: <ChangePage /> },
      // Old addresses: the Worlds list is now part of Experiments, a world is a change.
      { path: "projects/:projectId/worlds", element: <WorldsRedirect /> },
      { path: "projects/:projectId/worlds/:worldId", element: <WorldRedirect /> },
      { path: "*", element: <Navigate to="/" replace /> },
    ],
  },
]);

trackInputModality();

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={new QueryClient()}>
      <RouterProvider router={router} />
    </QueryClientProvider>
  </StrictMode>,
);
