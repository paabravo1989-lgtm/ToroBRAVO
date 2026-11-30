import type { Metadata } from "next";
import "./globals.css";
export const metadata:Metadata={title:"TORO BRAVO | Investment Intelligence",description:"Multi-market research and paper trading platform"};
export default function RootLayout({children}:{children:React.ReactNode}) {
 return <html lang="es"><body>{children}</body></html>;
}
