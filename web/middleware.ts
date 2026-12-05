import createMiddleware from "next-intl/middleware";
import { routing } from "./i18n/routing";

export default createMiddleware(routing);

// Every page path, so a bare link (e.g. a push notification's /reminders) gets the user's language prefix.
// API calls, Next internals and files with an extension (sw.js) are left alone.
export const config = {
  matcher: ["/((?!api|_next|_vercel|.*\\..*).*)"],
};
