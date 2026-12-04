import type { Metadata, Viewport } from "next";
import "./globals.css";

import Header from "./components/header/header";
import Navigation from "./components/navigation/navigation";
import BtaHelpWorkspace from "./components/BtaHelpWorkspace";
import Footer from "./components/footer/footer";
import { AccountHeaderAction, AccountSessionProvider } from "./components/AccountSession";

export const metadata: Metadata = {
  title: "Bible Therapy Assistant™",
  description:
    "Engage Scripture through deeper understanding, reflection, and the meaningful 'why' behind God's Word.",
};

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  viewportFit: "cover",
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  const accountsEnabled = process.env.NEXT_PUBLIC_BTA_PUBLIC_WEB_ACCOUNTS === "1" || process.env.NEXT_PUBLIC_BTA_LOCAL_ACCOUNT_TESTS === "1";

  return (
    <html lang="en">
      <body className="min-h-screen bg-neutral-50 text-neutral-800 flex flex-col">

        <AccountSessionProvider>
        <header className="border-b bg-white">
          <div className={`grid ${accountsEnabled ? "grid-cols-[minmax(0,1fr)_auto_auto]" : "grid-cols-[minmax(0,1fr)_auto]"} items-center gap-x-3 w-full min-w-0 max-w-4xl mx-auto px-4 py-3 sm:px-6 sm:py-4`}>
            <Header />
            <Navigation />
            <AccountHeaderAction />
          </div>
        </header>

        <main className="bta-content flex flex-1 flex-col w-full min-w-0 max-w-4xl mx-auto px-4 py-6 sm:py-8">
          <BtaHelpWorkspace>{children}</BtaHelpWorkspace>
        </main>

        <Footer />
        </AccountSessionProvider>
      </body>
    </html>
  );
}
