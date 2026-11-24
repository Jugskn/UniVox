import { describe, expect, it } from "vitest";

import type { Participation, ViewerEligibility } from "@/api/types";
import { survey } from "@/test/fixtures";
import { cardAction, participationView } from "./eligibility";

const eligible: ViewerEligibility = {
  status: "ELIGIBLE",
  reasons: [],
  can_participate: true,
  accepting_responses: true,
  state_reason: null,
};
const part = (p: Partial<Participation>): Participation => ({
  survey: "s-1",
  status: "NOT_PARTICIPATED",
  submitted_at: null,
  revised_at: null,
  revision_count: 0,
  can_submit: true,
  can_revise: false,
  can_withdraw: false,
  allow_response_revision: true,
  eligibility: eligible,
  ...p,
});

describe("participationView", () => {
  it("distinguishes every backend state", () => {
    expect(
      participationView(
        { ...eligible, status: "AUTHENTICATION_REQUIRED", can_participate: false },
        null,
        false,
      ).kind,
    ).toBe("sign-in");
    expect(
      participationView({ ...eligible, status: "MEMBERSHIP_REQUIRED", can_participate: false }, null, true)
        .kind,
    ).toBe("membership-required");
    const ineligible = participationView(
      {
        ...eligible,
        status: "INELIGIBLE",
        can_participate: false,
        reasons: [{ code: "college", message: "Only for COE." }],
      },
      null,
      true,
    );
    expect(ineligible).toMatchObject({ kind: "ineligible", reasons: ["Only for COE."] });
    expect(
      participationView(
        { ...eligible, accepting_responses: false, state_reason: { code: "not_open_yet", message: "" } },
        null,
        true,
      ).kind,
    ).toBe("not-open");
    expect(
      participationView(
        { ...eligible, accepting_responses: false, state_reason: { code: "closed", message: "" } },
        null,
        true,
      ).kind,
    ).toBe("closed");
    expect(
      participationView(
        { ...eligible, accepting_responses: false, state_reason: { code: "removed", message: "" } },
        null,
        true,
      ).kind,
    ).toBe("removed");
    expect(participationView(eligible, part({}), true).kind).toBe("can-answer");
    expect(
      participationView(eligible, part({ status: "SUBMITTED", can_revise: true, can_withdraw: true }), true),
    ).toMatchObject({
      kind: "submitted",
      canRevise: true,
      canWithdraw: true,
    });
    expect(participationView(eligible, part({ status: "WITHDRAWN" }), true).kind).toBe("withdrawn");
    expect(participationView(eligible, part({ status: "RECORDED" }), true).kind).toBe("recorded");
  });

  it("an existing submission wins over current ineligibility", () => {
    const v = participationView(
      { ...eligible, status: "INELIGIBLE", can_participate: false },
      part({ status: "SUBMITTED", can_withdraw: true }),
      true,
    );
    expect(v.kind).toBe("submitted");
  });
});

describe("cardAction", () => {
  it("chooses the call to action from backend fields", () => {
    expect(cardAction(survey())).toBe("Answer survey");
    expect(cardAction(survey({ viewer_participation: "SUBMITTED" }))).toBe("Review your answers");
    expect(
      cardAction(
        survey({
          status: "CLOSED",
          accepting_responses: false,
          viewer_eligibility: { ...eligible, can_participate: false },
        }),
      ),
    ).toBe("View results");
  });
});
