import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "DeadLine — anonymous line",
  description: "A warm, late-night phone line. Anonymous calls, server-filtered audio.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
