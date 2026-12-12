import { cpSync } from "node:fs";
import { fileURLToPath } from "node:url";

const base = new URL("../", import.meta.url);
// The standalone server serves these two folders only from beside itself; the build does not
// put them there.
cpSync(new URL(".next/static", base), new URL(".next/standalone/.next/static", base), {recursive: true});
cpSync(new URL("public", base), new URL(".next/standalone/public", base), {recursive: true});
process.env.HOSTNAME = "127.0.0.1";
process.env.NODE_ENV = "production";
process.chdir(fileURLToPath(base));
await import(new URL(".next/standalone/server.js", base).href);
