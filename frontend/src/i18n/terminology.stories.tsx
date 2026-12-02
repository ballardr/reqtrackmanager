import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, within } from "storybook/test";

import { applyTerminology } from "./terminology";

const SENTENCES = ["Add it through a {changeRequest}.", "A {requirement} in an {project}.", "A {component} for a {stage}."];

/** The sentences as a project with its own terms reads them. */
function Host({ terms }: { terms: Record<string, string> }) {
  return (
    <ul>
      {SENTENCES.map((sentence) => (
        <li key={sentence}>{applyTerminology(sentence, terms)}</li>
      ))}
    </ul>
  );
}

const meta: Meta<typeof Host> = { title: "i18n/Terminology", component: Host };
export default meta;

type Story = StoryObj<typeof Host>;

/** The article before a term agrees with it: a spelt-out abbreviation, a vowel and a "you" sound. */
export const ArticleAgreesWithTheTerm: Story = {
  args: { terms: { change_request: "ECR", requirement: "item", project: "undertaking", component: "unit", stage: "SOW" } },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText("Add it through an ECR.")).toBeInTheDocument();
    await expect(canvas.getByText("An item in an undertaking.")).toBeInTheDocument();
    await expect(canvas.getByText("A unit for an SOW.")).toBeInTheDocument();
  },
};

/** The default terms read with "a". */
export const DefaultTerms: Story = {
  args: { terms: {} },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText("Add it through a change request.")).toBeInTheDocument();
    await expect(canvas.getByText("A requirement in a project.")).toBeInTheDocument();
  },
};
