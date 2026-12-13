// Minimal typings for the Node built-ins used by tests (avoids a @types/node dependency).
declare module 'node:fs' {
  const fs: { readFileSync(path: string): Uint8Array & { buffer: ArrayBuffer; byteOffset: number; byteLength: number } };
  export default fs;
}
declare module 'node:path' {
  const path: { join(...parts: string[]): string; dirname(p: string): string };
  export default path;
}
