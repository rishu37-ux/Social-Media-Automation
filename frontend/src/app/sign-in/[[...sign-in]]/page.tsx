import { SignIn } from "@clerk/nextjs";
import { redirect } from "next/navigation";

export default function SignInPage() {
  if (process.env.NEXT_PUBLIC_AUTH_MODE !== "clerk") redirect("/"); // built-in sign-in shows on every page
  return (
    <main className="flex min-h-[80vh] items-center justify-center">
      <SignIn />
    </main>
  );
}
