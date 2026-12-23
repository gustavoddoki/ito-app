import { cpSync, mkdirSync, rmSync } from "node:fs";
import { fileURLToPath } from "node:url";

const source = new URL("../out/", import.meta.url);
const destination = new URL("../.next/ito-wallet-demo/", import.meta.url);

// Publish the wallet routes and their dependencies, leaving API-backed pages out.
const files = [
  "_next", "ito-assets", "index.html", "index.txt", "wallet.html", "wallet.txt",
  "404.html", "favicon.ico", "manifest.json", "icon-192.png", "icon-512.png",
  "maskable-icon-512.png", "apple-touch-icon.png",
];

rmSync(destination, { recursive: true, force: true });
mkdirSync(destination, { recursive: true });
for (const file of files) {
  cpSync(new URL(file, source), new URL(file, destination), { recursive: true });
}

console.log(fileURLToPath(destination));
