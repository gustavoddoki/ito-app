import type { Metadata, Viewport } from "next";
import Link from "next/link";
import { AppQueryProvider } from "@/components/query-provider";
import { ServiceWorkerRegister } from "@/components/service-worker-register";
import "./globals.css";

export const metadata: Metadata = {
  title: "ITO — Recompensas que conectam",
  description: "Acumule tokens das suas marcas favoritas e use como cashback nas próximas compras.",
  manifest: "/manifest.json",
  icons: {
    icon: [
      { url: "/favicon.ico" },
      { url: "/icon-192.png", sizes: "192x192", type: "image/png" },
      { url: "/icon-512.png", sizes: "512x512", type: "image/png" }
    ],
    apple: "/apple-touch-icon.png"
  },
  appleWebApp: {
    capable: true,
    title: "ITO",
    statusBarStyle: "default"
  }
};

export const viewport: Viewport = {
  themeColor: "#F7F4EF",
  width: "device-width",
  initialScale: 1,
  viewportFit: "cover"
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="pt-BR">
      <body>
        <div className="shell">
          <header className="topbar">
            <Link className="brand" href="/">ITO</Link>
            <nav className="nav" aria-label="Navegacao principal">
              <Link href="/wallet">Carteira</Link>
              <Link href="/business">Empresas</Link>
              <Link href="/admin">Admin</Link>
            </nav>
          </header>
          <AppQueryProvider>{children}</AppQueryProvider>
          {process.env.ITO_WALLET_DEMO !== "1" && <ServiceWorkerRegister />}
        </div>
      </body>
    </html>
  );
}
