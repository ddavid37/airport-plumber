import "maplibre-gl/dist/maplibre-gl.css";
import "./globals.css";

export const metadata = { title: "Airport Plumber", description: "Airport investment screening copilot" };

export default function RootLayout({ children }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
