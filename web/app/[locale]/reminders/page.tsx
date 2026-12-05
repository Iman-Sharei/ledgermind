import { redirect } from "next/navigation";

/** Push notifications for reminders link to /reminders: they live in the Dues page. */
export default async function RemindersPage({ params }: { params: Promise<{ locale: string }> }) {
  const { locale } = await params;
  redirect(`/${locale}/dues?tab=reminders`);
}
