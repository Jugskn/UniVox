import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";
import { Link, Navigate, useNavigate, useSearchParams } from "react-router";
import { z } from "zod";

import { errorMessage, isApiError } from "@/api/errors";
import { useAuth } from "@/auth/AuthProvider";
import { homeFor, safeNext } from "@/auth/guards";
import { Button } from "@/components/ui/Button";
import { Alert } from "@/components/ui/Feedback";
import { Field, Input } from "@/components/ui/Form";
import { AuthLayout } from "./AuthLayout";

const schema = z.object({
  email: z.string().trim().min(1, "Enter your university email.").email("Enter a valid email address."),
  password: z.string().min(1, "Enter your password."),
});
type Values = z.infer<typeof schema>;

export function LoginPage() {
  const { me, login } = useAuth();
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const next = params.get("next");
  const form = useForm<Values>({ resolver: zodResolver(schema), defaultValues: { email: "", password: "" } });
  const { errors, isSubmitting } = form.formState;
  const rootError = errors.root?.message;

  if (me) return <Navigate to={next ? safeNext(next) : homeFor(me.roles)} replace />;

  const onSubmit = form.handleSubmit(async (values) => {
    try {
      const profile = await login(values.email.trim(), values.password);
      navigate(next ? safeNext(next) : homeFor(profile.roles), { replace: true });
    } catch (error) {
      form.setValue("password", "");
      form.setError("root", {
        message: isApiError(error, "invalid_credentials")
          ? "That email and password don't match a verified account."
          : errorMessage(error),
      });
    }
  });

  return (
    <AuthLayout
      title="Sign in"
      subtitle="Use your @cmu.edu.ph university account, or your administrator account."
    >
      <form onSubmit={onSubmit} noValidate className="space-y-4">
        {rootError && (
          <Alert dark tone="error" live>
            {rootError}
          </Alert>
        )}
        <Field dark label="University email" error={errors.email?.message} required>
          {({ id, describedBy, invalid }) => (
            <Input
              dark
              id={id}
              type="email"
              autoComplete="username"
              inputMode="email"
              aria-describedby={describedBy}
              invalid={invalid}
              {...form.register("email")}
            />
          )}
        </Field>
        <Field dark label="Password" error={errors.password?.message} required>
          {({ id, describedBy, invalid }) => (
            <Input
              dark
              id={id}
              type="password"
              autoComplete="current-password"
              aria-describedby={describedBy}
              invalid={invalid}
              {...form.register("password")}
            />
          )}
        </Field>
        <Button type="submit" className="w-full" size="lg" loading={isSubmitting}>
          Sign in
        </Button>
      </form>
      <div className="mt-4 flex flex-wrap justify-between gap-x-4 text-sm [&>a]:inline-flex [&>a]:min-h-10 [&>a]:items-center">
        <Link to="/forgot-password" className="text-leaf-300 underline-offset-2 hover:underline">
          Forgot password?
        </Link>
        <Link to="/register" className="text-leaf-300 underline-offset-2 hover:underline">
          Create an account
        </Link>
      </div>
    </AuthLayout>
  );
}
