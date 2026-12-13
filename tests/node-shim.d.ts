// Minimal typings for the Node built-ins used by tests (avoids a @types/node dependency).
declare module 'node:fs' {
  type Bytes = Uint8Array & { buffer: ArrayBuffer; byteOffset: number; byteLength: number };
  const fs: {
    readFileSync(path: string): Bytes;
    readFileSync(path: string, encoding: 'utf8'): string;
  };
  export default fs;
}
declare module 'node:path' {
  const path: { join(...parts: string[]): string; dirname(p: string): string };
  export default path;
}
declare const process: { env: Record<string, string | undefined> };
