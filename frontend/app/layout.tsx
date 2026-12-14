import type { Metadata } from 'next';
import './globals.css';
import { ToastProvider } from '../components/ui/Toast';

export const metadata: Metadata = {
  title: 'DataLens AI — Auditable Multi-Agent Data Analytics & AutoML Platform',
  description:
    'Connect 11 databases via MCP or upload tabular datasets to run 8 collaborative AI agents with 5D data quality intelligence, human approval gates, Auto-Retrain AutoML, XAI, and drift monitoring.',
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en" className="scroll-smooth" suppressHydrationWarning>
      <body className="antialiased bg-gray-50 text-gray-900" suppressHydrationWarning>
        <ToastProvider>
          {children}
        </ToastProvider>
      </body>
    </html>
  );
}
