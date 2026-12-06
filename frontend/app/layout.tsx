
import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Analyst | Business Intelligence",
  description: "AI-powered business intelligence and analytics platform.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
