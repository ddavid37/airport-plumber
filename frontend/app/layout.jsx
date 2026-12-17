import "maplibre-gl/dist/maplibre-gl.css";
import "./globals.css";
import { Analytics } from "@vercel/analytics/next";

export const metadata = { title: "Airport Plumber", description: "Airport investment screening copilot", icons: { icon: "/icon.svg" } };

export default function RootLayout({ children }) {
  return (
    <html lang="en">
      <body>{children}<Analytics /></body>
    </html>
  );
}
