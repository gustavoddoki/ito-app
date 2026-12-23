import { redirect } from "next/navigation";
import WalletPage from "./wallet/page";

export default function Home() {
  if (process.env.ITO_WALLET_DEMO === "1") return <WalletPage />;
  redirect("/wallet");
}
