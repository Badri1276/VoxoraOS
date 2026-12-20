import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "Workspace",
  description: "Manage VoxoraOS outbound voice employees and lead follow-up.",
};

export default function WorkspaceLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return children;
}
