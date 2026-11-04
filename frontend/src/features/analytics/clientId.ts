type ClientCrypto = {
  randomUUID?: () => string;
  getRandomValues?: (bytes: Uint8Array) => Uint8Array;
};

type ClientIdOptions = {
  crypto?: ClientCrypto;
  now?: () => number;
  random?: () => number;
};

let fallbackSequence = 0;

export function createClientId(options: ClientIdOptions = {}): string {
  const browserCrypto = options.crypto ?? globalThis.crypto;
  if (typeof browserCrypto?.randomUUID === "function") {
    return browserCrypto.randomUUID();
  }

  if (typeof browserCrypto?.getRandomValues === "function") {
    const bytes = browserCrypto.getRandomValues(new Uint8Array(16));
    return `client-${Array.from(bytes, byte => byte.toString(16).padStart(2, "0")).join("")}`;
  }

  fallbackSequence += 1;
  const now = (options.now ?? Date.now)().toString(36);
  const random = Math.floor((options.random ?? Math.random)() * Number.MAX_SAFE_INTEGER).toString(36);
  return `client-${now}-${random}-${fallbackSequence.toString(36)}`;
}
