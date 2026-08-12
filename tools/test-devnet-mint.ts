import { Connection, Keypair, LAMPORTS_PER_SOL } from "@solana/web3.js";
import {
  createAssociatedTokenAccount,
  createMint,
  getAccount,
  mintTo,
} from "@solana/spl-token";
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

const env = readEnv(resolve("../.env"));
const secret = env.SOLANA_FEE_PAYER_KEYPAIR;

if (!secret) {
  throw new Error("SOLANA_FEE_PAYER_KEYPAIR ausente no .env.");
}

const rpcUrl = env.HELIUS_RPC_URL.includes("api-key=")
  ? env.HELIUS_RPC_URL
  : `${env.HELIUS_RPC_URL.replace(/\/$/, "")}?api-key=${env.HELIUS_API_KEY}`;

const payer = Keypair.fromSecretKey(Uint8Array.from(JSON.parse(secret)));
const connection = new Connection(rpcUrl, "confirmed");

console.log(`Fee payer: ${payer.publicKey.toBase58()}`);
console.log(`Saldo inicial: ${(await connection.getBalance(payer.publicKey)) / LAMPORTS_PER_SOL} SOL`);

const mint = await createMint(connection, payer, payer.publicKey, payer.publicKey, 0);
console.log(`Mint criado: ${mint.toBase58()}`);

const tokenAccount = await createAssociatedTokenAccount(connection, payer, mint, payer.publicKey);
console.log(`Token account criada: ${tokenAccount.toBase58()}`);

const signature = await mintTo(connection, payer, mint, tokenAccount, payer.publicKey, 100);
const account = await getAccount(connection, tokenAccount);

console.log(`Mint signature: ${signature}`);
console.log(`Saldo token: ${account.amount.toString()}`);
console.log(`Saldo final SOL: ${(await connection.getBalance(payer.publicKey)) / LAMPORTS_PER_SOL} SOL`);
