import { describe, expect, it } from "vitest";

import { survey } from "@/test/fixtures";
import { resultsKnownDenial } from "./access";

const anon = { signedIn: false, isCreator: false, isAdmin: false };
const member = { signedIn: true, isCreator: false, isAdmin: false };
const withResults = (results: object, extra: object = {}) =>
  survey({
    status: "ACTIVE",
    results: { timing: "LIVE", audience: "EVERYONE", text_responses: "PRIVATE", ...results },
    ...extra,
  } as never);

describe("resultsKnownDenial", () => {
  it("does not predict a denial for open, live, public results", () => {
    expect(resultsKnownDenial(withResults({}), anon)).toBeNull();
  });
  it("predicts after_closing for an active survey", () => {
    expect(resultsKnownDenial(withResults({ timing: "AFTER_CLOSING" }), member)).toBe("after_closing");
    expect(
      resultsKnownDenial(withResults({ timing: "AFTER_CLOSING" }, { status: "CLOSED" }), member),
    ).toBeNull();
  });
  it("predicts after_participation until the viewer has participated", () => {
    const s = withResults({ timing: "AFTER_PARTICIPATION" });
    expect(resultsKnownDenial(s, anon)).toBe("after_participation");
    expect(resultsKnownDenial(s, member)).toBe("after_participation");
    expect(
      resultsKnownDenial(
        withResults({ timing: "AFTER_PARTICIPATION" }, { viewer_participation: "SUBMITTED" }),
        member,
      ),
    ).toBeNull();
  });
  it("predicts audience restrictions", () => {
    expect(resultsKnownDenial(withResults({ audience: "CREATORS_AND_ADMINS" }), member)).toBe(
      "audience_restricted",
    );
    const ineligible = withResults(
      { audience: "ELIGIBLE_MEMBERS" },
      { viewer_eligibility: { status: "INELIGIBLE", reasons: [], can_participate: false } },
    );
    expect(resultsKnownDenial(ineligible, member)).toBe("audience_restricted");
    expect(resultsKnownDenial(withResults({ audience: "ELIGIBLE_MEMBERS" }), member)).toBeNull();
  });
  it("never short-circuits creators or administrators (oversight is decided by the API)", () => {
    const s = withResults({ audience: "CREATORS_AND_ADMINS", timing: "AFTER_CLOSING" });
    expect(resultsKnownDenial(s, { ...member, isCreator: true })).toBeNull();
    expect(resultsKnownDenial(s, { ...member, isAdmin: true })).toBeNull();
  });
  it("knows a scheduled survey has no results yet", () => {
    expect(resultsKnownDenial(withResults({}, { status: "SCHEDULED" }), anon)).toBe("not_open");
  });
});
