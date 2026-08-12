import { Connection, Keypair, PublicKey, sendAndConfirmTransaction, Transaction, TransactionInstruction } from "@solana/web3.js";
import {
  burn,
  createMint,
  getAccount,
  getOrCreateAssociatedTokenAccount,
  mintTo,
  TOKEN_2022_PROGRAM_ID,
} from "@solana/spl-token";

type BridgeRequest = {
  action: string;
  rpcUrl?: string;
  feePayerKeypair?: number[];
  ownerKeypair?: number[];
  walletAddress?: string;
  mintAddress?: string;
  tokenAccountAddress?: string;
  signature?: string;
  amount?: number;
  tokenSymbol?: string;
  auditRoot?: string;
};

function readStdin(): Promise<string> {
  return new Promise((resolve, reject) => {
    let data = "";
    process.stdin.setEncoding("utf-8");
    process.stdin.on("data", (chunk) => {
      data += chunk;
    });
    process.stdin.on("end", () => resolve(data));
    process.stdin.on("error", reject);
  });
}

function keypairFromSecret(secret: number[] | undefined, name: string): Keypair {
  if (!secret) {
    throw new Error(`${name} ausente.`);
  }
  return Keypair.fromSecretKey(Uint8Array.from(secret));
}

function connectionFrom(request: BridgeRequest): Connection {
  if (!request.rpcUrl) {
    throw new Error("rpcUrl ausente.");
  }
  return new Connection(request.rpcUrl, "confirmed");
}

async function main() {
  const request = JSON.parse(await readStdin()) as BridgeRequest;

  if (request.action === "create_wallet") {
    const wallet = Keypair.generate();
    return {
      walletAddress: wallet.publicKey.toBase58(),
      keypair: Array.from(wallet.secretKey),
    };
  }

  const connection = connectionFrom(request);
  const payer = keypairFromSecret(request.feePayerKeypair, "feePayerKeypair");

  if (request.action === "get_balance") {
    return { lamports: await connection.getBalance(payer.publicKey) };
  }

  if (request.action === "create_mint") {
    const mint = await createMint(
      connection,
      payer,
      payer.publicKey,
      payer.publicKey,
      0,
      undefined,
      undefined,
      TOKEN_2022_PROGRAM_ID,
    );
    return {
      mintAddress: mint.toBase58(),
      signature: `create-mint:${mint.toBase58()}`,
      tokenSymbol: request.tokenSymbol,
    };
  }

  if (request.action === "get_signature_status") {
    if (!request.signature) {
      throw new Error("signature ausente.");
    }
    const status = await connection.getSignatureStatus(request.signature, {
      searchTransactionHistory: true,
    });
    return {
      confirmationStatus: status.value?.confirmationStatus ?? null,
      confirmations: status.value?.confirmations ?? null,
      err: status.value?.err ?? null,
      slot: status.value?.slot ?? null,
    };
  }

  if (request.action === "get_token_balance") {
    if (!request.tokenAccountAddress) {
      throw new Error("tokenAccountAddress ausente.");
    }
    const account = await getAccount(connection, new PublicKey(request.tokenAccountAddress), undefined, TOKEN_2022_PROGRAM_ID);
    return {
      tokenAccountAddress: request.tokenAccountAddress,
      tokenBalance: account.amount.toString(),
    };
  }

  if (request.action === "create_token_account") {
    if (!request.walletAddress || !request.mintAddress) {
      throw new Error("walletAddress e mintAddress sao obrigatorios.");
    }
    const account = await getOrCreateAssociatedTokenAccount(
      connection,
      payer,
      new PublicKey(request.mintAddress),
      new PublicKey(request.walletAddress),
      false,
      undefined,
      undefined,
      TOKEN_2022_PROGRAM_ID,
    );
    return {
      tokenAccountAddress: account.address.toBase58(),
      signature: `create-token-account:${account.address.toBase58()}`,
    };
  }

  if (request.action === "mint_points") {
    if (!request.mintAddress || !request.tokenAccountAddress || !request.amount) {
      throw new Error("mintAddress, tokenAccountAddress e amount sao obrigatorios.");
    }
    const signature = await mintTo(
      connection,
      payer,
      new PublicKey(request.mintAddress),
      new PublicKey(request.tokenAccountAddress),
      payer.publicKey,
      request.amount,
      [],
      undefined,
      TOKEN_2022_PROGRAM_ID,
    );
    const account = await getAccount(connection, new PublicKey(request.tokenAccountAddress), undefined, TOKEN_2022_PROGRAM_ID);
    return {
      signature,
      tokenBalance: account.amount.toString(),
    };
  }

  if (request.action === "burn_points") {
    if (!request.mintAddress || !request.tokenAccountAddress || !request.amount) {
      throw new Error("mintAddress, tokenAccountAddress e amount sao obrigatorios.");
    }
    const owner = keypairFromSecret(request.ownerKeypair, "ownerKeypair");
    const signature = await burn(
      connection,
      payer,
      new PublicKey(request.tokenAccountAddress),
      new PublicKey(request.mintAddress),
      owner,
      request.amount,
      [],
      undefined,
      TOKEN_2022_PROGRAM_ID,
    );
    const account = await getAccount(connection, new PublicKey(request.tokenAccountAddress), undefined, TOKEN_2022_PROGRAM_ID);
    return {
      signature,
      tokenBalance: account.amount.toString(),
    };
  }

  if (request.action === "publish_audit_root") {
    if (!request.auditRoot || !/^[0-9a-f]{64}$/.test(request.auditRoot)) {
      throw new Error("auditRoot invalido.");
    }
    const instruction = new TransactionInstruction({
      keys: [],
      programId: new PublicKey("MemoSq4gqABAXKb96qnH8TysNcWxMyWCqXgDLGmfcHr"),
      data: Buffer.from(`ito:audit:v1:${request.auditRoot}`, "utf8"),
    });
    const signature = await sendAndConfirmTransaction(connection, new Transaction().add(instruction), [payer]);
    return { signature };
  }

  throw new Error(`Acao desconhecida: ${request.action}`);
}

main()
  .then((result) => {
    console.log(JSON.stringify({ ok: true, result }));
  })
  .catch((error) => {
    console.error(JSON.stringify({ ok: false, error: error instanceof Error ? error.message : String(error) }));
    process.exit(1);
  });
