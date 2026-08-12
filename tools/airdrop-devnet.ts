import { Connection, Keypair, LAMPORTS_PER_SOL } from "@solana/web3.js";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

function readEnv(path: string): Record<string, string> {
  return Object.fromEntries(
    readFileSync(path, "utf-8")
      .split(/\r?\n/)
      .filter((line) => line && !line.trim().startsWith("#") && line.includes("="))
      .map((line) => {
        const index = line.indexOf("=");
        return [line.slice(0, index).trim(), line.slice(index + 1).trim()];
      }),
  );
}

const amount = Number(process.argv[2] ?? "1");
const env = readEnv(resolve("../.env"));
const secret = env.SOLANA_FEE_PAYER_KEYPAIR;

if (!secret) {
  throw new Error("SOLANA_FEE_PAYER_KEYPAIR ausente no .env.");
}

const keypair = Keypair.fromSecretKey(Uint8Array.from(JSON.parse(secret)));
const connection = new Connection("https://api.devnet.solana.com", "confirmed");
const lamports = Math.floor(amount * LAMPORTS_PER_SOL);

console.log(`Solicitando ${amount} SOL de devnet para ${keypair.publicKey.toBase58()}...`);

const signature = await connection.requestAirdrop(keypair.publicKey, lamports);
await connection.confirmTransaction(signature, "confirmed");

const balance = await connection.getBalance(keypair.publicKey);

console.log(`Signature: ${signature}`);
console.log(`Saldo: ${balance / LAMPORTS_PER_SOL} SOL`);
