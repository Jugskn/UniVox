import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { mockFetch } from "@/test/utils";
import { WithdrawDialog } from "./WithdrawDialog";

describe("WithdrawDialog (D-039, D-027)", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("enables withdrawal only for the exact upper-case word and sends it", async () => {
    document.cookie = "csrftoken=t; path=/";
    const { calls } = mockFetch({
      "POST /api/v1/surveys/s-1/response/withdraw/": { body: { survey: "s-1", status: "WITHDRAWN" } },
    });
    const onDone = vi.fn();
    render(<WithdrawDialog surveyId="s-1" surveyOpen open onClose={vi.fn()} onDone={onDone} />);
    const button = screen.getByRole("button", { name: "Withdraw permanently" });
    const input = screen.getByLabelText(/to confirm/);
    expect(button).toBeDisabled();
    await userEvent.type(input, "withdraw");
    expect(button).toBeDisabled();
    expect(screen.getByText(/upper case with no extra spaces/)).toBeInTheDocument();
    await userEvent.clear(input);
    await userEvent.type(input, "WITHDRAW ");
    expect(button).toBeDisabled();
    await userEvent.clear(input);
    await userEvent.type(input, "WITHDRAW");
    expect(button).toBeEnabled();
    await userEvent.click(button);
    expect(calls.at(-1)!.body).toEqual({ confirm: "WITHDRAW" });
    expect(onDone).toHaveBeenCalledWith({ survey: "s-1", status: "WITHDRAWN" });
  });

  it("explains permanence and the open-vs-closed difference", () => {
    const { rerender } = render(
      <WithdrawDialog surveyId="s-1" surveyOpen open onClose={vi.fn()} onDone={vi.fn()} />,
    );
    expect(screen.getByText(/Withdrawal is permanent/)).toBeInTheDocument();
    expect(screen.getByText(/still open/)).toBeInTheDocument();
    rerender(<WithdrawDialog surveyId="s-1" surveyOpen={false} open onClose={vi.fn()} onDone={vi.fn()} />);
    expect(screen.getByText(/frozen at closing/)).toBeInTheDocument();
  });
});
