import * as path from "@std/path";

async function resolvePython(): Promise<string> {
    const ext = Deno.build.os === "windows" ? "Scripts/python.exe" : "bin/python";
    const venv = path.resolve("sync", "worker", ".venv", ext);
    try {
        await Deno.stat(venv);
        return venv;
    } catch {
        return Deno.build.os === "windows" ? "python" : "python3";
    }
}

if (import.meta.main) {
    const python = await resolvePython();
    const script = path.resolve("sync", "worker", "bench.py");
    const { code } = await new Deno.Command(python, {
        args: [script],
        stdout: "inherit",
        stderr: "inherit",
    }).output();
    Deno.exit(code);
}
