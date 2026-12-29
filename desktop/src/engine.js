import { execFile } from "node:child_process";

const PROJECT = "novasearch"; // the name in compose.yaml
const WAIT_MS = 120_000;

export async function isUp(home) {
  try {
    const response = await fetch(new URL("/icon.svg", home), { signal: AbortSignal.timeout(2_000) });
    return response.ok;
  } catch {
    return false;
  }
}

/** Start the containers that exist already. Returns an error text, or null once the site answers. */
export async function startEngine(home) {
  const error = await new Promise((resolve) => {
    execFile(
      "docker",
      ["compose", "--project-name", PROJECT, "start"],
      { timeout: WAIT_MS, windowsHide: true },
      (failure, _output, messages) =>
        resolve(failure ? (messages.trim().split("\n").at(-1) || failure.message).slice(0, 300) : null),
    );
  });
  if (error) return error;
  for (const end = Date.now() + WAIT_MS; Date.now() < end; ) {
    if (await isUp(home)) return null;
    await new Promise((resolve) => setTimeout(resolve, 1_000));
  }
  return "timeout";
}
