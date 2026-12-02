import { redirect } from "next/navigation";

export default function Home() {
  redirect("/start"); // the Start guide shows the next step, or links to everything once set up
}
