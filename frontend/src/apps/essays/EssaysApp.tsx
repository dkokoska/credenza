import React, { Suspense, useCallback, useState } from "react";
import type { AppShellProps } from "../../core/types";
import { StandardAgentWorkspace } from "../../core/components/StandardAgentWorkspace";
import type { EssayDraftSeed } from "./pages/EssayGraderPage";

const EssayAssignmentsPage = React.lazy(() =>
  import("./pages/EssayAssignmentsPage").then((m) => ({ default: m.EssayAssignmentsPage }))
);
const EssayGraderPage = React.lazy(() =>
  import("./pages/EssayGraderPage").then((m) => ({ default: m.EssayGraderPage }))
);
const EssayRubricsPage = React.lazy(() =>
  import("./pages/EssayRubricsPage").then((m) => ({ default: m.EssayRubricsPage }))
);
const EssayHistoryPage = React.lazy(() =>
  import("./pages/EssayHistoryPage").then((m) => ({ default: m.EssayHistoryPage }))
);
const EssayInsightsPage = React.lazy(() =>
  import("./pages/EssayInsightsPage").then((m) => ({ default: m.EssayInsightsPage }))
);

export const EssaysApp: React.FC<AppShellProps> = ({ activeTab, onNavigateHash }) => {
  const [draftSeed, setDraftSeed] = useState<EssayDraftSeed | null>(null);
  const [selectedAssignmentId, setSelectedAssignmentId] = useState<number | null>(null);
  const [reviewAssignmentId, setReviewAssignmentId] = useState<number | null>(null);

  const handleReviseDraft = useCallback(
    (draft: EssayDraftSeed) => {
      setDraftSeed(draft);
      onNavigateHash("#/essays/grade");
    },
    [onNavigateHash]
  );

  return (
    <main className="flex-1 p-4 lg:p-6 max-w-[1600px] w-full mx-auto">
      <Suspense
        fallback={<div className="py-16 text-center text-sm text-slate-400">Loading view...</div>}
      >
        {activeTab === "essay_rubrics" && <EssayRubricsPage />}

        {activeTab === "essay_assignments" && (
          <EssayAssignmentsPage
            onGradeAssignment={(assignmentId) => {
              setSelectedAssignmentId(assignmentId);
              onNavigateHash("#/essays/grade");
            }}
            onReviewAssignment={(assignmentId) => {
              setReviewAssignmentId(assignmentId);
              onNavigateHash("#/essays/history");
            }}
          />
        )}

        {activeTab === "essay_grade" && (
          <EssayGraderPage
            initialAssignmentId={selectedAssignmentId}
            onOpenAssignments={() => onNavigateHash("#/essays/assignments")}
            draftSeed={draftSeed}
            onDraftConsumed={() => setDraftSeed(null)}
          />
        )}

        {activeTab === "essay_history" && (
          <EssayHistoryPage
            initialAssignmentId={reviewAssignmentId}
            onReviseDraft={handleReviseDraft}
          />
        )}

        {activeTab === "essay_insights" && <EssayInsightsPage />}

        {activeTab === "essay_agent" && (
          <StandardAgentWorkspace
            appId="essays"
            onNavigateHash={onNavigateHash}
          />
        )}
      </Suspense>
    </main>
  );
};
