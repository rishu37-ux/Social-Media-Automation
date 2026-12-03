import { WorkspaceGate } from "@/components/workspace-gate";

export default function DashboardLayout({ children }: { children: React.ReactNode }) {
  return <WorkspaceGate>{children}</WorkspaceGate>;
}
