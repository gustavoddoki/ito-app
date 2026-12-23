import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { Connection, Keypair, type ConfirmOptions } from "@solana/web3.js";
import {
  TOKEN_2022_PROGRAM_ID,
  burnChecked,
  createAssociatedTokenAccount,
  createMint,
  getAccount,
  getMint,
  mintToChecked,
} from "@solana/spl-token";

const decimals = 0;
const issuedCents = 750n;
const redeemedCents = 250n;
const expectedBalance = issuedCents - redeemedCents;
const commitment = "finalized";
const program = TOKEN_2022_PROGRAM_ID;
const explorer = (type: "address" | "tx", id: string) =>
  `https://explorer.solana.com/${type}/${id}?cluster=devnet`;

async function main() {
  const keypairPath = process.argv[2];
  if (!keypairPath) throw new Error("Informe o caminho do keypair financiado na Devnet.");

  const payer = Keypair.fromSecretKey(Uint8Array.from(JSON.parse(readFileSync(keypairPath, "utf8"))));
  const connection = new Connection("https://api.devnet.solana.com", commitment);
  const options: ConfirmOptions = { commitment };
  console.log("Pagador Devnet", explorer("address", payer.publicKey.toBase58()));
  if ((await connection.getBalance(payer.publicKey)) === 0) {
    throw new Error("O pagador precisa de SOL de teste para criar as contas e pagar as taxas.");
  }

  const mint = await createMint(
    connection, payer, payer.publicKey, null, decimals, undefined, options, program,
  );
  console.log("Mint Token-2022", explorer("address", mint.toBase58()));

  const account = await createAssociatedTokenAccount(
    connection, payer, mint, payer.publicKey, options, program,
  );
  console.log("Conta de benefícios", explorer("address", account.toBase58()));
  const issueSignature = await mintToChecked(
    connection, payer, mint, account, payer, issuedCents, decimals, [], options, program,
  );
  console.log("Emissão de R$ 7,50", explorer("tx", issueSignature));
  assert.equal((await getAccount(connection, account, commitment, program)).amount, issuedCents);

  const redeemSignature = await burnChecked(
    connection, payer, account, mint, payer, redeemedCents, decimals, [], options, program,
  );
  console.log("Resgate de R$ 2,50", explorer("tx", redeemSignature));
  const [balance, asset] = await Promise.all([
    getAccount(connection, account, commitment, program),
    getMint(connection, mint, commitment, program),
  ]);
  assert.equal(asset.decimals, decimals);
  assert.equal(balance.amount, expectedBalance);
  assert.equal(asset.supply, expectedBalance);
  console.log(`Saldo e oferta verificados na Devnet em ${expectedBalance} unidades (R$ 5,00).`);
}

main().catch((error: unknown) => {
  console.error(error instanceof Error ? error.message : "Falha na demonstração Devnet.");
  process.exitCode = 1;
});
