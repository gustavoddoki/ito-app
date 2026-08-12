import { Keypair } from "@solana/web3.js";
import { mkdirSync, writeFileSync } from "node:fs";
import { dirname, resolve } from "node:path";

const outputPath = resolve(process.argv[2] ?? ".keys/devnet-fee-payer.keypair.json");
const keypair = Keypair.generate();
const secretKey = Array.from(keypair.secretKey);

mkdirSync(dirname(outputPath), { recursive: true });
writeFileSync(outputPath, `${JSON.stringify(secretKey)}\n`, { encoding: "utf-8", flag: "wx" });

console.log("Wallet Solana criada.");
console.log(`Public key: ${keypair.publicKey.toBase58()}`);
console.log(`Keypair salvo em: ${outputPath}`);
console.log("");
console.log("Use esse endereco publico para receber SOL de devnet.");
console.log("Para usar no backend, copie o conteudo do arquivo salvo para SOLANA_FEE_PAYER_KEYPAIR no .env.");
