import type { Metadata } from "next";
import Link from "next/link";
import { Schibsted_Grotesk, Source_Serif_4 } from "next/font/google";
import "./globals.css";

const grotesk = Schibsted_Grotesk({ variable: "--font-grotesk", subsets: ["latin"] });
const textSerif = Source_Serif_4({ variable: "--font-text-serif", subsets: ["latin"], style: ["normal", "italic"] });

export const metadata: Metadata = {
  title: "ResearchDesk",
  description: "Specialised agents research a listed company and you approve the findings.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className={`${grotesk.variable} ${textSerif.variable}`}>
      <body className="min-h-dvh font-sans">
        <header className="border-b border-rule bg-paper">
          <div className="mx-auto flex h-14 max-w-[1240px] items-center justify-between px-5 sm:px-8">
            <Link href="/" className="flex items-center gap-2.5 font-semibold tracking-tight">
              <Mark />
              ResearchDesk
            </Link>
            <span className="hidden text-sm text-graphite sm:inline">Research support, not investment advice</span>
          </div>
        </header>
        {children}
      </body>
    </html>
  );
}

// Two opposing bars on a shared baseline: the bull and bear sides the desk weighs.
function Mark() {
  return (
    <svg width="22" height="22" viewBox="0 0 22 22" aria-hidden="true">
      <rect x="1" y="1" width="20" height="20" rx="5" fill="var(--color-ink)" />
      <rect x="6" y="6" width="4" height="10" rx="1" fill="#8fd1ad" />
      <rect x="12" y="10" width="4" height="6" rx="1" fill="#f0a49b" />
    </svg>
  );
}
