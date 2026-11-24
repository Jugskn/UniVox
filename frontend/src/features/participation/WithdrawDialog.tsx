/**
 * Response withdrawal (D-039): the person must type exactly WITHDRAW (upper case). The
 * server checks the word again. D-027 explains what happens while open vs after closing.
 */
import { useState } from "react";

import { surveysApi } from "@/api/endpoints";
import { errorMessage } from "@/api/errors";
import type { WithdrawResult } from "@/api/types";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { Alert } from "@/components/ui/Feedback";
import { Field, Input } from "@/components/ui/Form";

export const WITHDRAW_WORD = "WITHDRAW";

export function WithdrawDialog({
  surveyId,
  surveyOpen,
  open,
  onClose,
  onDone,
}: {
  surveyId: string;
  surveyOpen: boolean;
  open: boolean;
  onClose: () => void;
  onDone: (result: WithdrawResult) => void;
}) {
  const [word, setWord] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const matches = word === WITHDRAW_WORD;

  function close() {
    if (busy) return;
    setWord("");
    setError(null);
    onClose();
  }

  async function confirm() {
    if (!matches) return;
    setBusy(true);
    setError(null);
    try {
      const result = await surveysApi.withdraw(surveyId, word);
      setWord("");
      onDone(result);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog
      open={open}
      onClose={close}
      busy={busy}
      title="Withdraw your response?"
      description="Withdrawal is permanent. You will not be able to answer this survey again."
      footer={
        <>
          <Button variant="secondary" onClick={close} disabled={busy}>
            Keep my response
          </Button>
          <Button variant="danger" onClick={confirm} disabled={!matches} loading={busy}>
            Withdraw permanently
          </Button>
        </>
      }
    >
      <div className="space-y-4 text-sm text-ink-700">
        {surveyOpen ? (
          <p>
            This survey is still open. Your answers will be <strong>deleted</strong> and removed from the
            results. If that takes the survey below five respondents, its results will be withheld again.
          </p>
        ) : (
          <p>
            This survey has closed. Its published results were frozen at closing and{" "}
            <strong>will not change</strong>. Your answers will no longer be linked to your account, and any
            written answers are still deleted on the normal 30-day schedule.
          </p>
        )}
        <p>Either way, you cannot answer this survey again, even with a new account.</p>
        <Field
          label={
            <>
              Type <span className="font-mono font-bold">WITHDRAW</span> to confirm
            </>
          }
          hint="Upper case, exactly as shown."
          error={
            word && !matches && word.trim().toUpperCase() === WITHDRAW_WORD
              ? "Type WITHDRAW in upper case with no extra spaces."
              : undefined
          }
        >
          {({ id, describedBy, invalid }) => (
            <Input
              id={id}
              value={word}
              onChange={(e) => setWord(e.target.value)}
              aria-describedby={describedBy}
              invalid={invalid}
              autoComplete="off"
              autoCapitalize="characters"
              spellCheck={false}
            />
          )}
        </Field>
        {error && (
          <Alert tone="error" live>
            {error}
          </Alert>
        )}
      </div>
    </Dialog>
  );
}
