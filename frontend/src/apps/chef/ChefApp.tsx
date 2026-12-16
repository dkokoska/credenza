import React, { useState } from "react";
import { StandardAgentWorkspace } from "../../core/components/StandardAgentWorkspace";
import type { AppShellProps } from "../../core/types";
import { GroceryListPage } from "./pages/GroceryListPage";
import { ImportRecipePage } from "./pages/ImportRecipePage";
import { KitchenSchoolPage } from "./pages/KitchenSchoolPage";
import { MealPlanPage } from "./pages/MealPlanPage";
import { RecipeVaultPage } from "./pages/RecipeVaultPage";
import { TonightStudioPage } from "./pages/TonightStudioPage";
import type { ChefTab } from "./types";

export const ChefApp: React.FC<AppShellProps> = ({ activeTab, hash, onNavigateHash }) => {
  const [vaultRecipeId, setVaultRecipeId] = useState<number | null>(null);

  const tab = (activeTab || "chef_tonight") as ChefTab;

  const openCook = (recipeId: number) => {
    onNavigateHash(`#/chef/cook/${recipeId}`);
  };

  const openRecipeDetail = (recipeId: number) => {
    setVaultRecipeId(null);
    onNavigateHash(`#/chef/vault?recipe=${recipeId}`);
  };

  return (
    <main className="flex-1 p-4 lg:p-6 max-w-[1600px] w-full mx-auto">
      {tab === "chef_tonight" && (
        <TonightStudioPage
          hash={hash}
          onOpenCook={openCook}
          onOpenRecipe={openRecipeDetail}
          onNavigateHash={onNavigateHash}
        />
      )}
      {tab === "chef_plan" && (
        <MealPlanPage onOpenCook={openCook} onNavigateHash={onNavigateHash} />
      )}
      {tab === "chef_groceries" && (
        <GroceryListPage hash={hash} onNavigateHash={onNavigateHash} />
      )}
      {tab === "chef_vault" && (
        <RecipeVaultPage
          hash={hash}
          initialRecipeId={vaultRecipeId}
          onClearInitialRecipe={() => setVaultRecipeId(null)}
          onOpenCook={openCook}
          onNavigateHash={onNavigateHash}
        />
      )}
      {tab === "chef_school" && (
        <KitchenSchoolPage
          hash={hash}
          onOpenCook={openCook}
          onOpenRecipe={openRecipeDetail}
          onNavigateHash={onNavigateHash}
        />
      )}
      {tab === "chef_import" && (
        <ImportRecipePage
          onSaved={(recipeId, openNow) => {
            if (openNow) openCook(recipeId);
            else openRecipeDetail(recipeId);
          }}
          onOpenVault={() => onNavigateHash("#/chef/vault")}
        />
      )}
      {tab === "chef_agent" && (
        <StandardAgentWorkspace
          appId="chef"
          onNavigateHash={onNavigateHash}
        />
      )}
    </main>
  );
};
