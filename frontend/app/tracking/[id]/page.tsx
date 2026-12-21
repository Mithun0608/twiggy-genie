import { AppShell } from "../../app-shell";

export default async function TrackingPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <AppShell view="tracking" orderId={id} />;
}
